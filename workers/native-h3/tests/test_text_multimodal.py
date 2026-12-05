"""Synthetic multimodal composition tests; does not test a trained network."""
import torch
from unittest.mock import patch
from native_h3.text_encoder import MiniMaxH3TextEncoder

class Tokenizer:
    def encode(self,text,add_special_tokens=False):return [41] if text else []
class Reader:
    def __init__(self,path):pass
    def __enter__(self):return self
    def __exit__(self,*args):pass

def test_two_images():
    enc=object.__new__(MiniMaxH3TextEncoder);enc.path='unused';enc.device=torch.device('cpu');enc.dtype=torch.float32;enc.max_tokens=100;enc.tokenizer=Tokenizer()
    seen={}
    def fake_forward(ids,vision):
        seen['ids']=ids;seen['vision']=vision
        return torch.zeros((1,len(ids),5120))
    enc._encode_ids=fake_forward
    output=(torch.zeros((4,5120)),[torch.zeros((4,5120)) for _ in range(3)],torch.tensor([[1,4,4]]))
    with patch('native_h3.text_encoder.SafeReader',Reader),patch('native_h3.vision_encoder.encode_images',return_value=[output,output]):
        context,mask,tags=enc.encode('text',[torch.zeros(2,2,3),torch.zeros(2,2,3)])
    assert seen['ids']==[41,151652,151643,151643,151643,151643,151653,41,151652,151643,151643,151643,151643,151653,41]
    assert tags.tolist()==[1,0,0,0,0,0,0,1,0,0,0,0,0,0,1]
    assert mask.shape==(1,15) and context.shape==(1,15,5120)
    assert [v[0] for v in seen['vision']]==[2,9]

if __name__=='__main__':test_two_images();print('PASS synthetic image token composition')


def test_image_limit():
    from PIL import Image
    from native_h3.text_encoder import _prepare_image
    a=_prepare_image(Image.new('RGB',(1200,600)))
    assert tuple(a.shape)==(192,384,3)
    b=_prepare_image(torch.zeros(1,640,1280,3))
    assert tuple(b.shape)==(192,384,3)
    assert tuple(_prepare_image(torch.zeros(20,30,3)).shape)==(20,30,3)

if __name__=='__main__':test_image_limit();print('PASS bounded image input')
