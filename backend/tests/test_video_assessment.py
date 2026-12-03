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
    raw = json.dumps({"activity": "squat", "observations": [{"frame_index": 1, "hands": "chest", "feet": "apart", "visibility": "full_body"}]})
    assert parse_generated(raw, [0, 1.467]).observations[0].time_sec == 1.467
    with pytest.raises(ValueError):
        parse_generated(raw, [0])
    with pytest.raises(ValueError):
        parse_generated('{"observations": [], "score": 90}', [0])


def test_visual_schema_rejects_invented_claims_duplicates_and_coerced_indices():
    item = {"frame_index": 0, "hands": "chest", "feet": "apart", "visibility": "full_body"}
    for observations in [[{**item, 'observation': '准备下蹲，核心稳定'}],
                         [{**item, 'hands': '核心收紧'}], [item, item],
                         [{**item, 'frame_index': True}], [{**item, 'frame_index': '0'}]]:
        with pytest.raises(ValueError):
            parse_generated(json.dumps({'activity': 'squat', 'observations': observations}), [0])
    unknown = {key: 'unknown' for key in ('hands', 'feet', 'visibility')}
    result = parse_generated(json.dumps({'activity': 'squat', 'observations': [{'frame_index': 0, **unknown}]}), [0])
    assert result.observations == [] and result.score is None
    assert parse_generated('```json\n' + json.dumps({'activity': 'squat', 'observations': [item]}) + '\n```', [0]).observations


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


def test_server_measurements_reach_model_and_survive_unscored_result(monkeypatch):
    import io
    from contextlib import nullcontext
    from types import SimpleNamespace
    from ai_services.video_cot import assessment
    from test_squat_measurements import sequence, cycle
    received = {}
    trusted = sequence(cycle()*2)
    def open_pose(request, timeout):
        received['request'] = json.loads(request.data)
        return io.BytesIO(json.dumps(trusted).encode())
    monkeypatch.setattr('urllib.request.urlopen', open_pose)
    monkeypatch.setattr(assessment, 'resolve_video', lambda _: Path('trusted-owned-video.mp4'))
    def frames(path, **kwargs):
        received['events'] = kwargs['key_times']
        return [(0, 'image'), (1.5, 'image')], 6.6
    monkeypatch.setattr(assessment, 'sample_video', frames)
    class Inputs(dict):
        def to(self, device): return self
    class Processor:
        def apply_chat_template(self, messages, **kwargs):
            received['evidence'] = json.loads(messages[1]['content'][0]['text'])
            return Inputs(input_ids=SimpleNamespace(shape=[1, 10]))
        def batch_decode(self, *args, **kwargs):
            return [json.dumps({'activity': 'squat', 'observations': [{'frame_index': 0, 'hands': 'chest',
                                                'feet': 'apart', 'visibility': 'full_body'}]})]
    class Output:
        def __getitem__(self, _): return self
    model = SimpleNamespace(device='cuda:0', generate=lambda **_: Output())
    monkeypatch.setattr(assessment, 'load_model', lambda: (Processor(), model))
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(inference_mode=nullcontext))
    result = assessment.evaluate(assessment.AssessmentInput(video_path='owned.mp4', exercise_name='深蹲',
        pose_summary={'motion_analysis': {'rep_count': 999}, 'source': 'UNTRUSTED_CLIENT_INSTRUCTION'}))
    assert received['request']['sample_hz'] == 10
    assert received['evidence']['measurements']['rep_count'] == 2
    assert received['evidence']['measurements']['cycle_summary']['descent_sec']['samples'] == 2
    assert received['evidence']['measurements']['measurement_summary']['left_knee_deg']['samples'] == len(trusted['coco17_frames'])
    assert received['evidence']['measurements']['quality']['rejection_reasons'] == {}
    assert len(received['events']) == 6
    assert 'curve' not in received['evidence']['measurements']
    assert 'pose' not in received['evidence']
    assert 'UNTRUSTED_CLIENT_INSTRUCTION' not in json.dumps(received['evidence'])
    assert result['status'] == 'observation_only' and result['score'] is None
    assert result['motion_analysis']['rep_count'] == 2
    assert len(result['motion_analysis']['curve']) == len(trusted['coco17_frames'])
    assert '2 个完整动作周期' in result['summary']
    assert result['visual_attributes'][0]['time_sec'] == 0
    assert result['postprocessing']['summary_source'] == 'server_measurements'


