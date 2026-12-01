"""Linux server lifecycle; services stay private and are accessed over SSH."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runtime_logs/server"
PID = RUN / "supervisor.pid"


def running():
    try:
        pid = int(PID.read_text())
        command = Path(f"/proc/{pid}/cmdline").read_bytes()
        return pid if b"server_stack.py" in command and b"run" in command else None
    except (OSError, ValueError):
        return None


def run():
    RUN.mkdir(parents=True, exist_ok=True)
    PID.write_text(str(os.getpid()))
    env = {**os.environ, "ENABLE_DEMO_ACCOUNTS": os.getenv("ENABLE_DEMO_ACCOUNTS", "true"),
           "AI_POSE_URL": "http://127.0.0.1:18171", "AI_VIDEO_COT_URL": "http://127.0.0.1:18177",
           "AI_BEHAVIOR_URL": "", "AI_POSE_KB_URL": "", "AI_VIDEO_GEN_URL": "",
           "AI_PARSING_URL": "", "AI_VISUAL_ENCODER_URL": "",
           "ALLOWED_ORIGINS": "http://127.0.0.1:18173,http://localhost:18173",
           "RTMPOSE_DEVICE": "cuda", "RTMPOSE_MODE": "performance", "RTMPOSE_BACKEND": "onnxruntime",
           "VIDEO_COT_BACKEND": "qwen", "QWEN_MODEL_PATH": os.getenv("QWEN_MODEL_PATH", "/mnt/sda/SHARE/liudawei/ckpts/Qwen/Qwen3.5-9B"),
           "PYTHONUNBUFFERED": "1"}
    children = []
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        for name, python, app, port, extra in [
            ("pose", ".venv-pose-gpu/bin/python", "ai_services.pose.main:app", 18171,
             {"CUDA_VISIBLE_DEVICES": os.getenv("POSE_GPU", "3")}),
            ("qwen", ".venv-model/bin/python", "ai_services.video_cot.main:app", 18177,
             {"CUDA_VISIBLE_DEVICES": os.getenv("QWEN_GPU", "2")}),
            ("web", ".venv/bin/python", "deploy.server_app:app", 18173, {}),
        ]:
            with (RUN / f"{name}.log").open("ab") as log:
                child = subprocess.Popen([str(ROOT / python), "-m", "uvicorn", app,
                    "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT,
                    env={**env, **extra}, stdout=log, stderr=log)
                children.append(child)
        (RUN / "children.json").write_text(json.dumps([p.pid for p in children]))
        while all(p.poll() is None for p in children):
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
        PID.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["start", "stop", "status", "run"])
    command = parser.parse_args().command
    if command == "run":
        run()
    elif command == "start":
        if running():
            print("Already running", running())
            return
        RUN.mkdir(parents=True, exist_ok=True)
        with (RUN / "supervisor.log").open("ab") as log:
            p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "run"], cwd=ROOT,
                start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        print("Starting", p.pid)
    elif command == "stop":
        pid = running()
        if pid:
            os.kill(pid, signal.SIGTERM)
            print("Stopping server stack")
            deadline = time.monotonic() + 45
            while running() == pid and time.monotonic() < deadline:
                time.sleep(.2)
            if running() == pid:
                raise SystemExit("Stop timed out; inspect supervisor.log before restarting")
    else:
        print("Supervisor", running())
        for name, port, endpoint in [("web", 18173, "/api/health"), ("pose", 18171, "/estimator"), ("qwen", 18177, "/health")]:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{endpoint}", timeout=10) as r:
                    print(name, r.read().decode())
            except Exception as exc:
                print(name, str(exc))


if __name__ == "__main__":
    main()
