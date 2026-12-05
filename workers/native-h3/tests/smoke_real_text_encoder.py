"""Opt-in actual-weight test. Run only in the assigned exclusive model slot."""
import argparse,json,time
import torch
from native_h3.text_encoder import load_text_encoder

p=argparse.ArgumentParser();p.add_argument('checkpoint');p.add_argument('--device',default='cuda');p.add_argument('--layers',type=int,choices=[1,50],default=1);p.add_argument('--prompt',default='A rainy night.');args=p.parse_args()
if args.device.startswith('cuda'):torch.cuda.reset_peak_memory_stats()
t=time.perf_counter();encoder=load_text_encoder(args.checkpoint,args.device)
ids=encoder.token_ids(args.prompt);context=encoder._encode_ids(ids,stop_after=args.layers)
print(json.dumps({'kind':'REAL_CHECKPOINT','layers':args.layers,'token_count':len(ids),'shape':list(context.shape),'dtype':str(context.dtype),'finite':bool(torch.isfinite(context).all()),'absmax':float(context.abs().max()),'mean':float(context.float().mean()),'elapsed_seconds':round(time.perf_counter()-t,2),'gpu_peak_bytes':torch.cuda.max_memory_allocated() if args.device.startswith('cuda') else None}),flush=True)
if not bool(torch.isfinite(context).all()):raise SystemExit(1)
