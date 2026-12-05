"""Synthetic quantization tests; no model weights or GPU required."""
import json,tempfile
from pathlib import Path
import torch
from safetensors.torch import save_file
from native_h3.reader import SafeReader
from native_h3.quantization import linear,rotate,_unblock


def metadata(value):return torch.tensor(list(json.dumps(value).encode()),dtype=torch.uint8)

def blocked(m):
    rows,cols=m.shape;nr=(rows+127)//128;nc=(cols+3)//4
    pad=torch.zeros((nr*128,nc*4),dtype=m.dtype);pad[:rows,:cols]=m
    return pad.view(nr,128,nc,4).permute(0,2,1,3).reshape(-1,4,32,4).transpose(1,2).reshape(nr*128,nc*4)

def test_int8(tmp_path):
    torch.manual_seed(4);w=torch.randint(-25,25,(7,16),dtype=torch.int8);sc=torch.rand((7,1));x=torch.randn(2,16);b=torch.randn(7)
    file=tmp_path/'weights.safetensors';save_file({'layer.weight':w,'layer.weight_scale':sc,'layer.comfy_quant':metadata({'format':'int8_tensorwise','convrot':True,'convrot_groupsize':16})},file)
    with SafeReader(file) as f: actual=linear(f,'layer',x,b,chunk_rows=3)
    expected=torch.nn.functional.linear(rotate(x,16),w.float()*sc,b)
    torch.testing.assert_close(actual,expected)
    torch.testing.assert_close(rotate(rotate(x,16),16),x,rtol=1e-5,atol=1e-5)

def test_fp4(tmp_path):
    torch.manual_seed(8);rows,cols=128,32;idx=torch.randint(0,16,(rows,cols));packed=((idx[:,0::2]<<4)|idx[:,1::2]).to(torch.uint8)
    scale=torch.rand((rows,cols//16)).to(torch.float8_e4m3fn);mult=torch.tensor(.75)
    file=tmp_path/'weights.safetensors';save_file({'layer.weight':packed,'layer.weight_scale':blocked(scale),'layer.weight_scale_2':mult,'layer.comfy_quant':metadata({'format':'nvfp4'})},file)
    x=torch.randn(2,cols);lut=torch.tensor([0,.5,1,1.5,2,3,4,6,-0.,-.5,-1,-1.5,-2,-3,-4,-6]);expected=lut[idx].reshape(rows,-1,16)*scale.float().unsqueeze(-1)*mult
    with SafeReader(file) as f: actual=linear(f,'layer',x,chunk_rows=31)
    torch.testing.assert_close(actual,x@expected.reshape(rows,cols).T,rtol=1e-5,atol=1e-5)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        test_int8(Path(d));test_fp4(Path(d))
    print('PASS synthetic INT8 ConvRot + blocked NVFP4')


def test_independent_scale_index():
    rows,cols=256,20
    physical=torch.arange(rows*cols).reshape(rows,cols)
    decoded=_unblock(physical,rows,cols)
    for row in [0,1,31,32,63,64,127,128,255]:
        for col in [0,3,4,11,19]:
            off=((row//128)*((cols+3)//4)+col//4)*512+(row%32)*16+(row%128//32)*4+col%4
            assert int(decoded[row,col])==int(physical.flatten()[off])

if __name__=='__main__':test_independent_scale_index();print('PASS FP4 physical scale indices')


def test_row_chunk_sizes_and_cached_scale_agree(tmp_path):
    torch.manual_seed(47)
    weights=torch.randint(-20,20,(2049,256),dtype=torch.int8)
    scale=torch.tensor(0.002)
    path=tmp_path/'q.safetensors'
    save_file({'q.weight':weights,'q.weight_scale':scale,'q.comfy_quant':metadata({'format':'int8_tensorwise','convrot':True,'convrot_groupsize':256})},path)
    x=torch.randn(3,256)
    with SafeReader(path) as f:
        a=linear(f,'q',x,chunk_rows=512)
        b=linear(f,'q',x,chunk_rows=1024)
        c=linear(f,'q',x,chunk_rows=2048)
        assert 'q.weight_scale' in f._small_cache and 'q.comfy_quant' in f._small_cache
    torch.testing.assert_close(a,b,rtol=0,atol=0)
    torch.testing.assert_close(a,c,rtol=0,atol=0)


def test_mlp_sequence_chunk_equivalence():
    import torch.nn as nn
    from native_h3.model import MLP
    torch.manual_seed(13)
    module=MLP(16, 32, operations=nn)
    x=torch.randn(4097,16)
    def project(part):
        a,b=module.fc1(part).chunk(2,dim=-1)
        return module.fc2(torch.nn.functional.silu(a)*b)
    old=torch.cat([project(part) for part in x.chunk(2,dim=0)])
    new=module(x)
    torch.testing.assert_close(new,old,rtol=1e-6,atol=1e-6)
