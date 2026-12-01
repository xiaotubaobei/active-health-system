"""Configuration guards only; these mocks do not validate CUDA execution."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


def load_runner(monkeypatch):
    monkeypatch.delenv("RTMPOSE_DEVICE", raising=False)
    monkeypatch.delenv("RTMPOSE_BACKEND", raising=False)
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
    monkeypatch.setitem(sys.modules, "rtmlib", SimpleNamespace(
        Body=lambda **kwargs: SimpleNamespace(det_model=cpu_model, pose_model=cpu_model),
    ))
    runner = load_runner(monkeypatch)
    with pytest.raises(RuntimeError, match="实际未使用 CUDAExecutionProvider"):
        runner.runtime_info()
