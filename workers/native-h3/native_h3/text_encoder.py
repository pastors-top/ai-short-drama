# SPDX-License-Identifier: GPL-3.0-or-later
# H3 conditioning architecture and token conventions cross-checked against
# ComfyUI MiniMax/Qwen3VL implementations (GPL-3.0-or-later, Comfy Org).
"""Offline H3 Qwen3-VL-32B text conditioning, streaming quantized weights.

Text and image conditioning use the local vision tower, multi-axis rotary positions, and DeepStack.
"""
from pathlib import Path
import torch
import torch.nn.functional as F
from .reader import SafeReader
from transformers import Qwen2Tokenizer
from .quantization import linear

PAD=151643
EXTRA=['<d>','</d>','<|cutoff|>','<|lyrics_start|>','<|lyrics_end|>','<|caption_start|>','<|caption_end|>']


def _rms(x, weight):
    return (x.float() * torch.rsqrt(x.float().square().mean(-1,keepdim=True)+1e-6)).to(x.dtype)*weight


def _rope(x, positions=None):
    n=x.shape[-2]; half=x.shape[-1]//2
    inverse=1.0/(5_000_000.0**(torch.arange(0,half,device=x.device,dtype=torch.float32)/half))
    if positions is None:
        angles=torch.arange(n,device=x.device,dtype=torch.float32)[:,None]*inverse[None,:]
    else:
        freqs=positions.to(device=x.device,dtype=torch.float32)[:,:,None]*inverse[None,None,:]
        angles=freqs[0].clone()
        angles[:,1:60:3]=freqs[1,:,1:60:3]
        angles[:,2:60:3]=freqs[2,:,2:60:3]
    cos=angles.cos().to(x.dtype)[None,None,:,:];sin=angles.sin().to(x.dtype)[None,None,:,:]
    a,b=x[...,:half],x[...,half:]
    return torch.cat((a*cos-b*sin,b*cos+a*sin),dim=-1)


def _prepare_image(image, max_edge=384):
    """Convert PIL RGB or floating HWC tensor to bounded HWC float [0,1]."""
    if not torch.is_tensor(image):
        import numpy as np
        from PIL import Image
        if not isinstance(image,Image.Image):raise TypeError('Image must be PIL or an HWC tensor')
        image=torch.from_numpy(np.array(image.convert('RGB'),copy=True)).float().div_(255)
    if image.ndim==4 and image.shape[0]==1:image=image[0]
    if image.ndim!=3 or image.shape[2]!=3 or not image.is_floating_point():
        raise ValueError('Image must be floating point HWC RGB in [0,1]')
    if image.shape[0]<1 or image.shape[1]<1 or not torch.isfinite(image).all() or image.min()<0 or image.max()>1:
        raise ValueError('Image pixels must be finite and in [0,1]')
    h,w=image.shape[:2];factor=1. if max_edge is None else min(1.,max_edge/max(h,w))
    if factor<1:
        image=F.interpolate(image.permute(2,0,1)[None].float(),size=(max(1,round(h*factor)),max(1,round(w*factor))),mode='bilinear',align_corners=False)[0].permute(1,2,0)
    return image


