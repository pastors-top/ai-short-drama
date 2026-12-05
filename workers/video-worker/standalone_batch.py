"""Execute a director shot plan serially in one independent H3 process.

Usage: python standalone_batch.py PLAN.json OUTPUT_DIR --start 0 --end 1
The half-open range enables explicit review between shots; no network services.
"""
import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'workers/native-h3'))
import h3_contract
from native_h3.runtime import generate, WEIGHTS


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('plan', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int, required=True)
    parser.add_argument('--allow-text-only', action='store_true', help='explicitly select the legacy T2VA path')
    args=parser.parse_args()
    plan=json.loads(args.plan.read_text(encoding='utf-8'))
    shots=plan['shots']
    project=plan.get('projectId', 'e3104b4f-14ac-48f0-9256-fafec97ff151')
    manifest=plan.get('inputManifest')
    if not 0 <= args.start < args.end <= len(shots): raise ValueError('invalid shot range')
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    modelroot=Path(r'F:\\comfyui\\ComfyUI-aki-v3.2\\ComfyUI\\models')
    binary=ROOT/'.temp/20261111-m7-ffmpeg/unpacked/ffmpeg-9.0.2-essentials_build/bin'
    config={'model_path':str(ROOT/'.temp/h3-turbo-cache'/WEIGHTS['model_path'][0]),
            'text_encoder':str(modelroot/'text_encoders'/WEIGHTS['text_encoder'][0]),
            'video_vae':str(modelroot/'vae'/WEIGHTS['video_vae'][0]),
            'audio_vae':str(modelroot/'vae'/WEIGHTS['audio_vae'][0]),
            'storage_root':str(ROOT/'storage'),'ffmpeg':str(binary/'ffmpeg.exe'),
            'ffprobe':str(binary/'ffprobe.exe'),'device':'cuda'}
    snap={'engine':'minimax_h3_turbo_ref2va_native','sampler':'dual_clock_euler','scheduler':'native_flow',
          'steps':8,'shiftVideo':12,'shiftAudio':3,'weightsSha256':{
           'checkpoint':WEIGHTS['model_path'][1],'textEncoder':WEIGHTS['text_encoder'][1],
           'videoVae':WEIGHTS['video_vae'][1],'audioVae':WEIGHTS['audio_vae'][1]}}
    for shot in shots[args.start:args.end]:
        name=shot['id']
        if not name or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in name): raise ValueError('invalid shot ID')
        target=out/(name+'.mp4'); report=out/(name+'.json')
        if target.exists() or report.exists(): raise FileExistsError('shot output already exists: '+name)
        refs=shot.get('referenceImages', [])
        if not refs and not args.allow_text_only:
            raise ValueError('shot requires confirmed referenceImages; use --allow-text-only only for explicit legacy T2VA')
        task={'projectId':project, 'id':str(uuid.uuid4()),'attempt':1,
              'parameters':{'prompt':shot['prompt'],'seed':shot['seed'],'width':1248,'height':704,
                            'frames':22,'fps':24,'steps':8,'runtimeSnapshot':snap, 'referenceImages':refs}}
        if refs: task['inputManifest']=manifest
        contract.validate_task(task)
        if refs: contract.verified_reference_images(task,config['storage_root'])
        start=time.monotonic(); print('SHOT_START',name,flush=True)
        result=generate(task,config,h3_contract)
        forbidden=[k for k in sys.modules if k.split('.')[0] in {'comfy','comfy_api','comfy_extras','nodes','folder_paths','node_helpers','comfy_kitchen'}]
        if forbidden: raise RuntimeError('forbidden imports: '+repr(forbidden))
        shutil.copyfile(ROOT/'storage'/result['objectKey'],target)
        report.write_text(json.dumps({'shot':name,'sourceGrounding':shot.get('grounding'),
          'runtime':result,'wallSeconds':time.monotonic()-start,'forbiddenImports':forbidden},ensure_ascii=False,indent=2),encoding='utf-8')
        print('SHOT_DONE',name,'seconds',round(time.monotonic()-start,2),flush=True)

if __name__=='__main__': main()
