# pipeline-worker

画布任务的执行端。它只向后端发出站请求（注册、心跳、取任务、续租、上传产物、下载输入），所以本机、局域网和云 GPU 服务器上都能跑，不需要对外开放端口。

| 角色 `WORKER_ROLES` | 处理的任务 | 就绪条件 |
|---|---|---|
| `image` | `IMAGE_GENERATE`（小云雀等出图平台） | `config/image-providers.json` 里平台的 CLI 存在 |
| `video` | `VIDEO`（MiniMax H3 fl2va） | `model-selection.json` 的 video 段 `NATIVE_READY`，权重齐全，有 ffmpeg/ffprobe |
| `audio` | `AUDIO_TTS`（Ming TTS） | `model-selection.json` 的 tts 段路径齐全 |
| `render` | `CANVAS_RENDER`、`FRAME_EXTRACT` | 有 ffmpeg/ffprobe |

角色条件不满足时启动日志会列出原因，该角色的任务不会派给这台机器。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `CONTROL_URL` | `http://127.0.0.1:18080` | 后端地址；非本机地址必须是 https |
| `WORKER_TOKEN` | — | 与后端 `WORKER_TOKEN` 相同 |
| `WORKER_ROLES` | `image,video,audio,render` | 逗号分隔 |
| `WORKER_ID` | `主机名-角色` | 重启沿用同一 ID，才能接回自己的租约 |
| `WORKER_STATE_DIR` | `storage/.worker-state/<ID>` | 任务工作区、输入缓存、出图提交记录 |
| `FFMPEG` / `FFPROBE` | PATH 中查找 | |
| `IMAGE_PROVIDERS_FILE` | `config/image-providers.json` | |
| `MODEL_SELECTION_FILE` | `config/model-selection.json` | 云上换一份 Linux 路径的配置 |
| `WORKER_TIMEOUT_SECONDS` | `7200` | 单个任务上限 |
| `WORKER_POLL_SECONDS` | `3` | 没任务时的轮询间隔 |
| `WORKER_IDLE_EXIT_SECONDS` | `0`（不退出） | 空闲这么久后自动退出，按时计费的云机用 |

## 本机

```powershell
$env:WORKER_TOKEN = '<与后端一致>'
$env:WORKER_ROLES = 'image,audio,render'   # 显卡空闲时再加 video
py workers\pipeline-worker\worker.py
```

联调可以直接用 `py tests\canvas\devstack.py --roles render,audio`，它会一并起数据库、后端和 worker。

## 云 GPU 服务器

1. 后端要能被云机访问到，且走 https（反向代理或隧道均可）。worker 不需要入站端口。
2. 镜像在 `deployment/gpu-worker/`（CUDA 12.8 + Python 3.12；H3 与 Ming 的 transformers 主版本冲突，镜像里分装 `/opt/h3`、`/opt/ming` 两个 venv）。权重不进镜像。在仓库根目录构建：

```bash
docker build -f deployment/gpu-worker/Dockerfile -t short-drama-gpu-worker .   # 只要视频：--build-arg WITH_MING=0
```

3. 云机上准备 `.models/`：`diffusion_models/`、`text_encoders/`、`vae/` 下的 H3 四个文件，以及 `tts/Ming-3.0-tts-0.5B/` 的 `weights/` 与 `runtime/`（含 `repo/`，venv 不需要）。然后：

```bash
docker run -d --gpus all --restart on-failure \
  -v /data/models:/app/.models:ro -v /data/worker-state:/state \
  -e CONTROL_URL=https://studio.example.com -e WORKER_TOKEN=... -e WORKER_ID=gpu-a100-1 \
  short-drama-gpu-worker
```

镜像默认 `WORKER_ROLES=video,audio,render`，连续 900 秒没有任务就以退出码 0 结束；`--restart on-failure` 只在异常退出时重启，所以空闲后容器停下，可据此关停按时计费的云机。常驻时传 `-e WORKER_IDLE_EXIT_SECONDS=0`。镜像内配置是 `deployment/gpu-worker/model-selection.linux.json`。不用容器时，按该文件把两个 python 路径改成云机上的 venv，再以 `MODEL_SELECTION_FILE` 指向它运行 `worker.py`。

产物经 HTTP 上传回后端，后端校验 sha256 与媒体类型后发布到 `storage/`；输入（首帧、参考图）由 worker 按需下载并按 sha256 缓存。出图建议只在一台机器上开 `image` 角色——同一平台的出图任务后端本就串行派发。

## 测试

```powershell
py workers\pipeline-worker\test_pipeline_worker.py
py tests\canvas\integration.py
```
