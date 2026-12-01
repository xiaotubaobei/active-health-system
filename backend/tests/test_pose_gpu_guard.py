"""Configuration guards only; these mocks do not validate CUDA execution."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


def load_runner(monkeypatch):
    # These selection/guard tests never decode images or run array operations.
    # Keep them runnable without the isolated pose service's dependencies.
    monkeypatch.setitem(sys.modules, "cv2", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace())
    monkeypatch.delenv("RTMPOSE_DEVICE", raising=False)
    monkeypatch.delenv("RTMPOSE_BACKEND", raising=False)
    monkeypatch.delenv("RTMPOSE_MODE", raising=False)
    path = Path(__file__).resolve().parents[2] / "ai_services/pose/rtmpose_runner.py"
    spec = importlib.util.spec_from_file_location("gpu_guard_runner", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def test_missing_cuda_fails_without_loading_cpu_model(monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        __file__=__file__,
        get_available_providers=lambda: ["CPUExecutionProvider"],
    ))
    runner = load_runner(monkeypatch)
    assert runner.RTM_DEVICE == "cuda"
    with pytest.raises(RuntimeError, match="不会改用 CPU"):
        runner.runtime_info()


def test_silent_cpu_session_fallback_is_rejected(monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        __file__=__file__,
        get_available_providers=lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"],
    ))
    cpu_model = SimpleNamespace(session=SimpleNamespace(
        get_providers=lambda: ["CPUExecutionProvider"],
    ))
    def fake_body(**kwargs):
        return SimpleNamespace(det_model=cpu_model, pose_model=cpu_model)
    fake_body.MODE = {"balanced": {"det": "yolox-m", "det_input_size": (640, 640)}}
    monkeypatch.setitem(sys.modules, "rtmlib", SimpleNamespace(Body=fake_body))
    runner = load_runner(monkeypatch)
    with pytest.raises(RuntimeError, match="实际未使用 CUDAExecutionProvider"):
        runner.runtime_info()


def test_default_upgrade_keeps_existing_detector(monkeypatch):
    captured = {}
    def fake_body(**kwargs):
        captured.update(kwargs)
        model = SimpleNamespace(session=SimpleNamespace(
            get_providers=lambda: ["CPUExecutionProvider"]))
        return SimpleNamespace(det_model=model, pose_model=model)
    fake_body.MODE = {"balanced": {"det": "yolox-m", "det_input_size": (640, 640)}}
    monkeypatch.setitem(sys.modules, "rtmlib", SimpleNamespace(Body=fake_body))
    runner = load_runner(monkeypatch)
    # This test checks model selection only; real CUDA is verified separately.
    runner.RTM_DEVICE = "cpu"
    info = runner.runtime_info()
    assert captured["mode"] == "performance"
    assert captured["det"] == "yolox-m"
    assert captured["det_input_size"] == (640, 640)
    assert info["pose_model"] == "RTMPose-X"
    assert info["detector_model"] == "YOLOX-M"
