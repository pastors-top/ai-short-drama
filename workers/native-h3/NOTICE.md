The H3 DiT model, Qwen3-VL text/vision implementation, sampler, and video/audio
VAE adapted algorithms originate in the ComfyUI distribution identified in
SOURCES.md. These adapted portions retain GPL-3.0-or-later notices. The GNU GPL
text is included in LICENSE and LICENSE-ComfyUI.

The INT8 ConvRot / NVFP4 reference quantization algorithms originate in
comfy_kitchen (Apache-2.0); see native_h3/quantization.py and its retained notices.
Tokenizer data origins are documented in SOURCES.md.

All production integration is package-local PyTorch code. This package does not
invoke or import ComfyUI, nor read executable code from its installation at runtime.
Source attribution does not imply a runtime dependency, endorsement, or model-weight
license grant.
