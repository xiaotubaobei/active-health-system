"""Use pose/.venv Python. Check real CUDA kernels on a local human video."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai_services/pose"))
# Import the runner before ORT to apply the Conda/Windows runtime workaround.
import rtmpose_runner as runner
import cv2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not runner.RTM_DEVICE.startswith("cuda"):
        raise SystemExit("This check requires RTMPOSE_DEVICE=cuda.")
    if not args.video.is_file():
        raise SystemExit("Video does not exist.")

    import onnxruntime as ort
    ort.preload_dlls(directory="")
    cap = cv2.VideoCapture(str(args.video))
    frames = []
    try:
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        for fraction in (0.2, 0.5, 0.8):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(count * fraction))
            ok, frame = cap.read()
            if ok:
                frames.append(frame)
    finally:
        cap.release()
    if len(frames) != 3:
        raise SystemExit("Could not decode three video frames.")

    with tempfile.TemporaryDirectory(prefix="pose-cuda-profile-", ignore_cleanup_errors=True) as tmp:
        original_session = ort.InferenceSession
        profiles = []

        def profiled_session(*a, **kw):
            opts = ort.SessionOptions()
            opts.enable_profiling = True
            opts.profile_file_prefix = str(Path(tmp) / f"model_{len(profiles)}")
            profiles.append(opts.profile_file_prefix)
            kw["sess_options"] = opts
            return original_session(*a, **kw)

        ort.InferenceSession = profiled_session
        try:
            info = runner.runtime_info()
        finally:
            ort.InferenceSession = original_session
        body = runner._body()
        body(frames[0])  # CUDA warmup is excluded from the reported timings.
        times = []
        people = []
        for frame in frames:
            start = time.perf_counter()
            keypoints, _ = body(frame)
            times.append(round((time.perf_counter() - start) * 1000, 2))
            people.append(len(keypoints))
        kernels = {}
        for name, model in (("detector", body.det_model), ("pose", body.pose_model)):
            events = json.loads(Path(model.session.end_profiling()).read_text())
            counts = Counter(e.get("args", {}).get("provider") for e in events
                             if e.get("cat") == "Node" and e.get("args", {}).get("provider"))
            if not counts.get("CUDAExecutionProvider"):
                raise SystemExit(f"No real CUDA kernels recorded for {name}.")
            kernels[name] = dict(counts)
        if not all(people):
            raise SystemExit("Human detection failed on a sampled frame.")
        result = {"video": args.video.name, **info, "sampled_frames": 3,
                  "people_per_frame": people, "warmed_frame_ms": times,
                  "mean_frame_ms": round(sum(times) / len(times), 2),
                  "profiled_node_events": kernels}
        if args.output:
            args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
