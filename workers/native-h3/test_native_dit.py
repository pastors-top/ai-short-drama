import tempfile, unittest
from pathlib import Path
import torch
from safetensors.torch import save_file
from native_h3.reader import SafeReader
from native_h3.loader import DiTLoader
from native_h3.model import MiniMaxH3Model
from native_h3.sampler import sigma_schedule, sample


class NativeDiTTests(unittest.TestCase):
    def test_streaming_model_matches_eager_for_float_checkpoint(self):
        torch.manual_seed(10)
        model=MiniMaxH3Model(hidden_size=16,num_layers=1,token_refiner_num_layers=1,num_attention_heads=2,attention_head_dim=8,ffn_hidden_size=32,latents_dim=24,audio_latents_dim=32,text_dim=12,timestep_input_dim=8,time_embed_hidden_size=16,time_embed_dim=8,rope_inv_freq_len=1,dtype=torch.float32,device='cpu',operations=torch.nn).eval()
        model.rope.inv_freq.fill_(1)
        video=torch.randn(1,24,2,4,4);audio=torch.randn(1,32,2,8);context=torch.randn(1,3,12); time=torch.tensor([500.])
        tags={'text_token_tags':torch.ones(3,dtype=torch.long)}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'small.safetensors';save_file(model.state_dict(),str(path))
            with SafeReader(path) as f:
                self.assertTrue(torch.equal(f.get_slice('blocks.0.mlp.fc1.weight')[1:3],model.blocks[0].mlp.fc1.weight[1:3]))
            with torch.inference_mode():
                expected=model([video,audio],time,context,{},minimax_payload=tags)
                with DiTLoader(path,device='cpu',dtype=torch.float32) as streamed:
                    actual=streamed([video,audio],time,context,{},minimax_payload=tags)
            for a,b in zip(expected,actual): torch.testing.assert_close(a,b)

    def test_res_multistep_integrates_constant_flow(self):
        class ConstantVelocity:
            def __call__(self, streams, *args, **kwargs):
                return [torch.ones_like(x) for x in streams]
        g = torch.Generator().manual_seed(1)
        video = torch.randn((1,24,2,2,2), generator=g)
        audio = torch.randn((1,32,2,8), generator=g)
        result = sample(ConstantVelocity(), torch.zeros(1,1,1), torch.ones(1), 32,32,5,5,1,'cpu')
        torch.testing.assert_close(result[0], video-1, atol=1e-6, rtol=0)
        torch.testing.assert_close(result[1], (audio-1)/4, atol=1e-6, rtol=0)

    def test_sigmas_are_decreasing(self):
        s=sigma_schedule(20)
        self.assertEqual(s[0].item(),1.0); self.assertEqual(s[-1].item(),0.0)
        self.assertTrue(bool(torch.all(s[:-1]>s[1:])))

if __name__=='__main__': unittest.main()
