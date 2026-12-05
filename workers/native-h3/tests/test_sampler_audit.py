"""CPU reference tests: 3+ step RES, sigma grid, FL2VA layout and audio shift."""
import math
import torch
from native_h3.sampler import sample,sigma_schedule
from native_h3.model import PackedLayout,mask_row_values,time_shift_sigma


def velocity(state,sigma):
    return [torch.sin(z*.31)+z*.07+sigma*.03 for z in state]

class FakeModel:
    def __call__(self,state,timestep,context,options,minimax_payload=None):
        assert minimax_payload['audio_scale']==4.0
        return velocity(state,timestep[0]/1000.)


def independent_reference(steps,seed):
    # Independent scalar simple scheduler and deterministic phi-function update.
    grid=[12.0*((1000-int(i*1000/steps))/1000)/(1+11*((1000-int(i*1000/steps))/1000)) for i in range(steps)]+[0.]
    g=torch.Generator(device='cpu').manual_seed(seed)
    state=[torch.randn((1,24,2,2,2),generator=g),torch.randn((1,32,2,8),generator=g)]
    old=None
    for i,(sig,next_sig) in enumerate(zip(grid,grid[1:])):
        v=velocity(state,sig);den=[x-sig*y for x,y in zip(state,v)]
        if old is None or next_sig==0:
            state=[x+y*(next_sig-sig) for x,y in zip(state,v)]
        else:
            h=math.log(sig/next_sig); hp=math.log(grid[i-1]/sig)
            c=-hp/h; p1=-math.expm1(-h)/h; p2=(1-p1)/h
            b1=p1-p2/c;b2=p2/c
            state=[math.exp(-h)*x+h*(b1*d+b2*o) for x,d,o in zip(state,den,old)]
        old=den
    return state[0],state[1]/4


def test_multistep():
    for steps in (3,4,7):
        seen=[];actual=sample(FakeModel(),torch.zeros(1,2,5120),torch.ones(2,dtype=torch.long),32,32,5,steps,123,device='cpu',diagnostics=seen)
        expected=independent_reference(steps,123)
        for a,b in zip(actual,expected):torch.testing.assert_close(a,b,rtol=2e-5,atol=2e-5)
        assert len(seen)==steps
        base=torch.arange(1,1001,dtype=torch.float32)/1000
        shifted=12*base/(1+11*base)
        reference=torch.tensor([float(shifted[-(1+int(i*1000/steps))]) for i in range(steps)]+[0.])
        torch.testing.assert_close(sigma_schedule(steps),reference,rtol=1e-6,atol=1e-6)


def test_keyframe_and_masks():
    latent=torch.zeros(1,24,1,4,4);keyframes=[{'resolved_frame_index':0,'latent':latent},{'resolved_frame_index':21,'latent':latent}]
    layout=PackedLayout(text_len=7,latent_t=7,latent_h=4,latent_w=4,audio_t=37,keyframes=keyframes)
    cond=[(a,b) for a,b,k in layout.segments if k=='cond']; assert len(cond)==2
    a,b=cond[0];c,d=cond[1];assert b-a==4 and d-c==4
    assert torch.all(layout.position_ids[a:b,0]==7)
    assert torch.all(layout.position_ids[c:d,0]==42)
    assert layout.img_update.numel()==36 and not layout.img_update[:8].any() and layout.img_update[8:].all()
    mask=torch.ones((2,4,4));mask[0,:2,:2]=0;mask[1,2:,2:]=.25
    torch.testing.assert_close(mask_row_values(mask,2,4,4),torch.tensor([0.,1.,1.,1.,1.,1.,1.,.25]))
    assert mask_row_values(torch.ones((2,4,4)),2,4,4) is None


def test_audio_shift():
    for s in (.001,.1,.4,.9,1.):
        expected=(3*s)/(12-9*s)
        torch.testing.assert_close(time_shift_sigma(torch.tensor(s),12.,3.),torch.tensor(expected),rtol=1e-6,atol=1e-7)

if __name__=='__main__':
    test_multistep();test_keyframe_and_masks();test_audio_shift();print('PASS synthetic RES(3,4,7), shifted schedule, keyframes, masks, audio shift')

def test_audio_carry_derivative():
    import types
    from native_h3.model import MiniMaxH3Model
    model=object.__new__(MiniMaxH3Model);torch.nn.Module.__init__(model)
    model.sigma_shift_video=12.;model.sigma_shift_audio=3.
    def fake(self,x,timestep,context,transformer_options,**kwargs):
        self.observed_audio=x[1].clone();return [torch.ones_like(x[0])*.75,torch.ones_like(x[1])*.2]
    model._forward=types.MethodType(fake,model)
    for sigma in (.1,.4,.9):
        v=torch.zeros(1,1);audio=torch.tensor([[1.7]]);mask=torch.tensor([[.5]])
        out=model.forward([v,audio],torch.tensor([sigma*1000]),torch.zeros(1,1,1),{},minimax_payload={'audio_scale':4.},audio_denoise_mask=mask)
        ratio=4-3*sigma; true_audio=audio/ratio
        torch.testing.assert_close(model.observed_audio,true_audio,rtol=1e-6,atol=1e-6)
        expected=-3*true_audio+(4/ratio)*(.2*.5)
        torch.testing.assert_close(out[1],expected,rtol=1e-6,atol=1e-6)

if __name__=='__main__':test_audio_carry_derivative();print('PASS analytic audio carry derivative and mask')
