# Native H3 source provenance

This package is a standalone port. At runtime it must not import ComfyUI modules,
launch a ComfyUI service, or read Python code from the source installation.
The selected model weights remain external, operator-owned files.

Local source installation inspected during the port:
`F:\comfyui\ComfyUI-aki-v3.2\ComfyUI`, Git HEAD
`483dae4326356b81de05d27aca3f433dd323cc25`.
That identifies the local checkout; individual files may include local changes.

The H3 model and VAE algorithms are derived from that distribution's
`comfy/ldm/minimax` implementation. The GPL-3.0 license and attribution are retained
in LICENSE, LICENSE-ComfyUI, NOTICE.md and the corresponding source headers.
Framework integration is replaced by package-local PyTorch code, explicit weight
paths, per-layer loading, independent conditioning and media verification.

The quantization implementation references the local `comfy_kitchen` eager
implementation (Apache-2.0); its source notices are retained in the relevant
module. The Qwen tokenizer assets are copied from the local
`comfy/text_encoders/qwen25_tokenizer` directory so that runtime tokenization has
no dependency on that directory. The tokenizer files retain their source data
unchanged; model weights have not been copied into the package.

These source notices do not establish model-weight licensing or generation
quality. Loading and inference validation are recorded separately.

T8 dual-clock Euler and shifted uniform flow schedule were independently adapted
from `minimax-h3-audio-t8/sampling.py`, copyright 2026 MiniMax H3 Audio T8
contributors, GPL-3.0-or-later, local checkout. Only the full-noise text-to-AV
path is implemented. The T8 license is GPL-3.0-or-later and is compatible with
the existing package license; checkpoint licenses are separate.
