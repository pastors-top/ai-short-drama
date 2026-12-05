# syntax=docker/dockerfile:1.7
# 云 GPU Worker：H3 视频 + Ming 配音 + 合成/截帧。权重不进镜像，挂载到 /app/.models。
# 构建（仓库根目录）：docker build -f deployment/gpu-worker/Dockerfile -t short-drama-gpu-worker .
FROM nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    PIP_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cu128
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3.12 python3.12-venv ffmpeg libsndfile1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY deployment/gpu-worker/h3-requirements.txt deployment/gpu-worker/ming-requirements.txt /tmp/
RUN python3.12 -m venv /opt/h3 && /opt/h3/bin/pip install -r /tmp/h3-requirements.txt
# Ming 与 H3 的 transformers 主版本冲突，必须分开装；只跑视频时可 --build-arg WITH_MING=0
ARG WITH_MING=1
RUN if [ "$WITH_MING" = "1" ]; then python3.12 -m venv /opt/ming && /opt/ming/bin/pip install -r /tmp/ming-requirements.txt; fi

WORKDIR /app
COPY workers/pipeline-worker workers/pipeline-worker
COPY workers/local-worker/model_selection.py workers/local-worker/video_infer.py workers/local-worker/
COPY workers/video-worker workers/video-worker
COPY workers/native-h3 workers/native-h3
COPY workers/audio-worker/audio_runtime.py workers/audio-worker/
COPY config/image-providers.json config/
COPY deployment/gpu-worker/model-selection.linux.json config/model-selection.json

RUN useradd -m -u 10001 worker && mkdir -p /app/.models /state && chown worker /state
USER worker
ENV WORKER_ROLES=video,audio,render WORKER_STATE_DIR=/state FFMPEG=/usr/bin/ffmpeg FFPROBE=/usr/bin/ffprobe \
    WORKER_IDLE_EXIT_SECONDS=900
VOLUME ["/app/.models", "/state"]
ENTRYPOINT ["/opt/h3/bin/python", "workers/pipeline-worker/worker.py"]
