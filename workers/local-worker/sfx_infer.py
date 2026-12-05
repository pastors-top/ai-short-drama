"""Process boundary for MMAudio SFX generation; invoked only by pipeline-worker.

Reads one request object from stdin, writes the report to ``request['report']``.
The model downloader is fed the vendored weight paths so it never fetches remote blobs,
and HF is pinned offline so the CLIP / bigvgan assets come from the configured cache.
"""
import json
import os
import sys
import time
from pathlib import Path

# MMAudio builds its checkpoints from './weights' and './ext_weights' shaped names; the
# downloader matches on the base name. Keep this list aligned with mmaudio.utils.download_utils.
CHECKSUMS = {
    'mmaudio_large_44k_v2.pth': '01ad4464f049b2d7efdaa4c1a59b8dfe',
    'mmaudio_small_44k.pth': 'babd74c884783d13701ea2820a5f5b6d',
    'v1-44.pth': 'fab020275fa44c6589820ce025191600',
    'synchformer_state_dict.pth': '5b2f5594b0730f70e41e549b7c94390c',
}
ENGINES = {'small_44k': 'MMAudio-small_44k', 'large_44k_v2': 'MMAudio-large_44k_v2'}
PROMPT_LIMIT = 500


def _required(config, *names):
    missing = [name for name in names if not config.get(name)]
    if missing:
        raise ValueError('config missing: ' + ', '.join(missing))


def _check_variant(variant):
    if variant not in ENGINES:
        raise ValueError('variant must be one of ' + ', '.join(sorted(ENGINES)) + ', got %r' % (variant,))


def _check_parameters(params, default_steps):
    prompt = params.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError('prompt must be a non-empty string')
    if len(prompt) > PROMPT_LIMIT:
        raise ValueError('prompt must be at most %d characters, got %d' % (PROMPT_LIMIT, len(prompt)))
    seconds = params.get('seconds')
    if not isinstance(seconds, int) or isinstance(seconds, bool):
        raise ValueError('seconds must be an integer')
    if not 1 <= seconds <= 30:
        raise ValueError('seconds must be between 1 and 30, got %s' % seconds)
    steps = params.get('steps', default_steps)
    if not isinstance(steps, int) or isinstance(steps, bool):
        raise ValueError('steps must be an integer')
    if not 1 <= steps <= 100:
        raise ValueError('steps must be between 1 and 100, got %s' % steps)
    variant = params.get('variant')
    if variant is not None:
        _check_variant(variant)
    return prompt, seconds, steps, variant


