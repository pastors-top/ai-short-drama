import hashlib
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import torch
from PIL import Image
from native_h3 import runtime
import h3_contract


class FrameWiringTests(unittest.TestCase):
    def test_verified_first_and_last_reach_text_and_video_vae(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); project=str(uuid.uuid4()); tid=str(uuid.uuid4()); assets={}; p={'prompt':'scene','width':64,'height':32,'frames':5,'fps':24,'steps':2,'seed':1}
            for field in ('firstFrameAssetId','lastFrameAssetId'):
                aid=str(uuid.uuid4()); p[field]=aid; path=root/'assets'/project/str(uuid.uuid4())/'1.png';path.parent.mkdir(parents=True)
                Image.new('RGB',(40,40),'red').save(path);data=path.read_bytes()
                assets[aid]={'objectKey':path.relative_to(root).as_posix(),'sha256':hashlib.sha256(data).hexdigest(),'sizeBytes':len(data),'mediaType':'image/png'}
            task={'id':tid,'projectId':project,'attempt':1,'parameters':p,'inputManifest':{'projectId':project,'assets':assets}}
            observed={}
            class Encoder:
                def encode(self,prompt,images=None):
                    observed['image_sizes']=[im.size for im in images]
                    return torch.zeros(1,1,12),torch.ones(1,1),torch.ones(1)
            class VAE:
                def encode(self,image):
                    self.test_shape=tuple(image.shape)
                    return torch.zeros(1,24,1,2,4)
                def decode(self,x): return torch.zeros(5,32,64,3)
            class Audio:
                def decode(self,x): return torch.zeros(1,2,6400),32000
            class Loader:
                def __init__(self,*args,**kwargs): pass
                def __enter__(self): return object()
                def __exit__(self,*args): pass
            def sampler(*args,**kwargs):
                observed['indices']=[x['resolved_frame_index'] for x in kwargs['keyframes']]
                observed['latents']=[tuple(x['latent'].shape) for x in kwargs['keyframes']]
                return torch.zeros(1),torch.zeros(1)
            def write(*args): Path(args[4]).write_bytes(b'fixture')
            cfg={'storage_root':root,'model_path':'x','text_encoder':'x','video_vae':'x','audio_vae':'x','ffmpeg':'x'}
            with patch('torch.cuda.is_available',return_value=True),patch('torch.cuda.reset_peak_memory_stats'),patch('torch.cuda.empty_cache'),patch('torch.cuda.max_memory_allocated',return_value=123),patch.object(runtime,'load_text_encoder',return_value=Encoder()),patch.object(runtime,'load_video_vae',side_effect=lambda *a,**k:VAE()),patch.object(runtime,'load_audio_vae',return_value=Audio()),patch.object(runtime,'DiTLoader',Loader),patch.object(runtime,'sample',side_effect=sampler),patch.object(runtime,'encode_mp4',side_effect=write),patch.object(h3_contract,'verify_and_publish',return_value={'objectKey':'ok'}):
                result=runtime.generate(task,cfg,h3_contract)
            self.assertEqual(observed['image_sizes'],[(64,32),(64,32)])
            self.assertEqual(observed['indices'],[0,4])
            self.assertEqual(observed['latents'],[(1,24,1,2,4)]*2)
            self.assertEqual(result['vramPeakAllocatedBytes'],123)

if __name__=='__main__':unittest.main()
