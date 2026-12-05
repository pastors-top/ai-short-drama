# Independent MiniMax H3 runtime

The platform uses this PyTorch package, not a ComfyUI service or Python library.
Checkpoint paths are operator-owned and resolved by `config/model-selection.json`.
The four selected weights stay in their existing model directory; they are not
copied into this package. Qwen tokenizer data is bundled locally. The image worker
also bundles its own CLIP tokenizer under `workers/local-worker/sd1_tokenizer`.

## Implementation

- Seek/read safetensors loader avoids the Windows mmap access violation observed
  with the 20 GB DiT checkpoint. It materializes the requested tensor only.
- INT8 ConvRot and NVFP4 AWQ matrices are expanded in output-row blocks. DiT and
  text layers stream through the GPU; the full dense model is never resident.
- Qwen3-VL includes the 27-layer visual tower, three DeepStack features and
  multi-axis rotary positions; two reference images are resized to at most 384
  pixels on the long edge. Total text and visual token count is capped at 512,
  with an explicit error rather than silent truncation.
- The selected TURBO profile uses 8-step dual-clock Euler with native flow,
  video/audio shifts 12/3, and separate video/audio latent streams. The current
  TURBO profile accepts text-only input; reference-frame conditioning is rejected.
- Video/audio VAEs load one direction at a time; video decoding tiles spatially
  and temporally. FFmpeg emits H.264/AAC, then the external adapter checks both
  streams and fully decodes the file before publication.

## Local environment

The validation interpreter is `.temp/native-h3-venv/Scripts/python.exe`, created
from the regular Python 3.12 installation with system-site-packages, not from
ComfyUI's interpreter. PyTorch 2.11.0+cu128 and Transformers 5.22.2 are currently
installed on this machine. `einops==0.8.1` was added to the venv. No model downloads
are performed. Recreate an environment with the dependencies in pyproject.toml
and install this package using `python -m pip install --no-deps -e workers/native-h3`.
Set the profile's python_path to that interpreter. An editable installation must
retain this source directory. FFmpeg and ffprobe paths are set by the local worker.

## Validation boundary

The selected TURBO profile has passed an independent text-to-AV execution at
1248×704, 22 frames and 8 steps; content quality is separately reviewed.
Reference-image conditioning is implemented but remains pending real GPU
validation and acceptance. Each ordered reference must identify a project PNG by
asset ID and SHA-256, role and label. It feeds both the Qwen vision encoder and
the video VAE/DiT reference block. Hybrid reference plus keyframe tasks are
explicitly rejected. Up to nine images are accepted subject to the 4096-token
conditioning budget; this does not imply every nine-image geometry fits. The
four external checkpoints are verified against pinned SHA-256 identities.

Source provenance and required notices are in SOURCES.md, NOTICE.md and LICENSE*.
The independent-runtime requirement does not erase upstream source attribution
or change checkpoint licensing.
