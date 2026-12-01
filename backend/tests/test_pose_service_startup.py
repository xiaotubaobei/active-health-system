"""Both supported pose launch styles must resolve their video runner."""
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("package_launch", [True, False])
def test_pose_runner_import_for_launch_styles(package_launch):
    root = Path(__file__).resolve().parents[2]
    code = r"""
import runpy, sys, types
from pathlib import Path
from fastapi.testclient import TestClient
root = Path(sys.argv[1])
package_launch = sys.argv[2] == 'True'
sys.path.insert(0, str(root / 'ai_services'))
runner = types.ModuleType('runner')
runner.RTM_BACKEND = 'test'
runner.RTM_MODE = 'test'
runner.estimator_name = lambda: 'test-estimator'
runner.runtime_info = lambda: {'device': 'test', 'providers': {}}
runner.process_video = lambda path, sample_hz: {'mode': 'test', 'coco17_frames': []}
if package_launch:
    sys.modules['pose.rtmpose_runner'] = runner
    from pose.main import app
else:
    sys.path.insert(0, str(root / 'ai_services' / 'pose'))
    sys.modules['rtmpose_runner'] = runner
    app = runpy.run_path(str(root / 'ai_services' / 'pose' / 'main.py'))['app']
with TestClient(app) as client:
    response = client.get('/estimator')
    assert response.status_code == 200, response.text
    assert response.json()['estimator'] == 'test-estimator'
    response = client.post('/infer/video', json={'video_path': str(root / 'README.md')})
    assert response.status_code == 200, response.text
    assert response.json()['mode'] == 'test'
"""
    result = subprocess.run(
        [sys.executable, '-c', code, str(root), str(package_launch)],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
