# 仅启动本地 RTMPose 姿态服务（8101）
$Root = Split-Path $PSScriptRoot -Parent
$Pose = Join-Path $Root "ai_services\pose"
$ErrorActionPreference = "Stop"
$PosePython = Join-Path $Pose ".venv\Scripts\python.exe"
if (-not (Test-Path $PosePython)) { & "$PSScriptRoot\setup_pose_gpu.ps1" }
if (-not $env:RTMPOSE_MODE) { $env:RTMPOSE_MODE = "performance" }
$env:RTMPOSE_BACKEND = "onnxruntime"
$env:RTMPOSE_DEVICE = "cuda"
Write-Host "启动 RTMPose GPU @ http://127.0.0.1:8101"
Set-Location $Pose
& $PosePython main.py
