# SPDX-License-Identifier: GPL-3.0-or-later
# Adapted from ComfyUI's qwen35.py, qwen3vl.py, and qwen_vl.py.
# See the accompanying LICENSE-ComfyUI.
"""Offline Qwen3-VL image encoder with bounded per-layer weight reads."""
import math
import torch
import torch.nn.functional as F
from .quantization import linear


def _preprocess(image, device, dtype):
    image = torch.as_tensor(image)
    if image.ndim == 4 and image.shape[0] == 1:
        image = image[0]
    if image.ndim != 3 or image.shape[-1] != 3 or min(image.shape[:2]) < 1:
        raise ValueError('image must be [H,W,3] or [1,H,W,3]')
    if not image.is_floating_point() or not torch.isfinite(image).all() or image.min() < 0 or image.max() > 1:
        raise ValueError('image must contain finite floating point pixels in [0,1]')
    height, width = image.shape[:2]
    factor, minimum, maximum = 32, 3136, 12845056
    h, w = round(height/factor)*factor, round(width/factor)*factor
    if h*w > maximum:
        beta = math.sqrt(height*width/maximum)
        h, w = max(factor, math.floor(height/beta/factor)*factor), max(factor, math.floor(width/beta/factor)*factor)
    elif h*w < minimum:
        beta = math.sqrt(minimum/(height*width))
        h, w = math.ceil(height*beta/factor)*factor, math.ceil(width*beta/factor)*factor
    # Resize in float32 like the source, then cast to the vision computation dtype.
    x = image.to(device=device,dtype=torch.float32).permute(2,0,1).unsqueeze(0)
    x = F.interpolate(x,size=(h,w),mode='bilinear',align_corners=False).squeeze(0).mul(2).sub(1)
    gh, gw = h//16, w//16
    x = x.unsqueeze(0).repeat(2,1,1,1)
    x = x.reshape(1,2,3,gh//2,2,16,gw//2,2,16).permute(0,3,6,4,7,2,1,5,8)
    return x.reshape(gh*gw,3*2*16*16).to(dtype), torch.tensor([[1,gh,gw]],dtype=torch.long)


def _t(reader, key, device, dtype):
    return reader.get_tensor(key).to(device=device,dtype=dtype)


def _norm(reader, prefix, x):
    return F.layer_norm(x,(x.shape[-1],),_t(reader,prefix+'.weight',x.device,x.dtype),_t(reader,prefix+'.bias',x.device,x.dtype),1e-6)


def _linear(reader,prefix,x):
    bias = _t(reader,prefix+'.bias',x.device,x.dtype)
    if prefix+'.comfy_quant' in reader.keys():
        return linear(reader,prefix,x,bias=bias,chunk_rows=512)
    weights = reader.get_slice(prefix+'.weight')
    rows = weights.get_shape()[0]
    return torch.cat([F.linear(x,weights[start:min(start+512,rows),:].to(device=x.device,dtype=x.dtype),
                               bias[start:min(start+512,rows)])
                      for start in range(0,rows,512)],dim=-1)



def _positions(reader, gh, gw, device, dtype):
    table = _t(reader,'visual.pos_embed.weight',device,dtype)
    hs, ws = torch.linspace(0,47,gh,device=device), torch.linspace(0,47,gw,device=device)
    h0,w0 = hs.long(),ws.long(); h1,w1=(h0+1).clamp(max=47),(w0+1).clamp(max=47)
    dh,dw = (hs-h0)[:,None],(ws-w0)[None,:]
    weights = [((1-dh)*(1-dw)).to(dtype), ((1-dh)*dw).to(dtype),
               (dh*(1-dw)).to(dtype), (dh*dw).to(dtype)]
    pos = (table[h0[:,None]*48+w0[None,:]]*weights[0][...,None]
           + table[h0[:,None]*48+w1[None,:]]*weights[1][...,None]
           + table[h1[:,None]*48+w0[None,:]]*weights[2][...,None]
           + table[h1[:,None]*48+w1[None,:]]*weights[3][...,None])
    pos=pos.to(dtype).reshape(gh//2,2,gw//2,2,-1).permute(0,2,1,3,4).reshape(gh*gw,-1)
    row = torch.arange(gh,device=device)[:,None].expand(gh,gw)
    col = torch.arange(gw,device=device)[None,:].expand(gh,gw)
    def reorder(a):return a.reshape(gh//2,2,gw//2,2).permute(0,2,1,3).reshape(-1)
    coords=torch.stack((reorder(row),reorder(col)),dim=-1)
    inverse=1/(10000.0**(torch.arange(0,36,2,device=device,dtype=torch.float32)/36))
    angles=(coords[...,None]*inverse).flatten(1)
    return pos, angles


def _merge(reader,prefix,x,deep=False):
    if deep:
        x=_norm(reader,prefix+'.norm',x.reshape(-1,4608))
    else:
        x=_norm(reader,prefix+'.norm',x).reshape(-1,4608)
    return _linear(reader,prefix+'.linear_fc2',F.gelu(_linear(reader,prefix+'.linear_fc1',x)))



def _block(reader, layer, x, cos, sin):
    p=f'visual.blocks.{layer}'
    v=_norm(reader,p+'.norm1',x)
    q,k,v=_linear(reader,p+'.attn.qkv',v).reshape(-1,3,16,72).unbind(1)
    def rope(t):
        a,b=t.float().chunk(2,dim=-1)
        return torch.cat((a*cos-b*sin,b*cos+a*sin),dim=-1).to(t.dtype)
    q,k=rope(q),rope(k)
    attn=F.scaled_dot_product_attention(q.transpose(0,1).unsqueeze(0),k.transpose(0,1).unsqueeze(0),v.transpose(0,1).unsqueeze(0))
    x=x+_linear(reader,p+'.attn.proj',attn.squeeze(0).transpose(0,1).reshape(-1,1152))
    v=_norm(reader,p+'.norm2',x)
    return x+_linear(reader,p+'.mlp.linear_fc2',F.gelu(_linear(reader,p+'.mlp.linear_fc1',v),approximate='tanh'))

def _validate(reader):
    expected={'visual.patch_embed.proj.weight':[1152,3,2,16,16], 'visual.patch_embed.proj.bias':[1152], 'visual.pos_embed.weight':[2304,1152]}
    for i in range(27):
        p=f'visual.blocks.{i}.'
        expected.update({p+'attn.qkv.weight':[3456,1152],p+'attn.qkv.bias':[3456],p+'attn.proj.weight':[1152,1152],p+'attn.proj.bias':[1152],p+'mlp.linear_fc1.weight':[4304,1152],p+'mlp.linear_fc1.bias':[4304],p+'mlp.linear_fc2.weight':[1152,4304],p+'mlp.linear_fc2.bias':[1152]})
        for n in ('norm1','norm2'):
            expected[p+n+'.weight']=[1152];expected[p+n+'.bias']=[1152]
    for p in ['visual.merger']+[f'visual.deepstack_merger_list.{i}' for i in range(3)]:
        n=1152 if p=='visual.merger' else 4608
        expected.update({p+'.norm.weight':[n],p+'.norm.bias':[n],p+'.linear_fc1.weight':[4608,4608],p+'.linear_fc1.bias':[4608],p+'.linear_fc2.weight':[5120,4608],p+'.linear_fc2.bias':[5120]})
    keys=set(reader.keys())
    for key,shape in expected.items():
        if key not in keys or reader.get_slice(key).get_shape()!=shape:
            raise ValueError(f'Missing or incompatible vision weight: {key}')


@torch.inference_mode()
def encode_images(reader, images, device, dtype):
    """Return [(merged [N,5120], three deepstack [N,5120], grid [[1,h,w]])]."""
    _validate(reader)
    results=[]
    for image in images:
        patches, grid = _preprocess(image,device,dtype)
        gh,gw=grid[0,1:].tolist()
        w=_t(reader,'visual.patch_embed.proj.weight',device,dtype).reshape(1152,-1)
        x=F.linear(patches,w,_t(reader,'visual.patch_embed.proj.bias',device,dtype))
        del w,patches
        pos,angles=_positions(reader,gh,gw,device,dtype); x=x+pos
        cos,sin=angles.cos()[:,None,:],angles.sin()[:,None,:]
        deep=[]
        for layer in range(27):
            x = _block(reader, layer, x, cos, sin)
            if layer in (8,16,24):
                deep.append(_merge(reader,f'visual.deepstack_merger_list.{(8,16,24).index(layer)}',x,True))
        results.append((_merge(reader,'visual.merger',x),deep,grid))
    return results
