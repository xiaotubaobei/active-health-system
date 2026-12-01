# 24 服务器运行说明

项目：`/mnt/sda/SHARE/zhangshufan2/code/active-health-system`。
网站、API、SQLite 数据库、上传视频、演示视频、RTMPose 和 Qwen 全部在服务器上。
本地电脑只打开网页并保持 SSH 映射连接。服务器关机或 SSH 连接断开时无法访问。

## 日常使用

本地 PowerShell 在项目目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/connect_server24.ps1
```

保持窗口打开，浏览器访问 http://127.0.0.1:18173 。现有账号和历史记录来自迁移时的数据库快照。
原本 5173 端口是本地开发版，与服务器版的数据互不同步。迁移后请使用 18173。

服务器管理：

```bash
cd /mnt/sda/SHARE/zhangshufan2/code/active-health-system
.venv/bin/python scripts/server_stack.py start
.venv/bin/python scripts/server_stack.py status
.venv/bin/python scripts/server_stack.py stop
```

启动后进程独立于 SSH 会话运行；服务器重启后需重新 start。
日志位于 `runtime_logs/server/{web,pose,qwen,supervisor}.log`。
三个服务仅监听服务器回环地址：18173 网站及 `/api`，18171 姿态，18177 Qwen。
默认 Qwen 使用物理 GPU 7，RTMPose 使用物理 GPU 7；可在启动前设置 `QWEN_GPU`、`POSE_GPU`。
CUDA 不可用时会报错，不会改用 CPU 模型推理。

## 模型与评估边界

Qwen 权重：`models/Qwen3.5-9B`，使用指令版，非 Base。
从训练视频均匀抽取最多 12 帧，结合辅助姿态数据生成中文观察、时间点、建议及局限。
分数是尚未经过专家校准的试用评分，不能用来证明临床效果；稀疏抽帧不能精确计次。
没有视频或证据不足时不计分。模型服务失败时训练保留为未完成，可重试结束。
行为识别等原有占位模块尚未接通真实模型，不能把这些字段当作已验证的算法成果。
摄像头骨架预览仍在浏览器运行；视频上传后的 RTMPose/Qwen 推理运行在服务器。

## 环境恢复

Web 环境 `.venv` 使用 `backend/requirements.txt`。
两个模型环境是项目内独立 venv，继承项目内 `.runtime/python` 的 CUDA 包：

```bash
BASE="$PWD/.runtime/python/bin/python"
$BASE -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt httpx
$BASE -m venv --system-site-packages .venv-model
$BASE -m venv --system-site-packages .venv-pose-gpu
.venv-model/bin/python -m pip install -r deploy/requirements-qwen-server.txt
.venv-pose-gpu/bin/python -m pip install -r deploy/requirements-pose-server.txt
.venv-pose-gpu/bin/python -m pip install --no-deps rtmlib==0.0.15
cd frontend
# 重新构建前端需先安装 Node.js 22；本次迁移已保留构建产物。
npm ci
npm run build
```

已验证的基础环境版本见 requirements 注释；恢复到其他环境需重新验收。
RTMPose ONNX 权重缓存位于 `/home/zhangshufan/.cache/rtmlib/hub/checkpoints`。
浏览器姿态模型位于 `frontend/public/models`，不进 Git，构建前需按原项目资产脚本准备。

## 数据与验证

首次迁移使用 `scripts/package_server_migration.py` 生成一致 SQLite 快照，包含上传及演示视频。
该归档只用于首次迁移，后续更新代码不要再次覆盖服务器数据库和上传目录。
更新前备份服务器数据库。数据库、视频、权重和虚拟环境不提交 Git。

```bash
# 会创建一条标注为服务器验收的真实训练记录，使用现有演示视频。
.venv/bin/python scripts/verify_server23.py
```

验证涵盖登录、GPU 姿态分析、Qwen 评估、报告保存及再次读取。
结果保存在 `runtime_logs/server-acceptance.json`；这不是算法准确率或真实手机验收。

23 上的项目服务已停止，原目录保留作迁移备份，不再接收新数据。
基础 CUDA Python 环境已复制到 `.runtime/python`，恢复时需一并准备此目录。

## 2026-12-01 迁移验收

迁移时保留了 4 个用户、29 次训练、23 份报告，32 个视频的 SHA256 与源端一致；4 个模型分片也逐一匹配。
24 上新增第 30 次服务器验收训练：16 秒演示视频得到 48 帧 CUDA 姿态结果，Qwen 观察、报告保存和再次读取通过，总耗时约 35 秒。
该样本返回证据不足、不评分；仅说明完整流程可运行，不代表模型判断准确率已经验收。
