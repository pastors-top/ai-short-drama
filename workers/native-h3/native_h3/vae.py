"""Independent MiniMax H3 VAE inference adapters; see LICENSE-ComfyUI."""
from pathlib import Path
import torch
from safetensors.torch import load_file
from safetensors import safe_open
from .vae_video import MiniMaxH3VideoVAE, LATENTS_MEAN, LATENTS_STD, IMAGENET_MEAN, IMAGENET_STD
from .vae_audio import MiniMaxH3AudioVAE
from .reader import ResidentReader, SafeReader
from .loader import LazyLinear


def _load(path, kind, device, dtype, component=None):
    path = str(Path(path))
    device = torch.device(device or ('cuda' if torch.cuda.is_available() else 'cpu'))
    if dtype is None:
        dtype = torch.float16 if device.type == 'cuda' else torch.float32
    with safe_open(path, framework='pt', device='cpu') as f:
        keys = list(f.keys())
        metadata = f.metadata() or {}
    with torch.device('meta'):
        if kind == 'video':
            layers = sum(k.startswith('decoder.transformer_blocks.') and k.endswith('.scale1') for k in keys)
            kept = {(int(k.split('.')[2]), int(k.split('.')[4])) for k in keys if k.startswith('encoder.down.') and k.endswith('.conv1.weight')}
            still = int(metadata.get('h3_t1_output_slice', 3)) if metadata.get('h3_t1_direct') == 'true' else None
            model = MiniMaxH3VideoVAE(num_layers=layers, still_frame=still, encoder_kept_blocks=kept,
                                    encoder=('encoder.conv_in.weight' in keys and component != 'decode'), decoder=(layers > 0 and component != 'encode'))
        else:
            model = MiniMaxH3AudioVAE()
    # Quantized projections are expanded in bounded row chunks, same as the DiT.
    # The video VAE is small enough to keep those chunks resident: tiled decode
    # calls the decoder dozens of times, and re-reading them from disk each time
    # dominates decode. Other tensors are read once so the checkpoint is not
    # duplicated while the state dict is assembled.
    reader_context = SafeReader(path, framework='pt', device='cpu')
    reader = reader_context.__enter__()
    try:
        quantized = {k[:-len('.comfy_quant')] for k in keys if k.endswith('.comfy_quant')}
        expected = set(model.state_dict())
        for name in sorted(quantized):
            if name + '.weight' not in expected:
                continue
            parent_name, _, child = name.rpartition('.')
            parent = model.get_submodule(parent_name) if parent_name else model
            original = getattr(parent, child)
            if not isinstance(original, torch.nn.Linear):
                raise ValueError('Unsupported quantized VAE module: ' + name)
            lazy = LazyLinear(original.in_features, original.out_features, original.bias is not None)
            # The meta placeholders are not parameters in the materialized VAE.
            lazy.register_parameter('weight', None)
            lazy.register_parameter('bias', None)
            lazy.has_bias = original.bias is not None
            lazy.reader, lazy.prefix = reader, name
            setattr(parent, child, lazy)
        expected = set(model.state_dict())
        state = {k: reader.get_tensor(k) for k in expected if k in keys}
        missing = expected - state.keys()
        if missing:
            raise ValueError(f'Missing VAE weights: {sorted(missing)[:5]}')
        model.load_state_dict(state, strict=True, assign=True)
        del state
        model._reader_context = reader_context
        if kind == 'video':
            _keep_quantized_weights_resident(model, reader, device)
    except Exception:
        reader_context.__exit__(None, None, None)
        raise
    if kind == 'video':
        model.pixel_mean = torch.tensor(IMAGENET_MEAN).view(1,3,1,1,1)
        model.pixel_std = torch.tensor(IMAGENET_STD).view(1,3,1,1,1)
        if hasattr(model, 'decoder'):
            rope = model.decoder.pos_embed
            rope.inv_freq = 1 / 100.0 ** torch.arange(0, 1, 2 * rope.n_dim / 48, dtype=torch.float32)
            for block in model.decoder.transformer_blocks:
                block.attn.qk_norm_scale = torch.ones(block.attn.dim_head)
    model = model.eval().to(device=device, dtype=dtype)
    return model, device, dtype


