"""Real GPU/video smoke. Creates one clearly named acceptance training record."""
import argparse
import json
from pathlib import Path
import time
import uuid
import httpx

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("--base", default="http://127.0.0.1:18173/api")
    parser.add_argument("--session-id", type=int, help="Resume this script's unfinished acceptance record")
    parser.add_argument("--exercise-id", default="jump_jack")
    parser.add_argument("--exercise-name", default="开合跳")
    parser.add_argument("--video", default="demo_videos/jump_jack/repcount_stu10_31.mp4")
    args = parser.parse_args()
    video = args.video
    output = ROOT / "runtime_logs/server-acceptance.json"
    start = time.monotonic()
    with httpx.Client(timeout=300, trust_env=False) as client:
        if args.direct:
            r = client.post("http://127.0.0.1:18177/evaluate", json={"video_path": video, "exercise_name": args.exercise_name})
            if r.status_code != 200:
                raise RuntimeError(f"Assessment HTTP {r.status_code}: {r.text[:1000]}")
            result = r.json()
        else:
            r = client.post(f"{args.base}/auth/login", json={"username": "demo", "password": "123456"})
            r.raise_for_status()
            login = r.json()
            client.headers["Authorization"] = f"Bearer {login['token']}"
            try:
                sid = args.session_id
                if sid is None:
                    r = client.post(f"{args.base}/sessions/start", json={"user_id": login["user"]["id"],
                        "exercise_id": args.exercise_id, "exercise_name": f"{args.exercise_name}（服务器验收）",
                        "start_key": uuid.uuid4().hex})
                    r.raise_for_status()
                    sid = r.json()["session"]["id"]
                print(f"Acceptance session {sid}", flush=True)
                r = client.post(f"{args.base}/pose/infer-video", json={"video_path": video, "sample_hz": 10, "exercise_id": args.exercise_id})
                r.raise_for_status()
                pose = r.json()
                assert pose["estimator"]["device"] == "cuda"
                assert pose["coco17_frames"]
                summary = {"source": "offline_video", "estimator": pose["estimator"],
                    "sequences": {"coco17": {"frames": pose["coco17_frames"]}}}
                r = client.put(f"{args.base}/sessions/{sid}/draft", params={"user_id": login["user"]["id"]},
                    json={"video_path": video, "pose_summary": summary})
                r.raise_for_status()
                r = client.post(f"{args.base}/sessions/{sid}/finish", json={"video_path": video, "pose_summary": summary})
                if r.status_code != 200:
                    raise RuntimeError(f"Finish HTTP {r.status_code}: {r.text[:1000]}")
                r.raise_for_status()
                archived = r.json()
                r = client.get(f"{args.base}/reports/{sid}")
                r.raise_for_status()
                assert r.json()["report"]["id"] == archived["report"]["id"]
                result = {"session_id": sid, "pose_frames": len(pose["coco17_frames"]),
                          "estimator": pose["estimator"], "assessment": archived["report"]["cot"],
                          "analysis": archived["analysis"]}
                assert result["assessment"]["mode"] == "model"
            finally:
                client.post(f"{args.base}/auth/logout")
    result["elapsed_sec"] = round(time.monotonic() - start, 2)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
