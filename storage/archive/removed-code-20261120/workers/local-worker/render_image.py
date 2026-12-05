"""Offline native inference in a child process; the parent enforces the deadline."""
import json
import os
import sys
from pathlib import Path
from image_prompt_limits import validate_prompt_lengths

try:
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    import torch
    from diffusers import DiffusionPipeline
    request = json.load(sys.stdin)
    dtype = torch.float16 if request['device'].startswith('cuda') else torch.float32
    model = Path(request['model'])
    if model.is_file():
        # Single-file checkpoints are disabled; only diffusers directories remain.
        raise RuntimeError('SD1.5 single-file image models are globally disabled')
    pipe = DiffusionPipeline.from_pretrained(str(model), local_files_only=True, torch_dtype=dtype)
    # Refuse silent CLIP truncation of either style or scene conditions.
    validate_prompt_lengths(pipe.tokenizer, request)
    scheduler = request.get('scheduler', 'dpmpp_2m_karras')
    if scheduler == 'dpmpp_2m_karras':
        from diffusers import DPMSolverMultistepScheduler
        pipe.scheduler = DPMSolverMultistepScheduler.from_config(
            pipe.scheduler.config, algorithm_type='dpmpp++', solver_order=2, use_karras_sigmas=True)
    elif scheduler != 'pndm':
        raise ValueError('unsupported image scheduler')
    steps, size = request['steps'], request['size']
    if not 1 <= steps <= 100 or not 64 <= size <= 1024 or size % 8:
        raise ValueError('IMAGE_STEPS must be 1..100 and IMAGE_SIZE a multiple of 8 from 64..1024')
    pipe.to(request['device'])
    generator = torch.Generator(device=request['device']).manual_seed(request['seed'])
    images = pipe(request['prompt'], negative_prompt=request.get('negativePrompt'), generator=generator,
                  num_inference_steps=steps, guidance_scale=request.get('guidanceScale', 7.0),
                  height=size, width=size).images
    if not images:
        raise RuntimeError('pipeline returned no images')
    images[0].save(request['output'], format='PNG')
except Exception as exc:
    print(f'{type(exc).__name__}: {exc}', file=sys.stderr)
    sys.exit(1)
