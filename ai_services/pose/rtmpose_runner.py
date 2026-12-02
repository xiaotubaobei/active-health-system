"""RTMPose via rtmlib (OpenMMLab ONNX + OpenCV DNN，COCO-17)。"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

# Conda Python may ship an older MSVC runtime next to python.exe. Prefer the
# installed Windows redistributable before OpenCV/ORT load their native DLLs.
_WINDOWS_RUNTIME_DLLS = []
if os.name == "nt":
    import ctypes

    for _name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        _dll = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / _name
        if _dll.is_file():
            _WINDOWS_RUNTIME_DLLS.append(ctypes.WinDLL(str(_dll)))

import cv2
import numpy as np

# lightweight | balanced | performance → RTMPose-S / M / X
RTM_MODE = os.getenv("RTMPOSE_MODE", "performance").lower()
RTM_DEVICE = os.getenv("RTMPOSE_DEVICE", "cuda").lower()


def _default_backend() -> str:
    explicit = os.getenv("RTMPOSE_BACKEND", "").strip().lower()
    if explicit:
        return explicit
    return "onnxruntime"


RTM_BACKEND = _default_backend()
_MODEL_LOCK = Lock()
_CUDA_DLL_DIRS = []


@lru_cache(maxsize=1)
def _load_body():
    if RTM_DEVICE.startswith("cuda"):
        if RTM_BACKEND != "onnxruntime":
            raise RuntimeError("GPU 模式需要 ONNX Runtime CUDA 后端，不能使用 OpenCV CPU 后端。")
        try:
            import onnxruntime as ort

            if os.name == "nt" and not _CUDA_DLL_DIRS:
                nvidia = Path(ort.__file__).resolve().parent.parent / "nvidia"
                for directory in nvidia.glob("*/bin"):
                    _CUDA_DLL_DIRS.append(os.add_dll_directory(str(directory)))
                    # cuDNN loads additional engine DLLs lazily at first inference.
                    os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")
            # Load the CUDA/cuDNN wheels from this isolated environment on Windows.
            if hasattr(ort, "preload_dlls"):
                ort.preload_dlls(directory="")
            if "CUDAExecutionProvider" not in ort.get_available_providers():
                raise RuntimeError("当前环境没有 CUDAExecutionProvider")
        except Exception as exc:
            raise RuntimeError(
                "GPU 推理环境不可用，请运行 scripts/setup_pose_gpu.ps1 后重启姿态服务；不会改用 CPU。"
            ) from exc
    mode = RTM_MODE if RTM_MODE in ("lightweight", "balanced", "performance") else "performance"
    backend = _default_backend()
    try:
        from rtmlib import Body

        # Upgrade the pose network without also replacing YOLOX-M with YOLOX-X.
        # This is the detector/pose pair validated on the desktop GPU.
        options = {}
        if mode == "performance":
            options = {"det": Body.MODE["balanced"]["det"],
                       "det_input_size": Body.MODE["balanced"]["det_input_size"]}
        body = Body(mode=mode, backend=backend, device=RTM_DEVICE, **options)
        if RTM_DEVICE.startswith("cuda"):
            for model in (body.det_model, body.pose_model):
                if model.session.get_providers()[0] != "CUDAExecutionProvider":
                    raise RuntimeError("模型实际未使用 CUDAExecutionProvider")
                model.session.disable_fallback()
            # Provider enumeration alone does not detect missing lazy cuDNN
            # engine DLLs. Exercise both networks before declaring readiness.
            warmup = np.zeros((640, 640, 3), dtype=np.uint8)
            body.det_model(warmup)
            body.pose_model(warmup)
        return body
    except Exception as exc:
        raise RuntimeError(f"姿态模型加载失败（device={RTM_DEVICE}，不会自动切换到 CPU）：{exc}") from exc


def _body():
    # Readiness polling can overlap while CUDA initializes. Build only one pair
    # of sessions; lru_cache alone permits duplicate concurrent cache misses.
    with _MODEL_LOCK:
        return _load_body()


def runtime_info() -> dict:
    """Readiness requires both real model sessions, not just a config string."""
    body = _body()
    providers = {}
    if RTM_BACKEND == "onnxruntime":
        providers = {
            "detector": body.det_model.session.get_providers(),
            "pose": body.pose_model.session.get_providers(),
        }
    mode = RTM_MODE if RTM_MODE in ("lightweight", "balanced", "performance") else "performance"
    return {"device": RTM_DEVICE, "providers": providers,
            "pose_model": {"lightweight": "RTMPose-S", "balanced": "RTMPose-M",
                           "performance": "RTMPose-X"}[mode],
            "detector_model": "YOLOX-Tiny" if mode == "lightweight" else "YOLOX-M"}


def estimator_name() -> str:
    mode = RTM_MODE if RTM_MODE in ("lightweight", "balanced", "performance") else "performance"
    return f"rtmpose_{mode}"


def _coco_keypoints_norm(kpts: np.ndarray, scores: np.ndarray, w: int, h: int) -> list[float]:
    """COCO-17 flat [x,y,v,...] normalized."""
    out: list[float] = []
    for i in range(17):
        x, y = float(kpts[i, 0]), float(kpts[i, 1])
        sc = float(scores[i]) if scores is not None and i < len(scores) else 1.0
        v = 2 if sc >= 0.35 else (1 if sc >= 0.15 else 0)
        out.extend([x / w, y / h, v])
    return out


def process_video(path: Path, sample_hz: float = 6.0) -> dict:
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(str(path))

    body = _body()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {path.name}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    duration = frame_count / fps if frame_count > 0 else 0.0

    interval = max(1.0 / sample_hz, 0.05)
    t = 0.0
    coco_frames: list[dict] = []
    quality_frames: list[dict] = []
    frame_index = 0

    while t <= duration + 0.001:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            t += interval
            continue

        fh, fw = frame.shape[:2]
        keypoints, scores = body(frame)
        quality_frames.append({"t_ms": int(round(t * 1000)), "person_count": 0 if keypoints is None else len(keypoints)})
        if keypoints is None or len(keypoints) == 0:
            t += interval
            continue

        kpts = np.asarray(keypoints[0])
        sc = np.asarray(scores[0]) if scores is not None else np.ones(17)
        flat = _coco_keypoints_norm(kpts, sc, fw, fh)
        num = sum(1 for i in range(17) if flat[i * 3 + 2] > 0)
        coco_frames.append(
            {
                "t_ms": int(round(t * 1000)),
                "frame_index": frame_index,
                "keypoints": flat,
                "confidence": [float(v) for v in sc[:17]] if scores is not None else [],
                "person_count": len(keypoints),
                "num_keypoints": num,
            }
        )
        frame_index += 1
        t += interval

    cap.release()

    if not coco_frames:
        raise RuntimeError("视频中未检测到人体（RTMPose）")

    return {
        "mode": "rtmpose",
        "estimator": {
            "name": estimator_name(),
            "family": "rtmpose_mmpose",
            "runtime": "server_rtmlib",
            "backend": _default_backend(),
            "rtm_mode": RTM_MODE,
            **runtime_info(),
        },
        "frame_meta": {
            "width": w,
            "height": h,
            "coord_space": "normalized_0_1",
            "duration_sec": round(duration, 3),
            "source_file": path.name,
        },
        "sample_hz": sample_hz,
        "quality_frames": quality_frames,
        "coco17_frames": coco_frames,
    }
