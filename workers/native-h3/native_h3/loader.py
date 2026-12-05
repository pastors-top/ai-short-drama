"""Read-only, per-layer H3 DiT loader; no complete state dict is materialized."""
import json
import re
import sys
import torch
import torch.nn as nn
import torch.nn.functional as F
from .reader import SafeReader
from .model import MiniMaxH3Model


class LazyLinear(nn.Module):
    def __init__(self, in_features, out_features, bias=True, dtype=None, device=None):
        super().__init__()
        self.weight = nn.Parameter(torch.empty(out_features, in_features, device='meta', dtype=dtype or torch.float32), requires_grad=False)
        self.bias = nn.Parameter(torch.empty(out_features, device='meta', dtype=dtype or torch.float32), requires_grad=False) if bias else None
        self.reader = self.prefix = None

    def forward(self, x):
        name = self.prefix
        bias = self.reader.get_tensor(name + '.bias').to(device=x.device, dtype=x.dtype) if self.bias is not None or getattr(self, 'has_bias', False) else None
        if name + '.comfy_quant' in self.reader.keys():
            from .quantization import linear
            return linear(self.reader, name, x, bias=bias)
        weight = self.reader.get_tensor(name + '.weight').to(device=x.device, dtype=x.dtype)
        return F.linear(x, weight, bias)


class LazyRMSNorm(nn.Module):
    def __init__(self, normalized_shape, eps=None, dtype=None, device=None):
        super().__init__()
        self.normalized_shape = (normalized_shape,) if isinstance(normalized_shape, int) else tuple(normalized_shape)
        self.eps = eps
        self.weight = nn.Parameter(torch.empty(self.normalized_shape, device='meta', dtype=dtype or torch.float32), requires_grad=False)
        self.reader = self.prefix = None

    def forward(self, x):
        weight = self.reader.get_tensor(self.prefix + '.weight').to(device=x.device, dtype=x.dtype)
        return F.rms_norm(x, self.normalized_shape, weight, self.eps)


class LazyOperations:
    Linear = LazyLinear
    RMSNorm = LazyRMSNorm


def _shape(reader, name):
    return reader.get_slice(name).get_shape()


def _count(keys, prefix):
    return len({int(m.group(1)) for k in keys if (m := re.match(re.escape(prefix) + r'(\d+)\.', k))})


class DiTLoader:
    """Lifetime holds a seek/read safetensors reader; forward reads one layer at a time."""
    def __init__(self, path, device='cuda', dtype=torch.bfloat16):
        self.path, self.device, self.dtype = str(path), torch.device(device), dtype
        self._ctx = SafeReader(self.path, framework='pt', device='cpu')
        self.reader = self._ctx.__enter__()
        try:
            self.reader.slurp()
            print('H3 DiT weights resident bytes=%d seconds=%.3f reused=%s' % (
                self.reader.resident_bytes, self.reader.resident_seconds, self.reader.resident_reused), file=sys.stderr, flush=True)
            r = self.reader; keys = set(r.keys()); metadata = r.metadata() or {}
            config = json.loads(metadata.get('config', '{}')).get('transformer', {})
            def shape(k): return _shape(r, k)
            pdd = config.get('pdd_steps', 1)
            kwargs = dict(hidden_size=shape('video_patch_proj.weight')[0],
                num_layers=_count(keys, 'blocks.'), token_refiner_num_layers=_count(keys, 'token_refiner.blocks.'),
                latents_dim=shape('final_layer.video_out.weight')[0] // (4*pdd),
                audio_latents_dim=shape('final_layer.audio_out.weight')[0] // pdd,
                attention_head_dim=shape('blocks.0.attn.q_norm.weight')[0],
                ffn_hidden_size=shape('blocks.0.mlp.fc1.weight')[0] // 2,
                text_dim=shape('condition_proj.weight')[1], rope_inv_freq_len=shape('rope.inv_freq')[0],
                gate_compress='blocks.0.attn.to_gate_compress.weight' in keys, pdd_steps=pdd)
            kwargs['num_attention_heads'] = shape('blocks.0.attn.qkv_proj.weight')[0] // (3*kwargs['attention_head_dim'])
            if 'adaln_t_table' in keys:
                kwargs['adaln_curve_grid'], kwargs['time_embed_dim'] = shape('adaln_t_table')
            else:
                kwargs['time_embed_hidden_size'], kwargs['timestep_input_dim'] = shape('time_embedder.proj_in.weight')
                kwargs['time_embed_dim'] = shape('time_embedder.proj_out.weight')[0]
            kwargs.update(config)
            self.model = MiniMaxH3Model(**kwargs, dtype=dtype, device='meta', operations=LazyOperations).eval()
            for name, module in self.model.named_modules():
                if isinstance(module, (LazyLinear, LazyRMSNorm)):
                    for suffix in ('weight', 'bias'):
                        param = getattr(module, suffix, None)
                        if param is not None:
                            k = name + '.' + suffix
                            if k not in keys or tuple(shape(k)) != tuple(param.shape):
                                raise ValueError('missing or incompatible DiT tensor: ' + k)
                    module.reader, module.prefix = r, name
            self.model.rope.inv_freq = r.get_tensor('rope.inv_freq').to(self.device)
            if 'adaln_t_table' in keys:
                self.model.adaln_t_table = r.get_tensor('adaln_t_table').to(device=self.device, dtype=torch.float32)
        except Exception:
            self.close()
            raise

    def close(self):
        if self._ctx is not None:
            self._ctx.__exit__(None, None, None)
            self._ctx = None

    def __enter__(self): return self.model
    def __exit__(self, *exc): self.close()