def _vision_positions(length,vision,device):
    positions=torch.zeros((3,length),device=device,dtype=torch.long)
    offset=0
    for i,(start,merged,deepstack,grid) in enumerate(vision):
        if hasattr(grid,'tolist'):grid=grid.tolist()
        if len(grid)==1 and isinstance(grid[0],(list,tuple)):grid=grid[0]
        _,h,w=map(int,grid);end=start+len(merged)
        if h%2 or w%2 or len(merged)!=(h//2)*(w//2):raise ValueError('Vision grid does not match merged tokens')
        if i==0:positions[:,:start]=torch.arange(start,device=device)
        next_pos=max(1,h,w)//2+start+offset
        positions[:,end:]=torch.arange(next_pos,next_pos+length-end,device=device)
        positions[0,start:end]=start+offset
        positions[1,start:end]=torch.arange(h//2,device=device).repeat_interleave(w//2)+start+offset
        positions[2,start:end]=torch.arange(w//2,device=device).repeat(h//2)+start+offset
        offset+=max(1,h,w)//2-len(merged)
    return positions


class MiniMaxH3TextEncoder:
    def __init__(self,path,device='cpu',*,dtype=None,tokenizer_path=None,chunk_rows=512,max_tokens=512):
        self.path=Path(path)
        if not self.path.is_file(): raise FileNotFoundError(self.path)
        self.device=torch.device(device)
        self.dtype=dtype or (torch.bfloat16 if self.device.type=='cuda' else torch.float32)
        self.chunk_rows=chunk_rows
        self.max_tokens=max_tokens
        tokenizer_dir=Path(tokenizer_path) if tokenizer_path else Path(__file__).parent/'qwen25_tokenizer'
        self.tokenizer=Qwen2Tokenizer.from_pretrained(str(tokenizer_dir),local_files_only=True)
        self.tokenizer.add_special_tokens({'additional_special_tokens':EXTRA})
        if [self.tokenizer.convert_tokens_to_ids(t) for t in EXTRA] != list(range(151669,151676)):
            raise ValueError('Tokenizer special token IDs do not match MiniMax H3')
        with SafeReader(str(self.path)) as f:
            f.slurp()
            keys=set(f.keys())
            required={'model.embed_tokens.weight','model.embed_tokens.weight_scale','model.layers.49.self_attn.q_proj.weight','model.layers.49.mlp.down_proj.weight'}
            if not required <= keys: raise ValueError('Not the truncated MiniMax H3 Qwen3-VL-32B checkpoint')
            if f.get_slice('model.embed_tokens.weight').get_shape()!=[151936,5120]:raise ValueError('Unexpected embedding shape')

    def token_ids(self,prompt):
        if not isinstance(prompt,str):raise TypeError('prompt must be a string')
        ids=self.tokenizer.encode(prompt,add_special_tokens=False) or [PAD]
        if len(ids)>self.max_tokens: raise ValueError(f'Prompt exceeds {self.max_tokens} tokens')
        return ids

    def _tensor(self,reader,key):
        return reader.get_tensor(key).to(device=self.device,dtype=self.dtype)

    def _embedding(self,reader,ids):
        table=reader.get_slice('model.embed_tokens.weight')
        scales=reader.get_tensor('model.embed_tokens.weight_scale')
        # Read only requested embedding rows rather than a 0.8 GB full table.
        rows=[table[i:i+1,:].to(device=self.device,dtype=self.dtype)*(scales if scales.ndim == 0 else scales[i:i+1]).to(device=self.device,dtype=self.dtype) for i in ids]
        return torch.cat(rows,dim=0).unsqueeze(0)

    @torch.inference_mode()
    def _encode_ids(self,ids,*,stop_after=50,vision=None):
        if not 1<=stop_after<=50:raise ValueError('stop_after must be 1..50')
        with SafeReader(str(self.path)) as f:
            f.slurp()
            x=self._embedding(f,ids)
            positions=None
            if vision:
                positions=_vision_positions(len(ids),vision,self.device)
                for start,merged,deepstack,grid in vision:
                    x[0,start:start+len(merged)]=merged.to(device=self.device,dtype=self.dtype)
            for layer in range(stop_after):
                base=f'model.layers.{layer}';attn=base+'.self_attn';mlp=base+'.mlp'
                norm=_rms(x,self._tensor(f,base+'.input_layernorm.weight'))
                project=lambda name,value:linear(f,name,value,chunk_rows=self.chunk_rows)
                n=x.shape[1]
                q=project(attn+'.q_proj',norm).reshape(1,n,64,128).transpose(1,2)
                k=project(attn+'.k_proj',norm).reshape(1,n,8,128).transpose(1,2)
                v=project(attn+'.v_proj',norm).reshape(1,n,8,128).transpose(1,2)
                q=_rope(_rms(q,self._tensor(f,attn+'.q_norm.weight')),positions)
                k=_rope(_rms(k,self._tensor(f,attn+'.k_norm.weight')),positions)
                result=F.scaled_dot_product_attention(q,k,v,is_causal=True,enable_gqa=True)
                result=result.transpose(1,2).reshape(1,n,8192)
                x=x+project(attn+'.o_proj',result)
                norm=_rms(x,self._tensor(f,base+'.post_attention_layernorm.weight'))
                x=x+project(mlp+'.down_proj',F.silu(project(mlp+'.gate_proj',norm))*project(mlp+'.up_proj',norm))
                if vision and layer<3:
                    for start,merged,deepstack,grid in vision:
                        x[0,start:start+len(merged)]+=deepstack[layer].to(device=self.device,dtype=self.dtype)
            return x

    def encode(self,prompt,images=None,*,image_max_edge=384):
        images=[] if images is None else list(images)
        if not images:
            ids=self.token_ids(prompt);context=self._encode_ids(ids)
            mask=torch.ones((1,len(ids)),dtype=torch.long,device=context.device)
            tags=torch.ones((len(ids),),dtype=torch.long,device=context.device)
            return context,mask,tags
        if not isinstance(prompt,str):raise TypeError('prompt must be a string')
        from .vision_encoder import encode_images
        with SafeReader(str(self.path)) as f:
            f.slurp()
            visual=encode_images(f,[_prepare_image(image,max_edge=image_max_edge) for image in images],self.device,self.dtype)
        ids=[];vision=[];zero_tags=[]
        for i,(merged,deepstack,grid) in enumerate(visual):
            ids.extend(self.tokenizer.encode(f'<Picture {i+1}>: ',add_special_tokens=False))
            start_tag=len(ids);ids.append(151652);start=len(ids)
            if len(deepstack)!=3 or merged.ndim!=2 or merged.shape[1]!=5120 or any(v.shape!=merged.shape for v in deepstack):
                raise ValueError('Vision encoder returned incompatible token shapes')
            ids.extend([PAD]*merged.shape[0]);ids.append(151653)
            vision.append((start,merged,deepstack,grid));zero_tags.append((start_tag,len(ids)))
        ids.extend(self.tokenizer.encode(prompt,add_special_tokens=False))
        if len(ids)>self.max_tokens: raise ValueError(f'Prompt and image tokens exceed {self.max_tokens} tokens')
        context=self._encode_ids(ids,vision=vision)
        mask=torch.ones((1,len(ids)),dtype=torch.long,device=context.device)
        tags=torch.ones((len(ids),),dtype=torch.long,device=context.device)
        for start,end in zero_tags:tags[start:end]=0
        return context,mask,tags



def load_text_encoder(path,device='cpu',**kwargs):
    return MiniMaxH3TextEncoder(path,device,**kwargs)



