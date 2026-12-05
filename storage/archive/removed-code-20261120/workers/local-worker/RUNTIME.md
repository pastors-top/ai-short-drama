# 本地 Worker 运行时口径

## 小说工作台独立复核（2026-11-13）

小说任务要求已安装的两个不同本地模型。控制面和 Worker 必须指向同一 Ollama 实例；
控制面的 `app.ollama.model` 与 Worker 的 `OLLAMA_MODEL` 对齐，控制面的
`app.reference.review-model`（也可用 `REFERENCE_REVIEW_MODEL`）与 Worker 的
`REFERENCE_REVIEW_MODEL` 对齐。`REFERENCE_ALLOWED_MODELS` 必须包含这两个名称。
名称不同但 digest 相同的别名不算独立模型，缺少复核配置不会回退到生成模型。

小说任务专用 `REFERENCE_NUM_CTX` 默认 32768，`REFERENCE_NUM_PREDICT` 默认 2048。
两模型顺序加载并释放，仍需按实际硬件验证上下文容量与耗时。此配置不修改模型权重，
不训练、不微调，也不更改媒体模型选择。完整运行协议及失败诊断见
`workers/reference-worker/README.md`；上线时后端需应用 V36/V37 迁移并与新 Worker 同步更新。

任务通过只生成待人工审核的候选。真实模型仍可能误拒、漏判，不应把不同模型复核视为真值。

## 当前媒体模型选择（2026-11-12）

当前配置以 `config/model-selection.json` 为准，媒体权重来自
`E:\_下载\夸克下载\ComfyUI-aki\models`。图片主模型为 Anything V5，
视频选择为 MiniMax H3 FL2VA INT8 ConvRot，配套 Qwen3-VL NVFP4/AWQ
编码器、FP16 视频 VAE 和 FP32 音频 VAE。14 个 SD1.5 ControlNet 仅登记，
未接入图片控制输入；Flux AE 独立登记，不绑定到 SD1.5 或 H3。

启动时读取默认配置，或由 `MODEL_SELECTION_FILE` 指定同格式配置。
旧 `IMAGE_MODEL_PATH`、`VIDEO_MODEL_PATH` 和 `IMAGE_TOKENIZER_PATH` 不覆盖所选权重及 tokenizer。
编剧继续使用 `OLLAMA_MODEL`；H3 编码器不能替代独立语言模型。

旧 Wan 原生实现已撤下。H3 原生执行器尚未适配，Worker 不声明 VIDEO，
直接调用视频入口也会明确失败，不回退旧模型。新 Worker 上线不会接收视频任务；
已有运行中的 Worker 需在任务结束后重启才读取新配置。本次未重启服务。
下方内容为历史验证记录，不能证明当前 E 盘模型已运行通过。

本次 E 盘 Anything V5 已经通过原生离线低步数实测：256×256、2 steps、seed 42，
发布 PNG 142398 字节，输出 SHA-256 为
`114b1227f8b446d55eb6ccb1777f5e2fd3b1794242141bb67cf8319bca0e1c6f`。
证据 `.temp/20261112-model-replacement-202510/image-smoke-result.json`；仅证明加载、
出图与文件回读，不代表画质验收。20 个所选文件均重新计算 SHA-256 并登记。

## 解释器

- 绝对路径：`C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe`
- `python --version` 逐字输出：

```
Python 3.12.10
```

## 容器侧

- 镜像：`python:3.12-slim`
- F 盘内嵌 Python 3.13.11、服务器侧 Python 3.14.4 不用于平台。

## 口径声明

- `原生 Windows；WSL2 未实测，待裁定。`
- `PyTorch / CUDA / 驱动未实测，待后续段。`
- `Worker Token 不落源码与镜像，使用受保护配置。`

## 状态

`本段只冻结口径，未装依赖、未启 Worker、未连数据库、未跑 Smoke Test。`

## 垂直切片执行面（2026-11-11）

`worker.py` 通过控制面 HTTP 领取 OUTLINE / CONCEPT_IMAGE 任务，使用环境变量 `WORKER_TOKEN` 认证，不持有数据库凭据。OUTLINE 调用本机 Ollama；图片使用现有 Python 环境中的 PyTorch / Diffusers，从本地完整模型目录或 SD1.5 safetensors 单文件离线加载，子进程限时，不自动下载权重。图片生成后以独占硬链接发布，回读校验 SHA-256 与大小，再报告相对对象键。控制面只能登记 Worker 报告，不能独立读取 Windows 磁盘。

