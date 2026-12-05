"""Operator-owned local media selection. No inference, downloads or service calls."""
import json
import logging
import hashlib
import os
import sys
from pathlib import Path


DEFAULT_SELECTION = Path(__file__).resolve().parents[2] / 'config' / 'model-selection.json'
REGISTRY = DEFAULT_SELECTION.parents[1] / 'storage' / 'models' / 'registry.json'

# Image families this module is allowed to resolve. 'sd15' stays listed so the
# disable message names the family that was blocked; 'test_only' exists so the
# selection tests can exercise weight validation against a neutral family. It has
# no inference implementation anywhere in the platform.
KNOWN_IMAGE_FAMILIES = frozenset({'sd15', 'test_only'})
# Families blocked regardless of the operator profile, so editing the disable
# list cannot silently restore a retired image family.
GLOBALLY_DISABLED_IMAGE_FAMILIES = frozenset({'sd15'})


def repo_path(value):
    path = Path(value)
    return path if path.is_absolute() else DEFAULT_SELECTION.parents[1] / path



def load_selection(path=DEFAULT_SELECTION):
    profile = json.loads(Path(path).read_text(encoding='utf-8'))
    if profile.get('schema_version') != 1:
        raise ValueError('unsupported model selection schema')
    # Family is settled before any weight is resolved, so neither a disabled family
    # nor an unknown family name can reach the loader.
    image = profile.get('image')
    disabled = profile.get('disabled_image_families') or []
    if image:
        family = image.get('family')
        if not isinstance(family, str) or family not in KNOWN_IMAGE_FAMILIES:
            raise ValueError('unsupported image family')
        if family in disabled or family in GLOBALLY_DISABLED_IMAGE_FAMILIES:
            raise ValueError('image family ' + family + ' is globally disabled')
    root = repo_path(os.environ.get('MODEL_ROOT') or profile['model_root']).resolve(strict=True)
    def weight(key, source_root=root):
        relative = Path(key)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('model must be relative to model_root')
        target = (source_root / relative).resolve(strict=True)
        if not target.is_relative_to(source_root) or not target.is_file() or target.suffix.lower() != '.safetensors':
            raise ValueError('invalid local model weight: ' + key)
        return str(target)
    # No local image family is available; image fields stay None so nothing can bind.
    video = profile['video']
    image_model = image_vae = image_vae_sha256 = image_identity = None
    image_stat = None
    if image:
        image_root = Path(image.get('model_root', root)).resolve(strict=True)
        image_model = weight(image['checkpoint'], image_root)
        image_stat = Path(image_model).stat()
        image_vae = weight(image['vae'], image_root) if image.get('vae') else None
        if image_vae:
            vae_digest = hashlib.sha256()
            with Path(image_vae).open('rb') as stream:
                for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
                    vae_digest.update(block)
            image_vae_sha256 = vae_digest.hexdigest()
    # Source paths are always checked first; a cache cannot replace missing source models.
    video_sources = {k: weight(video[k]) for k in ('checkpoint', 'text_encoder', 'video_vae', 'audio_vae')}
    cached = {}
    if video.get('cache_root'):
        try:
            cache_root = Path(video['cache_root'])
            if not cache_root.is_absolute():
                cache_root = DEFAULT_SELECTION.parents[1] / cache_root
            cache_root = cache_root.resolve(strict=True)
            manifest = json.loads((cache_root / 'manifest.json').read_text(encoding='utf-8'))
            registry = json.loads(REGISTRY.read_text(encoding='utf-8'))
            if manifest['schema_version'] != 1:
                raise ValueError('invalid cache manifest schema')
            entries = {entry['object_key']: entry for entry in registry['entries']}
            for key, source in video_sources.items():
                source_path = Path(source)
                record = manifest['entries'][video[key]]
                registered = entries[video[key]]
                stat = source_path.stat()
                cache_path = (cache_root / record['cache_file']).resolve(strict=True)
                cache_stat = cache_path.stat()
                if (not cache_path.is_relative_to(cache_root) or not cache_path.is_file()
                    or Path(record['source_path']).resolve() != source_path
                    or Path(registered['local_path']).resolve() != source_path
                    or record['source_size'] != stat.st_size or record['source_mtime_ns'] != stat.st_mtime_ns
                    or registered['size_bytes'] != stat.st_size or record['sha256'] != registered['sha256']
                    or record['cache_size'] != cache_stat.st_size or record['cache_mtime_ns'] != cache_stat.st_mtime_ns
                    or cache_stat.st_size != stat.st_size):
                    raise ValueError('cache metadata mismatch')
                cached[key] = str(cache_path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # Fail closed as a set: avoid mixing cached and source weights.
            logging.getLogger(__name__).warning('H3 cache unavailable or invalid; using selected source weights: %s', exc)
            cached = {}

    # Explicit TURBO cache is optional; the runtime verifies the full pinned SHA
    # before use, and the configured source must remain present.
    if video.get('checkpoint_cache_path'):
        cache_path = Path(video['checkpoint_cache_path'])
        if not cache_path.is_absolute():
            cache_path = DEFAULT_SELECTION.parents[1] / cache_path
        cache_path = cache_path.resolve(strict=True)
        source_path = Path(video_sources['checkpoint'])
        if not cache_path.is_file() or cache_path.name != source_path.name or cache_path.stat().st_size != source_path.stat().st_size:
            raise ValueError('invalid TURBO checkpoint cache')
        cached['checkpoint'] = str(cache_path)

    if video['family'] != 'minimax_h3':
        raise ValueError('selected video family must be minimax_h3')
    # The H3 Qwen3-VL file is a video encoder, not an Ollama script model.
    return {
        'image_model': image_model,
        'image_vae': image_vae,
        'image_vae_sha256': image_vae_sha256,
        'image_model_id': image_identity,
        'image_model_stat': (image_stat.st_size, image_stat.st_mtime_ns) if image_stat else None,
        'tokenizer': str((DEFAULT_SELECTION.parents[1] / image['tokenizer_path']).resolve(strict=True)) if image else None,
        'image_controlnets': {name: weight(path, image_root) for name, path in image.get('controlnets', {}).items()
                              if name in ('openpose', 'canny')} if image else {},
        'image_families_available': False,
        'video_family': video['family'],
        'video_model_path': cached.get('checkpoint', video_sources['checkpoint']),
        'video_text_encoder': cached.get('text_encoder', video_sources['text_encoder']),
        'video_vae': cached.get('video_vae', video_sources['video_vae']),
        'video_audio_vae': cached.get('audio_vae', video_sources['audio_vae']),
        'video_runtime': video.get('runtime', 'native_h3'),
        'video_python': str(repo_path(os.environ.get('VIDEO_PYTHON') or video.get('python_path') or sys.executable).resolve()),
        'video_runtime_status': video.get('runtime_status', 'PENDING_NATIVE_ADAPTER'),
        'video_limits': video.get('runtime_limits', {'max_frames': 124, 'max_pixels': 193536, 'max_pixel_frames': 19329024}),
    }
