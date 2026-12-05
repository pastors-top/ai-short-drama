# SPDX-License-Identifier: Apache-2.0
# ConvRot and NVFP4 layouts follow Comfy Kitchen (Copyright 2025 Comfy Org,
# Apache-2.0); independently implemented in PyTorch without a runtime dependency.
"""Bounded-memory safetensors quantized linear operations for native H3."""
import json
import math
import torch
import torch.nn.functional as F


def quant_config(reader, prefix):
    key = prefix + '.comfy_quant'
    if key not in reader.keys():
        return {'format': 'plain'}
    return json.loads(bytes(reader.get_tensor(key).tolist()).decode('utf-8'))


def _hadamard(size, device, dtype):
    if size < 4 or size & (size-1) or (size.bit_length()-1) % 2:
        raise ValueError('ConvRot group size must be a power of four')
    h = torch.tensor([[1,1,1,-1],[1,1,-1,1],[1,-1,1,1],[-1,1,1,1]], device=device, dtype=dtype)
    base = h
    while h.shape[0] < size:
        h = torch.kron(h, base)
    return h / math.sqrt(size)


def rotate(x, group_size=256):
    if x.shape[-1] % group_size:
        raise ValueError('ConvRot group does not divide feature width')
    return (x.reshape(-1, group_size) @ _hadamard(group_size,x.device,x.dtype)).reshape(x.shape)


def _unblock(scales, rows, cols):
    nr, nc = (rows+127)//128, (cols+3)//4
    v = scales.reshape(-1,32,16).reshape(-1,32,4,4).transpose(1,2)
    v = v.reshape(nr,nc,4,32,4).reshape(nr,nc,128,4).permute(0,2,1,3)
    return v.reshape(nr*128,nc*4)[:rows,:cols]


def _decode_fp4(packed, scales, global_scale, dtype):
    lut = torch.tensor([0,.5,1,1.5,2,3,4,6,-0.,-.5,-1,-1.5,-2,-3,-4,-6],device=packed.device,dtype=dtype)
    indices = torch.stack((packed >> 4, packed & 15),dim=-1).reshape(packed.shape[0],-1).long()
    values = lut[indices].reshape(packed.shape[0],-1,16)
    total_scale = scales.to(dtype) * global_scale.to(dtype)
    return (values * total_scale.unsqueeze(-1)).reshape(packed.shape[0],-1)


def linear(reader, prefix, x, bias=None, *, chunk_rows=2048):
    """Calculate x @ W.T using only row chunks; reader is an open safe_open handle.

    Bias, if needed, is passed explicitly. Applies AWQ pre_quant_scale and
    ConvRot before multiplication. No quantized or expanded weight cache is kept.
    """
    if chunk_rows <= 0:
        raise ValueError('chunk_rows must be positive')
    key=prefix+'.weight'; keys=reader.keys(); cfg=quant_config(reader,prefix)
    fmt=cfg.get('format','plain'); weight=reader.get_slice(key); shape=weight.get_shape()
    if len(shape)!=2: raise ValueError(f'{key} is not a linear weight')
    device=x.device; dtype=x.dtype
    pre=prefix+'.pre_quant_scale'
    if pre in keys: x=x*reader.get_tensor(pre).to(device=device,dtype=dtype)
    params=cfg.get('params',{}) or {}; convrot=cfg.get('convrot',params.get('convrot',False))
    if convrot: x=rotate(x,int(cfg.get('convrot_groupsize',params.get('convrot_groupsize',256))))
    if fmt=='nvfp4':
        if shape[1]*2 != x.shape[-1]: raise ValueError('NVFP4 dimensions do not match')
        scales=reader.get_tensor(prefix+'.weight_scale')
        scales=_unblock(scales,shape[0],shape[1]*2//16)
        scale2=reader.get_tensor(prefix+'.weight_scale_2').to(device=device,dtype=dtype)
    elif fmt=='int8_tensorwise':
        if shape[1] != x.shape[-1]: raise ValueError('INT8 dimensions do not match')
        scales=reader.get_tensor(prefix+'.weight_scale')
    elif fmt!='plain': raise ValueError(f'Unsupported quantization format {fmt!r} for {prefix}')
    outputs=[]
    for start in range(0,shape[0],chunk_rows):
        end=min(start+chunk_rows,shape[0])
        profile = device.type == 'cuda' and hasattr(reader, 'profile_events') and len(reader.profile_events) < 32
        if profile:
            marks = [torch.cuda.Event(enable_timing=True) for _ in range(4)]
            marks[0].record()
        w=weight[start:end,:].to(device=device)
        if profile: marks[1].record()
        if fmt=='nvfp4': w=_decode_fp4(w,scales[start:end].to(device),scale2,dtype)
        elif fmt=='int8_tensorwise':
            sc=scales if scales.numel()==1 else scales[start:end]
            w=w.to(dtype)*sc.to(device=device,dtype=dtype)
        else: w=w.to(dtype)
        if profile: marks[2].record()
        outputs.append(F.linear(x,w,None))
        if profile:
            marks[3].record()
            reader.profile_events.append(marks)
    result=torch.cat(outputs,dim=-1)
    return result if bias is None else result+bias.to(device=device,dtype=dtype)


def dequantize_weight(reader,prefix,*,device='cpu',dtype=torch.float32,chunk_rows=512):
    """Materialize a single weight in the original basis; use only if it fits."""
    shape=reader.get_slice(prefix+'.weight').get_shape(); cfg=quant_config(reader,prefix)
    cols=shape[1]*2 if cfg.get('format')=='nvfp4' else shape[1]
    # Applying a linear operator to an identity avoids separate code paths,
    # but the identity itself is quadratic, so explicitly limit this utility.
    if cols>4096: raise ValueError('Weight too wide for materializing utility; use linear()')
    eye=torch.eye(cols,device=device,dtype=dtype)
    return linear(reader,prefix,eye,chunk_rows=chunk_rows).T
