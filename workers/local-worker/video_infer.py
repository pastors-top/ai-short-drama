"""Process boundary for native CUDA failures; invoked only by pipeline-worker."""
import importlib.util
import json
import os
import sys
from pathlib import Path


def main():
    request=json.loads(sys.stdin.buffer.read().decode('utf-8'))
    runtime_dir = Path(__file__).resolve().parents[1]/'video-worker'
    sys.path.insert(0, str(runtime_dir))
    spec=importlib.util.spec_from_file_location('video_runtime',runtime_dir/'video_runtime.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if os.environ.get('VIDEO_ATTENTION_BACKEND'): request['config']['attention_backend']=os.environ['VIDEO_ATTENTION_BACKEND']
    if os.environ.get('VIDEO_OFFLOAD_MODE'): request['config']['offload_mode']=os.environ['VIDEO_OFFLOAD_MODE']
    result=module.generate(request['task'],request['config'])
    Path(request['report']).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(type(exc).__name__+': '+str(exc),file=sys.stderr)
        sys.exit(1)
