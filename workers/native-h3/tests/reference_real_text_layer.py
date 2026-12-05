"""Real-weight one-layer cross-check against Transformers and independently decoded FP4.
Run only in an exclusive model slot; this reads a complete decoder layer twice.
"""
import argparse,torch
import torch.nn as nn
import torch.nn.functional as F
from transformers import Qwen3VLTextConfig
from transformers.models.qwen3_vl.modeling_qwen3_vl import Qwen3VLTextDecoderLayer,Qwen3VLTextRotaryEmbedding
from native_h3.reader import SafeReader
from native_h3.text_encoder import load_text_encoder

class IndependentLinear(nn.Module):
    def __init__(self,reader,prefix,device):
        super().__init__();self.reader=reader;self.prefix=prefix;self.device=device
    def forward(self,x):
        r=self.reader;p=self.prefix;weight=r.get_slice(p+'.weight');rows,packed_cols=weight.get_shape();cols=packed_cols*2;blocks=cols//16
        if p+'.pre_quant_scale' in r.keys():x=x*r.get_tensor(p+'.pre_quant_scale').to(device=x.device,dtype=x.dtype)
        scale=r.get_tensor(p+'.weight_scale').float().flatten();global_scale=r.get_tensor(p+'.weight_scale_2').to(device=x.device,dtype=x.dtype)
        lut=torch.tensor([0.,.5,1.,1.5,2.,3.,4.,6.,-0.,-.5,-1.,-1.5,-2.,-3.,-4.,-6.],device=x.device,dtype=x.dtype)
        result=[]; cb=torch.arange(blocks)
        for start in range(0,rows,512):
            end=min(start+512,rows); rr=torch.arange(start,end)[:,None]
            # Independent cublas scale tile index: 128x4 tile, then r%32/r//32.
            offset=(((rr//128)*((blocks+3)//4)+cb[None,:]//4)*512+(rr%32)*16+(rr%128//32)*4+cb[None,:]%4).long()
            bs=scale[offset].to(device=x.device,dtype=x.dtype)
            packed=weight[start:end,:].to(device=x.device);ix=torch.empty((end-start,cols),device=x.device,dtype=torch.long)
            ix[:,0::2]=(packed>>4).long();ix[:,1::2]=(packed&15).long()
            decoded=(lut[ix].reshape(end-start,blocks,16)*(bs*global_scale).unsqueeze(-1)).reshape(end-start,cols)
            result.append(F.linear(x,decoded))
        return torch.cat(result,dim=-1)

p=argparse.ArgumentParser();p.add_argument('checkpoint');p.add_argument('--device',default='cuda');a=p.parse_args();device=torch.device(a.device)
enc=load_text_encoder(a.checkpoint,device);ids=enc.token_ids('A rainy night.')
config=Qwen3VLTextConfig(hidden_size=5120,intermediate_size=25600,num_attention_heads=64,num_key_value_heads=8,head_dim=128,num_hidden_layers=1,rope_parameters={'rope_type':'default','rope_theta':5000000.,'mrope_section':[24,20,20]})
config._attn_implementation='eager'
with torch.device('meta'):layer=Qwen3VLTextDecoderLayer(config,0)
with SafeReader(a.checkpoint) as reader,torch.inference_mode():
    base='model.layers.0';attn=base+'.self_attn';mlp=base+'.mlp'
    for name in ('q_proj','k_proj','v_proj','o_proj'):setattr(layer.self_attn,name,IndependentLinear(reader,attn+'.'+name,device))
    for name in ('gate_proj','up_proj','down_proj'):setattr(layer.mlp,name,IndependentLinear(reader,mlp+'.'+name,device))
    for mod,key in ((layer.input_layernorm,base+'.input_layernorm.weight'),(layer.post_attention_layernorm,base+'.post_attention_layernorm.weight'),(layer.self_attn.q_norm,attn+'.q_norm.weight'),(layer.self_attn.k_norm,attn+'.k_norm.weight')):mod.weight=nn.Parameter(reader.get_tensor(key).to(device=device,dtype=enc.dtype),requires_grad=False)
    x=enc._embedding(reader,ids);n=len(ids);position=torch.arange(n,device=device)[None,None,:]
    rope=Qwen3VLTextRotaryEmbedding(config).to(device);mask=torch.full((n,n),torch.finfo(x.dtype).min/4,device=device,dtype=x.dtype).triu(1)[None,None,:,:]
    expected=layer(x,position_embeddings=rope(x,position),attention_mask=mask)
    actual=enc._encode_ids(ids,stop_after=1)
    diff=(actual.float()-expected.float()).abs();print({'shape':list(actual.shape),'max_abs_diff':diff.max().item(),'mean_abs_diff':diff.mean().item(),'ref_absmax':expected.abs().max().item(),'actual_absmax':actual.abs().max().item()},flush=True)
    torch.testing.assert_close(actual.float(),expected.float(),rtol=.035,atol=.25)