示例（根据实际模型和服务修改）：

```powershell
$env:WORKER_TOKEN = '<与控制面一致的密钥>'
$env:CONTROL_URL = 'http://127.0.0.1:18080'
$env:OLLAMA_MODEL = '<本机 Ollama 模型名>'
$env:IMAGE_MODEL_PATH = '<完整 diffusers 模型目录或 SD1.5 safetensors 文件>'
$env:IMAGE_TOKENIZER_PATH = '<SD1 CLIP tokenizer 目录；单文件模式必填>'
$env:STORAGE_ROOT = 'D:\_code\_pastors\ai-short-drama\storage'
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' workers/local-worker/worker.py
```

可选配置：`WORKER_ID`、`OLLAMA_URL`（仅 HTTP loopback）、`IMAGE_DEVICE`（默认 cuda）、`IMAGE_STEPS`（默认 20）、`IMAGE_SIZE`（默认 512）、`WORKER_TIMEOUT_SECONDS`（默认 600）、`WORKER_POLL_SECONDS`（默认 3）。控制面非本机时应使用受保护网络或 HTTPS。Ctrl+C 请求停止；正在运行的推理至完成或超时后停止。回报网络失败时原样重试，不重复推理；进程退出后未确认的回报不持久化，租约过期后由控制面重新领取。控制面当前租约两小时且无续租，推理和回报必须在租约内完成；过期结果可能留下孤儿文件。图片目录必须支持硬链接。停止、崩溃和租约到期后的临时文件与孤儿文件清理尚未实现。

验证：`& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s workers/local-worker -p test_worker.py -v`。测试使用替身检查协议处理及文件行为，不代表实际模型、GPU、控制面或端到端已验证。本次未安装依赖或启动服务；本地模型、PyTorch、Diffusers 和 CUDA 可用性须在实际环境单独验证。当前未实现注册、心跳、租约续期、取消以及受控下载接口。

新增文件：`worker.py`、`render_image.py`、`test_worker.py`；原 `RUNTIME.md` 已备份到 `.temp/20261111-local-worker-backup/RUNTIME.md`。

## 单文件 checkpoint 离线验证（2026-11-11）

本机 Python 3.12 环境实测 `torch 2.11.0+cu128`、`diffusers 0.42.1`、`transformers 5.22.2`、`safetensors 0.8.0`、`accelerate 1.15.0`，CUDA 可见 NVIDIA GeForce RTX 5060。目标 `F:\comfyui\ComfyUI-aki-v3.2\ComfyUI\models\anything-v5-PrtRE.safetensors` 大小 2,132,626,102 字节；safetensors 元数据 `format=pt`，1133 键，包括文本编码器 197、UNet 686、VAE 248。该结构支持尝试 SD1.5 加载，不代表所有 checkpoint 都兼容。

项目 `sd15-config/` 中五个小型配置于本次从 Hugging Face 官方模型仓库 `https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5` 的 `main` 取得，分别为 model_index.json、unet/config.json、vae/config.json、scheduler/scheduler_config.json、text_encoder/config.json；未下载模型权重。`IMAGE_TOKENIZER_PATH` 实测指向已有 `F:\comfyui\ComfyUI-aki-v3.2\ComfyUI\comfy\sd1_tokenizer`；仅复用 tokenizer 数据，不使用 ComfyUI 平台执行。单文件仅按 SD1.5 配置加载；不应将其他架构 checkpoint 当作已支持。禁用安全检查器，运行环境应依应用场景自行评估内容处理。

已通过 `worker.image` 真实离线生成并发布 256×256 PNG（2 steps、seed 42，提示词 `a small house in a green meadow`），实际回读 143955 字节，SHA-256 `fc9904cbb57493f197fec32e31ddb3debd81e5cae579560839ffd33600563859`，测试产物位于 `.temp/20261111-local-worker-backup/smoke-storage/`。该低步数测试只验证加载、推理和文件存储，不代表画质验收或控制面端到端完成；未启动共享服务或安装依赖。第一次离线加载因缺少 CLIP 配置失败；配置补齐后因 tokenizer 最大长度错误失败，设置 SD1 的 77 后成功。
