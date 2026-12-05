"""Real checkpoint, real visual tower and two images, full 50-layer encoder."""
import argparse,json,time
from pathlib import Path
import torch
from PIL import Image
from native_h3.text_encoder import load_text_encoder
p=argparse.ArgumentParser();p.add_argument('checkpoint');p.add_argument('--device',default='cuda');p.add_argument('--report',required=True);a=p.parse_args()
torch.cuda.reset_peak_memory_stats();start=time.perf_counter()
encoder=load_text_encoder(a.checkpoint,a.device)
context,mask,tags=encoder.encode('A rainy night.',[Image.new('RGB',(32,32),(200,60,30)),Image.new('RGB',(32,32),(20,80,180))])
result={'kind':'REAL_CHECKPOINT_TWO_IMAGE_FULL_50_LAYERS','shape':list(context.shape),'mask_shape':list(mask.shape),'dtype':str(context.dtype),'finite':bool(torch.isfinite(context).all()),'absmax':float(context.abs().max()),'mean':float(context.float().mean()),'mask_sum':int(mask.sum()),'tag_zeros':int((tags==0).sum()),'tag_ones':int((tags==1).sum()),'elapsed_seconds':round(time.perf_counter()-start,2),'gpu_peak_bytes':torch.cuda.max_memory_allocated()}
Path(a.report).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result),flush=True)
if not result['finite'] or result['tag_zeros']<12 or result['mask_sum']!=result['shape'][1]:raise SystemExit(1)
