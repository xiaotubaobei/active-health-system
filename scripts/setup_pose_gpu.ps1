# One-time setup; isolate pose CUDA dependencies from backend/global Python.
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
$Pose = Join-Path $Root "ai_services\pose"
$PosePython = Join-Path $Pose ".venv\Scripts\python.exe"
if (-not (Test-Path $PosePython)) {
    python -m venv (Join-Path $Pose ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Cannot create pose Python environment." }
}
# Remove CPU ORT first, including any shared files left by an older install.
& $PosePython -m pip uninstall -y onnxruntime
if ($LASTEXITCODE -ne 0) { throw "Cannot remove CPU ONNX Runtime." }
& $PosePython -m pip install -r (Join-Path $Pose "requirements-gpu.txt")
if ($LASTEXITCODE -ne 0) { throw "CUDA dependencies could not be installed." }
& $PosePython -m pip install --no-deps "rtmlib==0.0.15"
if ($LASTEXITCODE -ne 0) { throw "rtmlib could not be installed." }
& $PosePython -m pip install --force-reinstall --no-deps "onnxruntime-gpu==1.21.1"
if ($LASTEXITCODE -ne 0) { throw "GPU ONNX Runtime could not be installed." }
$env:RTMPOSE_BACKEND = "onnxruntime"
$env:RTMPOSE_DEVICE = "cuda"
Push-Location $Pose
try {
    & $PosePython -c "from rtmpose_runner import runtime_info; print(runtime_info())"
    if ($LASTEXITCODE -ne 0) { throw "CUDA model check failed; no CPU fallback is allowed." }
}
finally { Pop-Location }