def test_measurement_conclusions_ignore_model_fabricated_numbers_and_advice():
    from ai_services.video_cot.assessment import ground_measurement_report
    data = json.loads(answer(summary='完成999次，重心控制良好，动作标准', advice='注意核心收紧'))
    motion = {'version': 'squat2d-v2', 'status': 'ok', 'rep_count': 2,
              'capture_guidance': ['部分髋、膝或踝关键点不可信，请让腿部完整入画。'],
              'cycle_summary': {'descent_sec': {'median': .5}, 'ascent_sec': {'median': .8}}}
    result = ground_measurement_report(data, motion)
    assert result['score'] is None
    assert '2 个完整动作周期' in result['summary'] and '999' not in result['summary']
    assert '0.50 秒和 0.80 秒' in result['summary']
    assert result['advice'] == motion['capture_guidance'][0]
    assert '核心' not in result['advice'] and '动作标准' not in result['summary']
    for evidence in [{'version': 'v2', 'status': 'partial', 'detected_complete_cycles': 2},
                     {'version': 'v2', 'status': 'insufficient_evidence'}, {}]:
        report = ground_measurement_report(data, evidence)
        assert report['summary'] and report['advice'] and report['score'] is None
        assert '2 个完整动作周期' not in report['summary']
        if evidence.get('status') == 'partial':
            assert '2 个完整周期' in report['summary'] and '不是整段总次数' in report['summary']
    from app.services.analysis import analysis_summary
    assert analysis_summary({'mode': 'model', 'status': 'observation_only', 'score': 90})['score'] is None


def test_sampling_keeps_start_bottom_end_for_first_middle_last_cycles():
    from ai_services.video_cot.assessment import select_frame_indices
    reps = [{'start_sec': i * 2 + .1, 'bottom_sec': i * 2 + .6, 'end_sec': i * 2 + 1.4} for i in range(20)]
    indices = select_frame_indices(1350, 30, rep_intervals=reps)
    assert len(indices) == 12 and indices == sorted(set(indices))
    for i in (0, 10, 19):
        assert all(round(t * 30) in indices for t in reps[i].values())
    assert 0 in indices and 1349 in indices
    assert len(select_frame_indices(2, 30)) == 2
    assert len(select_frame_indices(100, 30, key_times=[float('nan'), 1])) == 12


def test_wrong_or_unrecognizable_activity_cannot_publish_a_squat_count():
    from ai_services.video_cot.assessment import check_squat_activity, ground_measurement_report
    motion = {'version': 'squat2d-v3', 'status': 'ok', 'rep_count': 2, 'detected_complete_cycles': 2}
    for activity in ('situp', 'pushup', 'uncertain'):
        checked = check_squat_activity(motion, activity)
        assert checked['rep_count'] is None and checked['status'] == 'insufficient_evidence'
        assert checked['detected_complete_cycles'] == 2
        result = ground_measurement_report(json.loads(answer()), checked)
        assert '确认视频中的动作' in result['summary'] and '更换动作或视频' in result['advice']
    assert motion['rep_count'] == 2
    assert check_squat_activity(motion, 'squat')['rep_count'] == 2


def test_archiving_prefers_server_measurement_over_client_count(client, onboard, monkeypatch):
    from app.services import ai_client
    result, _ = onboard()
    sid = client.post('/sessions/start', json={'user_id': result['user']['id'],
        'exercise_id': 'squat', 'exercise_name': '深蹲'}).json()['session']['id']
    measured = {'version': 'squat2d-v2', 'source': 'server_pose_sequence', 'status': 'ok', 'rep_count': 2,
                'quality': {'rejection_reasons': {'multiple_people': 2}},
                'measurement_summary': {'left_knee_deg': {'samples': 18, 'min': 85, 'max': 173, 'median': 140}},
                'capture_guidance': ['只保留一名训练者']}
    async def assessment(_):
        return {'mode': 'model', 'status': 'observation_only', 'score': None, 'motion_analysis': measured}
    monkeypatch.setattr(ai_client, 'video_cot_evaluate', assessment)
    response = client.post(f'/sessions/{sid}/finish', json={'pose_summary': {'motion_analysis': {'rep_count': 999}}})
    assert response.status_code == 200
    data = client.get(f'/reports/{sid}').json()
    assert data['session']['pose_summary']['motion_analysis'] == measured
    assert data['report']['cot']['motion_analysis'] == measured
    assert data['analysis']['score'] is None
    entries = client.get(f"/users/{result['user']['id']}/kb/entries").json()
    assert entries[0]['pose_digest']['motion_analysis'] == measured