def _write(report_path, payload):
    target = Path(report_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')


def generate(request):
    """Runs one SFX job and returns the report dict."""
    task = request['task']
    config = request['config']
    _required(config, 'weightsDir', 'extWeightsDir', 'hfCache', 'defaultSampleRate', 'repo')
    default_steps = int(config.get('defaultSteps') or 25)
    params = task.get('parameters') or {}
    prompt, seconds, steps, variant = _check_parameters(params, default_steps)
    variant = variant or config.get('variant') or 'large_44k_v2'
    _check_variant(variant)

    weights_dir = Path(config['weightsDir']).resolve()
    ext_dir = Path(config['extWeightsDir']).resolve()
    hf_cache = Path(config['hfCache']).resolve()
    for directory, label in ((weights_dir, 'weightsDir'), (ext_dir, 'extWeightsDir'), (hf_cache, 'hfCache')):
        if not directory.is_dir():
            raise ValueError('%s is not a directory: %s' % (label, directory))

    os.environ['HF_HOME'] = str(hf_cache)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ.pop('HF_HUB_DISABLE_IMPLICIT_TOKEN', None)

    # ModelConfig resolves './weights' and './ext_weights' against the cwd, so the run root
    # must be the directory holding them; otherwise the downloader writes into the cwd.
    run_root = Path(config['repo']).resolve()
    if weights_dir.parent != ext_dir.parent:
        raise ValueError('weightsDir %s and extWeightsDir %s must share one parent' % (weights_dir, ext_dir))
    os.chdir(str(run_root))
    sys.path.insert(0, str(run_root))

    import soundfile  # noqa: F401  (import here so the chdir above happens first)
    import torch

    from mmaudio.eval_utils import all_model_cfg, generate, load_video
    from mmaudio.model.flow_matching import FlowMatching
    from mmaudio.model.networks import get_my_mmaudio
    from mmaudio.model.utils.features_utils import FeaturesUtils

    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True

    source = config.get('source')
    if source and not Path(source).is_file():
        raise ValueError('source video not found: %s' % source)

    torch.cuda.reset_peak_memory_stats()
    started = time.time()
    cfg = all_model_cfg[variant]
    expected = {Path(cfg.model_path).name: weights_dir / Path(cfg.model_path).name,
                Path(cfg.vae_path).name: ext_dir / Path(cfg.vae_path).name,
                Path(cfg.synchformer_ckpt).name: ext_dir / Path(cfg.synchformer_ckpt).name}
    for name, vendored in expected.items():
        if name not in CHECKSUMS:
            raise ValueError('no checksum recorded for %s' % name)
        if not vendored.is_file():
            raise ValueError('weight file missing: %s' % vendored)
    cfg.model_path = expected[Path(cfg.model_path).name]
    cfg.vae_path = expected[Path(cfg.vae_path).name]
    cfg.synchformer_ckpt = expected[Path(cfg.synchformer_ckpt).name]
    cfg.download_if_needed()  # vendored paths verify the md5 and skip the download

    device, dtype = 'cuda', torch.bfloat16
    # Everything below runs under inference_mode: bigvgan rebuilds weight-norm on decode, and
    # tensors born outside it would make that rebuild raise "Inference tensors cannot be saved".
    with torch.inference_mode():
        net = get_my_mmaudio(cfg.model_name).to(device, dtype).eval()
        net.load_weights(torch.load(cfg.model_path, map_location=device, weights_only=True))
        loaded = time.time()

        feature_utils = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt,
                                      enable_conditions=True, mode=cfg.mode,
                                      bigvgan_vocoder_ckpt=cfg.bigvgan_16k_path, need_vae_encoder=False)
        feature_utils = feature_utils.to(device, dtype).eval()

        seq_cfg = cfg.seq_cfg
        seq_cfg.duration = float(seconds)
        net.update_seq_lengths(seq_cfg.latent_seq_len, seq_cfg.clip_seq_len, seq_cfg.sync_seq_len)

        if source:
            info = load_video(Path(source), float(seconds))
            clip_frames = info.clip_frames.unsqueeze(0)
            sync_frames = info.sync_frames.unsqueeze(0)
            seq_cfg.duration = info.duration_sec
            net.update_seq_lengths(seq_cfg.latent_seq_len, seq_cfg.clip_seq_len, seq_cfg.sync_seq_len)
        else:
            clip_frames, sync_frames = None, None

        rng = torch.Generator(device=device)
        rng.manual_seed(int(config.get('seed') or 42))
        fm = FlowMatching(min_sigma=0, inference_mode='euler', num_steps=steps)
        audios = generate(clip_frames, sync_frames, [prompt], negative_text=[''], feature_utils=feature_utils,
                          net=net, fm=fm, rng=rng, cfg_strength=4.5)
        torch.cuda.synchronize()
        finished = time.time()

        audio = audios.float().cpu()[0]
    wav = Path(config['output']).resolve()
    wav.parent.mkdir(parents=True, exist_ok=True)
    # torchaudio>=2.9 saves through torchcodec, which needs FFmpeg 4-7; soundfile writes directly.
    soundfile.write(str(wav), audio.numpy().T, seq_cfg.sampling_rate, subtype='PCM_16')

    import hashlib
    with wav.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    frames = soundfile.info(str(wav))
    return {'objectKey': wav.name, 'engine': ENGINES[variant], 'variant': variant,
            'durationMs': round(frames.frames / frames.samplerate * 1000),
            'sampleRate': int(frames.samplerate), 'channels': int(frames.channels), 'sha256': digest,
            'elapsedSeconds': round(finished - started, 2), 'loadSeconds': round(loaded - started, 2),
            'vramPeakAllocatedBytes': int(torch.cuda.max_memory_allocated()),
            'vramPeakReservedBytes': int(torch.cuda.max_memory_reserved()),
            'sourceVideo': str(source) if source else None, 'steps': steps}


def main():
    request = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    report = request['report']
    try:
        payload = generate(request)
    except Exception as exc:
        _write(report, {'error': '%s: %s' % (type(exc).__name__, exc)})
        print(type(exc).__name__ + ': ' + str(exc), file=sys.stderr)
        return 2
    _write(report, payload)
    print('REPORT ' + json.dumps(payload, ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
