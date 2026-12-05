"""Small synthetic Qwen3VL layer compared with Hugging Face Transformers."""
import torch
import torch.nn.functional as F
from transformers import Qwen3VLTextConfig
from transformers.models.qwen3_vl.modeling_qwen3_vl import Qwen3VLTextDecoderLayer,Qwen3VLTextRotaryEmbedding
from native_h3.text_encoder import _rms,_rope

def test_against_transformers():
    torch.manual_seed(10)
    cfg=Qwen3VLTextConfig(hidden_size=16,intermediate_size=32,num_attention_heads=4,num_key_value_heads=2,head_dim=4,num_hidden_layers=1,rope_parameters={'rope_type':'default','rope_theta':5000000.,'mrope_section':[1,1,0]})
    cfg._attn_implementation='eager'; layer=Qwen3VLTextDecoderLayer(cfg,0).eval();rope=Qwen3VLTextRotaryEmbedding(cfg)
    x=torch.randn(1,5,16);n=x.shape[1];positions=torch.arange(n)[None,None,:]
    causal=torch.full((n,n),float('-inf')).triu(1)[None,None,:,:]
    with torch.inference_mode():
        expected=layer(x,position_embeddings=rope(x,positions),attention_mask=causal)
        a=layer.self_attn;z=_rms(x,layer.input_layernorm.weight)
        q=_rope(_rms(a.q_proj(z).reshape(1,n,4,4).transpose(1,2),a.q_norm.weight))
        k=_rope(_rms(a.k_proj(z).reshape(1,n,2,4).transpose(1,2),a.k_norm.weight))
        v=a.v_proj(z).reshape(1,n,2,4).transpose(1,2)
        out=F.scaled_dot_product_attention(q,k,v,is_causal=True,enable_gqa=True).transpose(1,2).reshape(1,n,16)
        actual=x+a.o_proj(out);z=_rms(actual,layer.post_attention_layernorm.weight)
        actual=actual+layer.mlp.down_proj(F.silu(layer.mlp.gate_proj(z))*layer.mlp.up_proj(z))
    torch.testing.assert_close(actual,expected,rtol=1e-5,atol=1e-5)
if __name__=='__main__':
    test_against_transformers();print('PASS synthetic Qwen3VL layer vs Transformers')

def test_multiaxis_rotary():
    from transformers.models.qwen3_vl.modeling_qwen3_vl import apply_rotary_pos_emb
    from native_h3.text_encoder import _vision_positions
    cfg=Qwen3VLTextConfig(hidden_size=256,intermediate_size=512,num_attention_heads=2,num_key_value_heads=1,head_dim=128,num_hidden_layers=1,rope_parameters={'rope_type':'default','rope_theta':5000000.,'mrope_section':[24,20,20]})
    grid=torch.tensor([[1,4,6]]); pos=_vision_positions(11,[(2,torch.zeros(6,5120),[],grid)],'cpu')
    assert pos.tolist()==[[0,1,2,2,2,2,2,2,5,6,7],[0,1,2,2,2,3,3,3,5,6,7],[0,1,2,3,4,2,3,4,5,6,7]]
    x=torch.randn(1,2,11,128);rotary=Qwen3VLTextRotaryEmbedding(cfg); cos,sin=rotary(x,pos[:,None,:])
    q,k=apply_rotary_pos_emb(x,x,cos,sin)
    torch.testing.assert_close(_rope(x,pos),q,rtol=1e-5,atol=1e-5)

if __name__=='__main__':
    test_multiaxis_rotary();print('PASS synthetic multi-axis rotary vs Transformers')
