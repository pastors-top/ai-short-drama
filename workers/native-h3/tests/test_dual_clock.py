"""Independent CPU checks of the full-noise dual-clock Euler contract."""
import torch
from native_h3.sampler import sample_dual_clock, native_flow_schedule

class ConstantVelocity:
    def __call__(self, state, timestep, context, options, minimax_payload):
        assert minimax_payload['audio_scale'] == 1.0
        assert options['minimax_h3_sigma_shift_video'] == 12.0
        assert options['minimax_h3_sigma_shift_audio'] == 3.0
        return [torch.ones_like(state[0])*0.25, torch.ones_like(state[1])*0.75]

def test_dual_clock_full_noise_and_schedule():
    seed=42
    g=torch.Generator(device='cpu').manual_seed(seed)
    v=torch.randn((1,24,7,2,2),generator=g)
    a=torch.randn((1,32,2,37),generator=g)
    report=[]
    actual=sample_dual_clock(ConstantVelocity(),torch.zeros(1,2,5120),torch.ones(2,dtype=torch.long),32,32,22,8,seed,device='cpu',diagnostics=report)
    torch.testing.assert_close(actual[0],v-.25,atol=1e-6,rtol=1e-6)
    torch.testing.assert_close(actual[1],a-.75,atol=1e-6,rtol=1e-6)
    assert len(report)==8
    assert report[1]['sigmaAudio'] < report[1]['sigmaVideo']
    base=torch.linspace(1,0,9); torch.testing.assert_close(native_flow_schedule(8),12*base/(1+11*base))
