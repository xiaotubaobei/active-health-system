# RTMPose GPU 视频分析

运动页上传视频和演示视频默认使用本机 RTMPose 服务；浏览器摄像头实时骨架仍使用 MediaPipe。这是两个独立入口。

## 已有代码

| 路径 | 说明 |
|------|------|
| `ai_services/pose/main.py` | `POST /infer/video`，`GET /estimator` |
| `ai_services/pose/rtmpose_runner.py` | rtmlib → **COCO-17**，按 `sample_hz` 抽帧 |
| `backend/app/services/ai_client.py` | `pose_infer_video()` 已封装 |

## Windows NVIDIA GPU 启动

```powershell
# 首次安装，需要 NVIDIA 驱动，CUDA/cuDNN 运行库会随依赖下载。
powershell -ExecutionPolicy Bypass -File .\scripts\setup_pose_gpu.ps1
# 单独启动，也可用 start_web.ps1 启动整个网站。
powershell -ExecutionPolicy Bypass -File .\scripts\start_rtmpose.ps1
```

姿态服务使用 `ai_services/pose/.venv`，不修改后端和系统 Python。GPU 依赖见 `requirements-gpu.txt`；rtmlib 通过 `--no-deps` 安装，避免它要求的 CPU `onnxruntime` 覆盖 GPU 模块，安装脚本已处理。原 `requirements.txt` 是手动 CPU 环境依赖，本机启动脚本不再使用它。

默认设备为 `cuda`，GPU 缺失或模型实际退回 CPU 时拒绝就绪，不自动切换 CPU。电脑和手机 HTTPS 启动脚本都使用同一 GPU 环境。首次下载模型需要联网。

## 检查实际运行设备

访问 `http://127.0.0.1:8101/estimator`。该接口真正加载两个模型后才返回：`device` 为 `cuda`，`providers.detector` 和 `providers.pose` 首项均为 `CUDAExecutionProvider`。视频分析结果的 estimator 中同样记录这些信息。

ONNX Runtime 可能保留 CPU provider 执行形状等少量辅助算子，这不等于模型退回 CPU。视频解码和数据整理仍会使用 CPU。

可用 `ai_services/pose/.venv/Scripts/python.exe scripts/smoke_rtmpose.py` 验证真实视频输出。该检查不代替动作计数、质量评分或临床准确性验证。

要确认实际 CUDA 计算（不只查看 provider 配置），运行：

```powershell
ai_services/pose/.venv/Scripts/python.exe scripts/benchmark_pose_gpu.py data/demo_videos/jump_jack/repcount_stu10_31.mp4
```

脚本抽取三个真实视频帧，预热后计时，并检查检测与姿态两个模型的 ONNX profiling 记录中均存在 CUDA 节点。样本需事先下载。

2026-12-01 本机验证：RTX 3060 Laptop 6GB、驱动 576.83、ORT GPU 1.21.1，两个模型实际 CUDA 节点检查通过。三个采样帧预热后平均约 47ms（包含 profiling 开销）。16 秒开合跳视频按 3Hz 分析，返回 48 帧；直连服务约 2.2 秒，经网页登录认证、代理和后端转发约 2.7 秒。后端 148 项测试通过，包含模拟的设备检查测试；真实 CUDA 结论来自上述实际运行。此结果只代表该样本和本机环境。

后端环境变量：`AI_POSE_URL=http://<服务器>:8101`

## 视频路径约定

`/infer/video` 的 `video_path` 必须是 **pose 进程能读到的本地路径**（与后端 `DATA_DIR` 下 `demo_videos/...` 或挂载卷一致）。

## 与前端的关系

- 视频默认请求后端转发到 RTMPose，COCO-17 数据用于骨架播放和训练归档。
- 摄像头实时骨架使用浏览器 MediaPipe，切换服务端模型不会改变摄像头模型。

## 模式说明

`RTMPOSE_MODE`：`lightweight` | `balanced` | `performance`（默认）
分别对应 RTMPose-S / M / X。默认使用 **RTMPose-X（384×288）+ YOLOX-M**，保留原人体检测器，仅升级姿态网络；不是 rtmlib 原生 performance 档的 YOLOX-X 组合。`/estimator` 和视频结果会返回 `pose_model`、`detector_model`，可核对实际选择。更换档位后需重启服务；模型更大不能直接证明运动建议更准确。

2026-12-01 升级前对照：同一开合跳视频的三个采样帧，每帧预热后测三次，RTMPose-M 平均 42.89ms，RTMPose-X 平均 47.90ms（均使用 YOLOX-M、CUDA）。这只是小样本运行验证，没有人工标注精度结论。上文约 47ms、2.2/2.7 秒及 148 项测试记录对应升级前的 M 版本。

升级后验证：实际 X + YOLOX-M 的两个模型均记录到 CUDA 计算节点；经网页代理和认证接口分析同一 16 秒视频，3Hz 返回 48 帧，每帧保持 51 个 COCO-17 坐标/可见性数值，约 4.2 秒。完整后端测试中 146 项通过，修正后端环境缺少姿态依赖时的模拟测试隔离后，相关 5 项重新运行全部通过（覆盖原先失败的 3 项）。这些检查不代表真实动作评分精度验收。
