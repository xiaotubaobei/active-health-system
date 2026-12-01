"""Start real GPU pose inference and the remaining AI demonstration services."""
import os
from pathlib import Path
import subprocess
import sys


SERVICES = [
    ("pose.main:app", 8101),
    ("pose_kb.main:app", 8102),
    ("video_gen.main:app", 8103),
    ("parsing.main:app", 8104),
    ("visual_encoder.main:app", 8105),
    ("behavior.main:app", 8106),
    ("video_cot.main:app", 8107),
]


def main():
    root = Path(__file__).resolve().parents[1] / "ai_services"
    pose_python = root / "pose" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not pose_python.is_file():
        raise SystemExit("Missing GPU pose environment. Run scripts/setup_pose_gpu.ps1 first.")
    env = {**os.environ, "RTMPOSE_DEVICE": "cuda", "RTMPOSE_BACKEND": "onnxruntime"}
    procs = []
    try:
        for mod, port in SERVICES:
            python = str(pose_python) if port == 8101 else sys.executable
            p = subprocess.Popen(
                [python, "-m", "uvicorn", mod, "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                cwd=root, env=env,
            )
            procs.append(p)
            print(f"started {mod} on {port}", flush=True)
        # Stop the suite if any child fails, instead of leaving a partial startup.
        while True:
            for p in procs:
                try:
                    code = p.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
                raise SystemExit(code or 1)
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
