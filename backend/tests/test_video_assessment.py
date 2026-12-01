import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_services.video_cot.assessment import parse_result, parse_generated, resolve_video, compact_pose


def answer(**updates):
    data = {"sufficient_evidence": True, "score": 72, "summary": "观察到抬臂",
            "observations": [{"time_sec": 1.5, "observation": "双手位于肩上方"}],
            "errors": [], "advice": "全身入画继续拍摄", "limitations": ["仅观察抽帧"]}
    return json.dumps({**data, **updates})


def test_evidence_timestamps_and_score_are_validated():
    assert parse_result(answer(), [1.5]).score == 72
    for payload, times in [(answer(), [0]), (answer(score=101), [1.5]),
                            (answer(observations=[]), [1.5]), (answer(score=None), [1.5])]:
        with pytest.raises(ValueError):
            parse_result(payload, times)


def test_insufficient_evidence_cannot_leave_a_score_or_errors():
    result = parse_result(answer(sufficient_evidence=False, score=90, errors=["无依据的问题"]), [1.5])
    assert result.score is None and result.errors == []


def test_private_files_are_not_video_evidence():
    with pytest.raises(ValueError):
        resolve_video("../../.ssh/id_lab_ed25519")
    assert resolve_video("") is None


def test_audio_claims_are_rejected_for_silent_frame_input():
    with pytest.raises(ValueError, match="音频"):
        parse_result(answer(summary="落地声音很大"), [1.5])


def test_frame_indices_use_actual_video_timestamps():
    raw = answer(observations=[{"frame_index": 1, "observation": "双脚分开"}])
    assert parse_generated(raw, [0, 1.467]).observations[0].time_sec == 1.467
    with pytest.raises(ValueError):
        parse_generated(raw, [0])
    with pytest.raises(ValueError):
        parse_generated(answer(observations=[{"frame_index": 0, "observation": "站立"}], errors=["未经验证的膝内扣"]), [0])


def test_insufficient_model_result_never_enters_score_comparisons():
    from app.services.analysis import analysis_summary
    result = analysis_summary({"mode": "model", "status": "insufficient_evidence", "score": 90})
    assert result["score"] is None and result["status"] == "unavailable"


def test_mounted_api_validation_redacts_passwords(store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.main import app
    gateway = FastAPI()
    gateway.mount("/api", app)
    with TestClient(gateway) as client:
        response = client.post("/api/auth/register", json={"username": "u", "password": "x"})
        assert response.status_code == 422
        assert "input" not in response.json()["detail"][0]


def test_pose_prompt_is_sampled_and_ignores_unverified_counts():
    compact = compact_pose({"coco17_frames": [{"t_ms": i} for i in range(1000)],
                            "motion_analysis": {"rep_count": 500}})
    assert len(compact["sampled_frames"]) == 12
    assert compact["sampled_frames"][0]["t_ms"] == 0
    assert compact["sampled_frames"][-1]["t_ms"] == 999
    assert "rep_count" not in str(compact)
    assert compact_pose({"sequences": None})["total_pose_frames"] == 0


def test_failed_real_assessment_keeps_training_open(client, onboard, monkeypatch, store):
    from app.services import ai_client
    from app.models.entities import BehaviorReport
    result, _ = onboard()
    sid = client.post("/sessions/start", json={"user_id": result["user"]["id"],
        "exercise_id": "squat", "exercise_name": "深蹲"}).json()["session"]["id"]
    async def failure(_):
        return {"mode": "local_fallback", "error": "timeout", "score": None}
    monkeypatch.setattr(ai_client, "video_cot_evaluate", failure)
    assert client.post(f"/sessions/{sid}/finish", json={}).status_code == 503
    row = client.get(f"/sessions/{sid}", params={"user_id": result["user"]["id"]}).json()["session"]
    assert row["status"] == "running"
    with store[1]() as db:
        assert db.query(BehaviorReport).count() == 0
