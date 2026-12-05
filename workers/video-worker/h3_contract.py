"""MiniMax H3 task and output checks independent of the inference engine."""
import hashlib
import json
import io
import re
import os
import subprocess
import stat
import uuid
from pathlib import Path


class VideoError(Exception):
    pass


def _is_link(path):
    try:
        details = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(details.st_mode) or bool(getattr(details, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400))



def positive_prompt(prompt):
    """H3 has no negative conditioning; explicit exclusion lists are review-only."""
    if not isinstance(prompt, str):
        raise VideoError('prompt must be a string')
    value = re.split(r'(?i)(?:\bavoid|negative\s*prompt|exclude)\s*[:：]', prompt, maxsplit=1)[0].strip()
    if not value:
        raise VideoError('positive prompt is empty')
    return value

def validate_task(task):
    try:
        project = str(uuid.UUID(task['projectId']))
        task_id = str(uuid.UUID(task['id']))
        attempt = task['attempt']
        p = task['parameters']
        if type(attempt) is not int or attempt < 1 or not isinstance(p, dict):
            raise ValueError('invalid attempt or parameters')
        prompt = p['prompt']
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 10000:
            raise ValueError('prompt must be 1–10000 characters')
        for name in ('width', 'height', 'frames', 'fps', 'steps', 'seed'):
            if type(p.get(name)) is not int:
                raise ValueError(name + ' must be an integer')
        if any(p[k] < 32 or p[k] > 1344 or p[k] % 32 for k in ('width', 'height')):
            raise ValueError('width and height must be multiples of 32 in 32–1344')
        if p['width'] * p['height'] > 768 * 1344:
            raise ValueError('canvas exceeds 768×1344 pixels')
        if p['fps'] != 24 or not 5 <= p['frames'] <= 2878 or p['frames'] % 17 != 5:
            raise ValueError('H3 requires 24 fps and 17k+5 frames (5–2878)')
        if not 1 <= p['steps'] <= 100 or not 0 <= p['seed'] < 2**64:
            raise ValueError('steps or seed out of range')
        # No task-supplied filesystem paths or unsupported conditioning are accepted.
        for field in ('firstFrameAssetId', 'lastFrameAssetId'):
            if field in p:
                if not isinstance(p[field], str) or str(uuid.UUID(p[field])) != p[field]:
                    raise ValueError(field + ' must be a canonical UUID')
        references = p.get('referenceImages', [])
        if not isinstance(references, list) or len(references) > 9:
            raise ValueError('referenceImages must contain at most 9 items')
        seen = set()
        for ref in references:
            if not isinstance(ref, dict) or set(ref) != {'assetId', 'sha256', 'role', 'label'}:
                raise ValueError('invalid reference image snapshot')
            asset = ref['assetId']
            if not isinstance(asset, str) or str(uuid.UUID(asset)) != asset or asset in seen:
                raise ValueError('reference asset ID must be unique canonical UUID')
            seen.add(asset)
            if not isinstance(ref['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', ref['sha256']):
                raise ValueError('invalid reference SHA-256')
            if ref['role'] not in ('character', 'scene', 'object') or not isinstance(ref['label'], str) or not ref['label'].strip() or len(ref['label']) > 80:
                raise ValueError('invalid reference role or label')
        if references and ('firstFrameAssetId' in p or 'lastFrameAssetId' in p):
            raise ValueError('hybrid reference and keyframe conditioning is not supported')
        if 'driveAudioAssetId' in p:
            drive = p['driveAudioAssetId']
            try:
                canonical = str(uuid.UUID(drive)) == drive if isinstance(drive, str) else False
            except (ValueError, TypeError, AttributeError):
                canonical = False
            if not canonical:
                raise ValueError('driveAudioAssetId must be a canonical UUID')
        unknown = set(p) - {'prompt', 'width', 'height', 'frames', 'fps', 'steps', 'seed', 'firstFrameAssetId', 'lastFrameAssetId', 'runtimeSnapshot', 'referenceImages', 'driveAudioAssetId'}
        if unknown:
            raise ValueError('unsupported video parameters: ' + ', '.join(sorted(unknown)))
        return project, task_id, attempt, dict(p)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise VideoError('invalid H3 task: ' + str(exc)) from exc


def verified_frame_images(task, storage_root):
    """Resolve only project-owned server-manifest PNG assets; return detached RGB PIL images."""
    from PIL import Image
    project, _, _, p = validate_task(task)
    fields = [name for name in ('firstFrameAssetId', 'lastFrameAssetId') if name in p]
    if not fields:
        return {}
    manifest = task.get('inputManifest')
    if not isinstance(manifest, dict) or manifest.get('projectId') != project or not isinstance(manifest.get('assets'), dict):
        raise VideoError('invalid project frame manifest')
    root = Path(storage_root).resolve(strict=True)
    result = {}
    for field in fields:
        item = manifest['assets'].get(p[field])
        if not isinstance(item, dict): raise VideoError('frame asset missing from manifest')
        key, digest, size = item.get('objectKey'), item.get('sha256'), item.get('sizeBytes')
        pattern = r'assets/' + re.escape(project) + r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[1-9][0-9]*\.png'
        if (not isinstance(key, str) or not re.fullmatch(pattern, key)
                or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or type(size) is not int or not 0 < size <= 100 * 1024 * 1024
                or item.get('mediaType') != 'image/png'):
            raise VideoError('invalid frame asset metadata')
        source = root
        for part in key.split('/'):
            source = source / part
            if _is_link(source): raise VideoError('link in frame asset path')
        try:
            if not source.resolve(strict=True).is_relative_to(root) or not source.is_file() or source.stat().st_size != size:
                raise VideoError('frame asset path or size mismatch')
            data = source.read_bytes()
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise VideoError('frame asset hash mismatch')
            with Image.open(io.BytesIO(data)) as image:
                if image.format != 'PNG' or image.width * image.height > 40000000:
                    raise VideoError('invalid PNG frame')
                image.load()
                result[field] = image.convert('RGB').copy()
        except (OSError, ValueError) as exc:
            raise VideoError('invalid PNG frame asset') from exc
    return result



def verified_reference_images(task, storage_root):
    """Resolve immutable project assets in Picture N order and verify bytes."""
    project, _, _, params = validate_task(task)
    refs = params.get('referenceImages', [])
    if not refs:
        return []
    manifest = task.get('inputManifest')
    if not isinstance(manifest, dict) or manifest.get('projectId') != project or not isinstance(manifest.get('assets'), dict):
        raise VideoError('invalid project reference manifest')
    root = Path(storage_root).resolve(strict=True)
    result = []
    from PIL import Image
    for index, ref in enumerate(refs, 1):
        item = manifest['assets'].get(ref['assetId'])
        if not isinstance(item, dict): raise VideoError('reference asset missing from manifest')
        key, digest, size = item.get('objectKey'), item.get('sha256'), item.get('sizeBytes')
        pattern = r'assets/' + re.escape(project) + r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[1-9][0-9]*\.png'
        if (not isinstance(key, str) or not re.fullmatch(pattern, key) or digest != ref['sha256']
                or type(size) is not int or not 0 < size <= 100 * 1024 * 1024 or item.get('mediaType') != 'image/png'):
            raise VideoError('invalid reference asset metadata')
        source = root
        for part in key.split('/'):
            source = source / part
            if _is_link(source): raise VideoError('link in reference asset path')
        try:
            if not source.resolve(strict=True).is_relative_to(root) or not source.is_file() or source.stat().st_size != size:
                raise VideoError('reference asset path or size mismatch')
            data = source.read_bytes()
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise VideoError('reference asset hash mismatch')
            with Image.open(io.BytesIO(data)) as image:
                if image.format != 'PNG' or image.width * image.height > 40000000:
                    raise VideoError('invalid reference PNG')
                image.load()
                result.append((dict(ref, pictureOrdinal=index), image.convert('RGB').copy()))
        except (OSError, ValueError) as exc:
            raise VideoError('invalid reference PNG asset') from exc
    return result

def verified_drive_audio(task, storage_root):
    """Resolve the project-owned 32 kHz stereo PCM WAV used as the locked audio source."""
    project, _, _, params = validate_task(task)
    asset = params.get('driveAudioAssetId')
    if not asset:
        return None
    manifest = task.get('inputManifest')
    if not isinstance(manifest, dict) or manifest.get('projectId') != project or not isinstance(manifest.get('assets'), dict):
        raise VideoError('invalid project drive audio manifest')
    item = manifest['assets'].get(asset)
    if not isinstance(item, dict): raise VideoError('drive audio asset missing from manifest')
    key, digest, size = item.get('objectKey'), item.get('sha256'), item.get('sizeBytes')
    pattern = r'assets/' + re.escape(project) + r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[1-9][0-9]*\.wav'
    if (not isinstance(key, str) or not re.fullmatch(pattern, key)
            or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or type(size) is not int or not 0 < size <= 100 * 1024 * 1024
            or item.get('mediaType') != 'audio/wav'):
        raise VideoError('invalid drive audio asset metadata')
    root = Path(storage_root).resolve(strict=True)
    source = root
    for part in key.split('/'):
        source = source / part
        if _is_link(source): raise VideoError('link in drive audio asset path')
    try:
        if not source.resolve(strict=True).is_relative_to(root) or not source.is_file() or source.stat().st_size != size:
            raise VideoError('drive audio asset path or size mismatch')
        data = source.read_bytes()
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise VideoError('drive audio asset hash mismatch')
        if not data[:4] == b'RIFF' or data[8:12] != b'WAVE':
            raise VideoError('drive audio must be a RIFF WAVE file')
    except (OSError, ValueError) as exc:
        raise VideoError('invalid drive audio asset') from exc
    return source.resolve(strict=True)


def verify_and_publish(source, task, config):
    """Decode and inspect both streams before atomically publishing a new attempt."""
    project, task_id, attempt, p = validate_task(task)
    root = Path(config['storage_root']).resolve(strict=True)
    ffprobe = str(Path(config['ffprobe']).resolve(strict=True))
    ffmpeg = str(Path(config['ffmpeg']).resolve(strict=True))
    # Engine output is accepted only from its own attempt's private staging folder.
    staging = root / '.video-staging' / project / task_id / str(attempt)
    candidate = Path(source).absolute()
    try:
        relative = candidate.relative_to(staging)
        if len(relative.parts) != 1 or candidate.suffix.lower() != '.mp4':
            raise ValueError('expected one staged MP4 file')
        current = root
        for part in ('.video-staging', project, task_id, str(attempt), relative.name):
            current = current / part
            if _is_link(current):
                raise ValueError('link in staging path')
        source = candidate.resolve(strict=True)
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError('staging path escapes storage root')
    except (ValueError, OSError) as exc:
        raise VideoError('invalid staged output: ' + str(exc)) from exc
    probe = subprocess.run([ffprobe, '-v', 'error', '-count_frames', '-show_streams',
                            '-show_format', '-of', 'json', str(source)],
                           capture_output=True, timeout=120, check=True)
    info = json.loads(probe.stdout)
    videos = [s for s in info['streams'] if s.get('codec_type') == 'video']
    audios = [s for s in info['streams'] if s.get('codec_type') == 'audio']
    if len(videos) != 1 or len(audios) != 1:
        raise VideoError('H3 output must contain exactly one video and one audio stream')
    v, a = videos[0], audios[0]
    duration = float(info['format']['duration'])
    if ('mp4' not in info['format'].get('format_name', '').split(',')
            or v.get('avg_frame_rate') != '24/1'
            or abs(float(a.get('duration', 0)) - p['frames'] / 24) > 0.15
            or v.get('width') != p['width'] or v.get('height') != p['height']
            or int(v.get('nb_read_frames', 0)) != p['frames']
            or abs(duration - p['frames'] / 24) > 0.1
            or int(a.get('sample_rate', 0)) <= 0 or int(a.get('channels', 0)) <= 0):
        raise VideoError('H3 output does not match the requested video and audio geometry')
    subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(source), '-map', '0:v:0',
                    '-map', '0:a:0', '-f', 'null', '-'], capture_output=True, timeout=300, check=True)
    if not source.stat().st_size:
        raise VideoError('empty output')
    with source.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    directory = root
    for part in ('videos', project, task_id):
        directory = directory / part
        if _is_link(directory):
            raise VideoError('symlink in output path')
        directory.mkdir(exist_ok=True)
        if not directory.resolve(strict=True).is_relative_to(root):
            raise VideoError('output path escapes storage root')
    target = directory / (str(attempt) + '.mp4')
    # Hard link is atomic and refuses overwrite; caller creates source on same volume.
    os.link(source, target)
    return {'objectKey': target.relative_to(root).as_posix(), 'sha256': digest,
            'sizeBytes': target.stat().st_size, 'mediaType': 'video/mp4',
            'durationMs': round(duration * 1000), 'width': p['width'], 'height': p['height']}