class VideoVAE:
    def __init__(self, path, device, dtype):
        self.path, self.device, self.dtype = path, torch.device(device or ('cuda' if torch.cuda.is_available() else 'cpu')), dtype
        self.model, self.component = None, None

    def _ensure(self, component):
        if self.component != component:
            self.model = None
            if self.device.type == 'cuda':
                torch.cuda.empty_cache()
            self.model, self.device, self.dtype = _load(self.path, 'video', self.device, self.dtype, component)
            self.component = component

    @torch.inference_mode()
    def encode(self, image):
        if image.ndim != 4 or image.shape[-1] != 3 or min(image.shape[1:3]) < 32 or image.shape[1] % 16 or image.shape[2] % 16:
            raise ValueError('image must be [B,H,W,3], with H and W at least 32 and multiples of 16')
        if not torch.isfinite(image).all() or image.min() < 0 or image.max() > 1:
            raise ValueError('image must contain finite pixels in [0,1]')
        self._ensure('encode')
        x = image.permute(0,3,1,2).unsqueeze(2).to(self.device, self.dtype).mul(2).sub(1)
        return self.model.encode(x).cpu()

    @torch.inference_mode()
    def decode(self, latent):
        if latent.ndim != 5 or latent.shape[0] != 1 or latent.shape[1] != 24 or min(latent.shape[2:]) < 1:
            raise ValueError('latent must be [1,24,T,H,W]')
        self._ensure('decode')
        result = self.model.decode(latent.to(self.device, self.dtype))
        # Temporal decode already returns a CPU tensor. Preserve a view here
        # instead of allocating another complete float32 video in BHWC order.
        return result[0].cpu().permute(1,2,3,0)


class AudioVAE:
    def __init__(self, model, device, dtype):
        self.model, self.device, self.dtype = model, device, dtype

    @torch.inference_mode()
    def encode(self, waveform):
        # waveform: [1,2,T] float32 at 32 kHz. One latent frame is 800 samples.
        # Chunked exactly like decode (chunk 256 latent frames = 204800 samples,
        # halo 128 latent frames = 102400 samples) and only each chunk center is
        # kept, so no artificial seam is introduced. A tail shorter than one
        # latent frame is zero-padded for the encoder and the surplus frames are
        # dropped before returning.
        if waveform.ndim != 3 or waveform.shape[0] != 1 or waveform.shape[1] != 2 or waveform.shape[-1] < 800:
            raise ValueError('waveform must be [1,2,T] with T >= 800 samples at 32000 Hz')
        length = waveform.shape[-1]
        frames = length // 800
        tail = length - frames * 800
        if tail:
            waveform = torch.nn.functional.pad(waveform, (0, 800 - tail))
        chunk, halo = 256, 128
        pieces = []
        for start in range(0, frames, chunk):
            end = min(start + chunk, frames)
            left, right = max(0, start - halo), min(frames, end + halo)
            channels = []
            for channel in range(2):
                wave = waveform[0:1, channel:channel + 1, left * 800:right * 800].to(self.device, self.dtype)
                z = self.model.encode(wave).float().cpu()
                # MiniMaxH3AudioVAE.encode takes [B,2,T] and returns [B,32,2,T]
                # (the stereo axis survives), so a single channel here is [B,32,1,T].
                if z.ndim != 4 or z.shape[1] != 32 or z.shape[2] != 1:
                    raise ValueError('audio encoder must return [B,32,1,T], got %s' % (tuple(z.shape),))
                channels.append(z[..., (start-left):(end-left)])
            pieces.append(torch.cat(channels, dim=-2))
        latent = torch.cat(pieces, dim=-1)
        if latent.shape != (1, 32, 2, frames):
            raise ValueError('encoder returned %s, expected %s' % (tuple(latent.shape), (1, 32, 2, frames)))
        return latent

    @torch.inference_mode()
    def decode(self, latent):
        if latent.ndim != 4 or latent.shape[1:3] != (32,2) or latent.shape[-1] < 1:
            raise ValueError('latent must be [B,32,2,T]')
        # Decode independent stereo channels with overlapping context. The halo
        # exceeds the decoder's finite convolutional receptive field; retaining
        # only each center avoids introducing artificial chunk boundaries.
        length = latent.shape[-1]
        pieces = []
        chunk, halo = 256, 128
        for start in range(0, length, chunk):
            end = min(start + chunk, length)
            left, right = max(0, start - halo), min(length, end + halo)
            channels = []
            for channel in range(2):
                z = latent[:, :, channel:channel + 1, left:right].to(self.device, self.dtype)
                wave = self.model.decode(z).float().cpu()
                channels.append(wave[..., (start-left)*800:(end-left)*800])
            pieces.append(torch.cat(channels, dim=1))
        return torch.cat(pieces, dim=-1), self.model.sample_rate


def _keep_quantized_weights_resident(model, reader, device):
    prefixes = []
    for module in model.modules():
        if isinstance(module, LazyLinear) and module.reader is reader:
            prefixes.append(module.prefix)
    if not prefixes:
        return
    resident = ResidentReader(reader, device)
    resident.preload(prefixes)
    for module in model.modules():
        if isinstance(module, LazyLinear) and module.prefix in prefixes:
            module.reader = resident
    model._resident_reader = resident


def load_video_vae(path, device=None, dtype=None):
    return VideoVAE(path, device, dtype)


def load_audio_vae(path, device=None, dtype=None):
    return AudioVAE(*_load(path, 'audio', device, dtype))
