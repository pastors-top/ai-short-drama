"""Prepare a verified, immutable H3 weight cache without importing ComfyUI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[2]
KEYS = ('checkpoint', 'text_encoder', 'video_vae', 'audio_vae')


def prepare(selection_path, registry_path, copy_root, cache_root):
    profile = json.loads(Path(selection_path).read_text(encoding='utf-8'))
    registry = json.loads(Path(registry_path).read_text(encoding='utf-8'))
    source_root = Path(profile['model_root']).resolve(strict=True)
    copy_root = Path(copy_root).resolve(strict=True)
    cache_root = Path(cache_root).resolve()
    cache_root.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_root / 'manifest.json'
    if manifest_path.exists():
        raise FileExistsError(f'refusing to overwrite {manifest_path}')
    records = {item['object_key']: item for item in registry['entries']}
    manifest = {'schema_version': 1, 'entries': {}}
    started = time.monotonic()
    for key in KEYS:
        relative = Path(profile['video'][key])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('invalid relative model path')
        source = (source_root / relative).resolve(strict=True)
        copy_source = (copy_root / relative).resolve(strict=True)
        if not source.is_relative_to(source_root) or not copy_source.is_relative_to(copy_root):
            raise ValueError('model path escapes root')
        record = records[profile['video'][key]]
        before = source.stat()
        if (Path(record['local_path']).resolve() != source or record['size_bytes'] != before.st_size
                or len(record['sha256']) != 64):
            raise ValueError('registry does not match selected source')
        name = record['sha256'] + '.safetensors'
        destination = cache_root / name
        if destination.exists():
            raise FileExistsError(f'refusing to overwrite {destination}')
        temp_name = None
        try:
            digest = hashlib.sha256()
            with copy_source.open('rb') as src, tempfile.NamedTemporaryFile(dir=cache_root, prefix='.h3-copy-', delete=False) as out:
                temp_name = out.name
                while True:
                    chunk = src.read(8 * 1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if digest.hexdigest() != record['sha256'] or Path(temp_name).stat().st_size != before.st_size:
                raise ValueError(f'copy hash or size mismatch: {relative}')
            after = source.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError(f'source changed during copy: {relative}')
            # Hard-link publication is atomic and cannot overwrite an existing file.
            os.link(temp_name, destination)
            cache_stat = destination.stat()
            manifest['entries'][profile['video'][key]] = {
                'source_path': str(source), 'source_size': before.st_size,
                'source_mtime_ns': before.st_mtime_ns, 'sha256': digest.hexdigest(),
                'cache_file': name, 'cache_size': cache_stat.st_size,
                'cache_mtime_ns': cache_stat.st_mtime_ns,
            }
            print(f'verified {relative}: {before.st_size} bytes', flush=True)
        finally:
            if temp_name and Path(temp_name).exists():
                Path(temp_name).unlink()
    # Recheck all authoritative metadata immediately before publishing manifest.
    for record in manifest['entries'].values():
        stat = Path(record['source_path']).stat()
        if (stat.st_size, stat.st_mtime_ns) != (record['source_size'], record['source_mtime_ns']):
            raise ValueError('source changed before manifest publication')
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=cache_root, prefix='.h3-manifest-', delete=False) as out:
            temp_name = out.name
            json.dump(manifest, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.link(temp_name, manifest_path)
    finally:
        if temp_name and Path(temp_name).exists():
            Path(temp_name).unlink()
    print(f'published {len(manifest["entries"])} files in {time.monotonic() - started:.1f}s', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selection', default=PROJECT / 'config/model-selection.json')
    parser.add_argument('--registry', default=PROJECT / 'storage/models/registry.json')
    parser.add_argument('--copy-root', required=True)
    parser.add_argument('--cache-root', required=True)
    args = parser.parse_args()
    prepare(args.selection, args.registry, args.copy_root, args.cache_root)
