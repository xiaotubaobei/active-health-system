from app.models.entities import ExerciseSession, BehaviorReport


def test_report_video_requires_owner_and_supports_seeking(client, onboard, store, tmp_path, monkeypatch):
    from app.services import media_access
    result, _ = onboard()
    uid = result['user']['id']
    monkeypatch.setattr(media_access, 'UPLOAD_DIR', tmp_path)
    folder = tmp_path / 'offline' / str(uid)
    folder.mkdir(parents=True)
    (folder / 'test.mp4').write_bytes(b'0123456789')
    with store[1]() as db:
        session = ExerciseSession(user_id=uid, exercise_id='squat', exercise_name='深蹲', status='finished',
            video_path=f'uploads/offline/{uid}/test.mp4')
        db.add(session); db.flush()
        sid = session.id
        db.add(BehaviorReport(session_id=sid, user_id=uid)); db.commit()
    response = client.get(f'/reports/{sid}/video', headers={'Range': 'bytes=2-5'})
    assert response.status_code == 206
    assert response.content == b'2345'
    assert response.headers['cache-control'] == 'private, no-store'
    onboard('other-user')
    assert client.get(f'/reports/{sid}/video').status_code == 404
    client.cookies.clear()
    assert client.get(f'/reports/{sid}/video').status_code == 401


def test_report_video_never_exposes_another_users_upload(client, onboard, store):
    result, _ = onboard()
    uid = result['user']['id']
    with store[1]() as db:
        session = ExerciseSession(user_id=uid, exercise_id='squat', exercise_name='深蹲', status='finished',
            video_path='uploads/offline/99999/private.mp4')
        db.add(session); db.flush()
        sid = session.id
        db.add(BehaviorReport(session_id=sid, user_id=uid)); db.commit()
    assert client.get(f'/reports/{sid}/video').status_code == 404
