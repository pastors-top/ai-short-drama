"""Controlled, offline FFmpeg executor. This is not a task-queue consumer."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path, PurePosixPath


class RenderError(Exception):
    def __init__(self, message, report):
        super().__init__(message)
        self.report = report


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def uid(value):
    return str(uuid.UUID(str(value)))


def integer(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError('invalid ' + name)
    return value


def render(snapshot, manifest, source_root, output_root, ffmpeg, timeout=300):
    """Render a frozen snapshot. manifest is a separately trusted authorization result.

    Returns metadata and a path to a complete file; caller must read/upload it. Raises
    RenderError with a report on every failure. Caller persists report independently.
    """
    report = {'status': 'FAILED', 'snapshot': snapshot, 'command': None,
              'ffmpeg_version': None, 'stderr': '', 'sha256': None, 'manifest': manifest}
    output = None
    try:
        if not isinstance(snapshot, dict) or not isinstance(manifest, dict):
            raise ValueError('snapshot and manifest must be objects')
        project, version = uid(snapshot['project_id']), uid(snapshot['timeline_version_id'])
        if project != uid(manifest['project_id']) or version != uid(manifest['timeline_version_id']):
            raise ValueError('manifest binding mismatch')
        if set(snapshot) != {'project_id', 'timeline_version_id', 'clips', 'width', 'height', 'fps', 'sample_rate'}:
            raise ValueError('unsupported snapshot fields')
        w = integer(snapshot['width'], 16, 1920, 'width')
        h = integer(snapshot['height'], 16, 1080, 'height')
        if w % 2 or h % 2:
            raise ValueError('width and height must be even')
        fps = integer(snapshot['fps'], 1, 60, 'fps')
        rate = integer(snapshot['sample_rate'], 8000, 48000, 'sample_rate')
        clips = snapshot['clips']
        if not isinstance(clips, list) or not 1 <= len(clips) <= 100:
            raise ValueError('invalid clips')
        assets = manifest['assets']
        if not isinstance(assets, dict):
            raise ValueError('invalid asset manifest')
        root = Path(source_root).resolve(strict=True)
        dest = Path(output_root).resolve(strict=True)
        binary = Path(ffmpeg).resolve(strict=True)
        if not binary.is_file():
            raise ValueError('ffmpeg is not a file')
        version_result = subprocess.run([str(binary), '-version'], capture_output=True, text=True, timeout=10, check=True)
        report['ffmpeg_version'] = version_result.stdout.splitlines()[0]
        prepared = []
        with tempfile.TemporaryDirectory(prefix='media-', dir=dest) as tmp:
            stage = Path(tmp)
            for i, clip in enumerate(clips):
                if not isinstance(clip, dict) or set(clip) != {'asset_id', 'kind', 'source_in_ms', 'source_out_ms', 'timeline_start_ms'}:
                    raise ValueError('unsupported clip fields')
                asset_id = uid(clip['asset_id'])
                kind = clip['kind']
                if kind not in ('VIDEO', 'AUDIO'):
                    raise ValueError('unsupported track type')
                start = integer(clip['source_in_ms'], 0, 86400000, 'source_in_ms')
                end = integer(clip['source_out_ms'], 1, 86400000, 'source_out_ms')
                at = integer(clip['timeline_start_ms'], 0, 86400000, 'timeline_start_ms')
                if end <= start:
                    raise ValueError('empty source interval')
                item = assets[asset_id]
                key, expected = item['key'], item['sha256']
                if not isinstance(key, str) or '\\' in key or ':' in key or not key or key.startswith('/'):
                    raise ValueError('invalid object key')
                parts = PurePosixPath(key).parts
                if not parts or any(p in ('.', '..') for p in key.split('/')):
                    raise ValueError('invalid object key')
                path = root.joinpath(*parts)
                # Reject symlinks, including links to paths inside the root.
                current = root
                for part in parts:
                    current = current / part
                    if current.is_symlink():
                        raise ValueError('symlink is forbidden')
                path = path.resolve(strict=True)
                if not path.is_relative_to(root) or not path.is_file():
                    raise ValueError('object outside asset root')
                suffix = path.suffix.lower()
                if suffix not in ('.mp4', '.mov', '.mkv', '.wav', '.mp3', '.m4a'):
                    raise ValueError('unsupported media format')
                if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
                    raise ValueError('invalid sha256')
                staged = stage / (str(i) + suffix)
                shutil.copyfile(path, staged)
                if digest(staged) != expected:
                    raise ValueError('asset digest mismatch')
                prepared.append((kind, start, end, at, staged))
            videos = sorted((c for c in prepared if c[0] == 'VIDEO'), key=lambda c: c[3])
            audios = [c for c in prepared if c[0] == 'AUDIO']
            if not videos or len(audios) > 1:
                raise ValueError('requires video and at most one audio clip')
            duration = 0
            for _, start, end, at, _ in videos:
                if at != duration:
                    raise ValueError('video clips must be contiguous without overlap')
                duration += end - start
            if duration > 3600000:
                raise ValueError('duration exceeds limit')
            if audios and (audios[0][3] != 0 or audios[0][2] - audios[0][1] != duration):
                raise ValueError('audio must cover the video duration exactly')
            args = [str(binary), '-hide_banner', '-nostdin', '-y']
            for _, _, _, _, path in videos + audios:
                args += ['-protocol_whitelist', 'file,pipe', '-i', str(path)]
            if not audios:
                args += ['-f', 'lavfi', '-i', 'anullsrc=r=%d:cl=stereo' % rate]
            filters = []
            for i, (_, start, end, _, _) in enumerate(videos):
                filters.append('[%d:v:0]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,fps=%d,setsar=1,format=yuv420p[v%d]' % (i, start / 1000, end / 1000, w, h, w, h, fps, i))
            filters.append(''.join('[v%d]' % i for i in range(len(videos))) + 'concat=n=%d:v=1:a=0[vout]' % len(videos))
            audio_index = len(videos)
            audio_start = audios[0][1] if audios else 0
            filters.append('[%d:a:0]atrim=start=%.3f:duration=%.3f,asetpts=PTS-STARTPTS,aresample=%d[aout]' % (audio_index, audio_start / 1000, duration / 1000, rate))
            temp_output = stage / 'result.mp4'
            args += ['-filter_complex', ';'.join(filters), '-map', '[vout]', '-map', '[aout]', '-c:v', 'libx264', '-b:v', '2500k', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', str(rate), '-movflags', '+faststart', str(temp_output)]
            report['command'] = args
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
            report['stderr'] = result.stderr[-65536:]
            if result.returncode != 0:
                raise ValueError('ffmpeg exited with code %d' % result.returncode)
            if not temp_output.is_file() or temp_output.stat().st_size == 0:
                raise ValueError('ffmpeg produced no output')
            report['sha256'] = digest(temp_output)
            report['size_bytes'] = temp_output.stat().st_size
            output = dest / (str(uuid.uuid4()) + '.mp4')
            os.replace(temp_output, output)
            report['status'] = 'SUCCEEDED'
            report['output_path'] = str(output)
            return report
    except Exception as exc:
        report['error'] = '%s: %s' % (type(exc).__name__, str(exc))
        if isinstance(exc, subprocess.TimeoutExpired):
            report['stderr'] = str(exc.stderr or '')[-65536:]
        raise RenderError(report['error'], report) from exc

