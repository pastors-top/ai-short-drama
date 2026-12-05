import torch
from native_h3.model import PackedLayout, MiniMaxH3Model
from native_h3.sampler import sample_dual_clock

def test_reference_layout_and_sampler_transmit_latents():
    lat1=torch.full((1,24,1,2,2),1.0);lat2=torch.full((1,24,1,2,2),2.0)
    refs=[{'kind':'image','latent_h':2,'latent_w':2,'latent':lat1},{'kind':'image','latent_h':2,'latent_w':2,'latent':lat2}]
    layout=PackedLayout(4,7,2,2,37,refs=refs)
    assert [s[2] for s in layout.segments]==['text','ref_img','ref_img','audio','video']
    assert layout.seq_len==4+2+74+7
    assert layout.position_ids[4,0]==4 and layout.position_ids[5,0]==5
    assert layout.position_ids[6,0]==6
    class Fake:
        def __call__(self,state,timestep,context,options,minimax_payload):
            assert minimax_payload['refs'] is refs
            assert minimax_payload['cond_video_latents'][0] is lat1
            assert minimax_payload['cond_video_latents'][1] is lat2
            return [torch.zeros_like(z) for z in state]
    sample_dual_clock(Fake(),torch.zeros(1,4,5120),torch.ones(4,dtype=torch.long),32,32,22,1,1,device='cpu',refs=refs)
    model=object.__new__(MiniMaxH3Model);torch.nn.Module.__init__(model);model.patch_size=(1,2,2)
    rows=model._cond_video_rows({'cond_video_latents':[lat1,lat2],'visual_cond_noise_aug':1},'cpu')
    assert rows.shape==(2,96) and torch.all(rows[0]==1) and torch.all(rows[1]==2)
