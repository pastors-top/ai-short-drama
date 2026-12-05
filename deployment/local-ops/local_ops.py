#!/usr/bin/env python3
"""Explicit PostgreSQL and local-file backup/isolated restore. No destructive operations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def run(args, env=None):
    subprocess.run(args, check=True, env=env)


def absolute(path):
    return Path(path).expanduser().resolve()


def nonoverlap(a, b):
    if a == b or a in b.parents or b in a.parents:
        raise ValueError('paths must not overlap')


def storage_files(root):
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise ValueError('symbolic links are not supported')
        if not (p.is_dir() or p.is_file()):
            raise ValueError('special files are not supported')
        if p.is_file():
            yield p


def backup(args):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,62}', args.database):
        raise ValueError('database must be a plain database name; configure connection via PG environment')
    source, dest = absolute(args.storage), absolute(args.output)
    if not source.is_dir():
        raise ValueError('storage must be an existing directory')
    nonoverlap(source, dest)
    files = list(storage_files(source))
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        run(['pg_dump', '--format=custom', '--no-owner', '--no-privileges', '--file', str(dest / 'database.dump'), '--dbname', args.database])
        with tarfile.open(dest / 'storage.tar', 'w') as tar:
            for p in files:
                tar.add(p, arcname=p.relative_to(source).as_posix(), recursive=False)
        manifest = {'version': 1, 'files': {name: digest(dest / name) for name in ('database.dump', 'storage.tar')}}
        (dest / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        for p in dest.iterdir():
            p.chmod(0o600)
    except BaseException:
        # Keep incomplete data for investigation; never remove user files.
        raise


def validate(backup_dir):
    manifest = json.loads((backup_dir / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1 or set(manifest.get('files', {})) != {'database.dump', 'storage.tar'}:
        raise ValueError('invalid manifest')
    for name, expected in manifest['files'].items():
        p = backup_dir / name
        if p.is_symlink() or not p.is_file() or digest(p) != expected:
            raise ValueError('backup hash mismatch: ' + name)
    with tarfile.open(backup_dir / 'storage.tar', 'r') as tar:
        seen = set()
        for item in tar:
            p = Path(item.name)
            if p.is_absolute() or '..' in p.parts or '\\' in item.name or not item.isfile() or item.name in seen:
                raise ValueError('unsafe archive member')
            seen.add(item.name)
    return manifest


def restore(args):
    backup_dir, dest = absolute(args.backup), absolute(args.storage)
    nonoverlap(backup_dir, dest)
    if dest.exists():
        raise ValueError('restore storage target already exists')
    if not args.target_db.startswith('m9_restore_') or not args.target_db[11:].isalnum() or len(args.target_db) > 63:
        raise ValueError('target database must be a new m9_restore_<alphanumeric> name')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,62}', args.maintenance_db):
        raise ValueError('maintenance database must be a plain name; configure connection via PG environment')
    validate(backup_dir)
    # createdb fails if the name exists, and no --clean/--create is passed to pg_restore.
    run(['createdb', '--maintenance-db', args.maintenance_db, args.target_db])
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    with tarfile.open(backup_dir / 'storage.tar', 'r') as tar:
        for item in tar:
            target = dest.joinpath(*Path(item.name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(item) as src, target.open('xb') as out:
                shutil.copyfileobj(src, out)
            target.chmod(0o600)
    run(['pg_restore', '--exit-on-error', '--no-owner', '--no-privileges', '--dbname', args.target_db, str(backup_dir / 'database.dump')])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('backup'); b.add_argument('--database', required=True); b.add_argument('--storage', required=True); b.add_argument('--output', required=True); b.set_defaults(func=backup)
    v = sub.add_parser('verify'); v.add_argument('--backup', required=True); v.set_defaults(func=lambda a: validate(absolute(a.backup)))
    r = sub.add_parser('restore'); r.add_argument('--backup', required=True); r.add_argument('--storage', required=True); r.add_argument('--maintenance-db', required=True); r.add_argument('--target-db', required=True); r.set_defaults(func=restore)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print('local-ops failed: ' + str(exc), file=sys.stderr)
        return 1
    print(args.command + ' completed')
    return 0

if __name__ == '__main__':
    sys.exit(main())
