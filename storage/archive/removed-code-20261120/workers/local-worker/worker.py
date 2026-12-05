import hashlib
import copy
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import threading
import ctypes
from ctypes import wintypes
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


class WorkerError(Exception):
    pass


def local_url(value):
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme != 'http' or parsed.hostname not in ('localhost', '127.0.0.1', '::1') or parsed.username or parsed.password:
        raise WorkerError('Ollama URL must use HTTP on loopback')
    return value.rstrip('/')


def post(url, body, timeout, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(url, json.dumps(body, ensure_ascii=False).encode('utf-8'), headers, method='POST')
    # Do not leak credentials or story content through redirects.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        data = response.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise WorkerError('response exceeds size limit')
        return None if response.status == 204 else json.loads(data)


def outline(params, config):
    story = params.get('story')
    if not isinstance(story, str) or not story.strip():
        raise WorkerError('story is required')
    model = params.get('model') or config['ollama_model']
    prompt = ('请根据以下中文故事写故事大纲。只返回 JSON 对象，格式为 '
              '{"title":"标题","chapters":[{"title":"章节标题","summary":"章节概要"}]}。\n故事：\n' + story)
    response = post(local_url(config['ollama_url']) + '/api/generate',
                    {'model': model, 'prompt': prompt, 'stream': False, 'format': 'json'}, config['timeout'])
    try:
        value = json.loads(response['response'])
        if not isinstance(value['title'], str) or not value['title'].strip() or not isinstance(value['chapters'], list) or not value['chapters']:
            raise ValueError('empty title or chapters')
        for chapter in value['chapters']:
            if not isinstance(chapter['title'], str) or not chapter['title'].strip() or not isinstance(chapter['summary'], str) or not chapter['summary'].strip():
                raise ValueError('empty chapter')
    except (KeyError, TypeError, ValueError) as exc:
        raise WorkerError('Ollama returned invalid outline JSON') from exc
    return {'outline': value}


# Only explicitly verified model identities belong in this mapping.
# No local image family is enabled, so no style can bind to an image model.
VISUAL_STYLE_MODELS = {}
VISUAL_STYLE_PROMPTS = {
    'cinematic_realism': ('Chinese historical costume, cinematic realism, natural light, realistic skin', 'multiple people, school uniform, sailor collar, modern clothing, kimono, yukata, torii, Japanese anime, manga, cartoon, 3d render, illustration, plastic skin'),
    'chinese_3d': ('stylized 3D Chinese animation, realistic anatomy, detailed cloth and skin, cinematic lighting', 'photograph, live action, flat illustration, anime, manga, kimono'),
    'chinese_2d': ('Chinese historical costume, Chinese 2d animation, traditional Chinese illustration', 'Japanese anime, manga, Japanese clothing, kimono, photograph, 3d render'),
    'chinese_ancient_donghua': ('Chinese historical costume, Chinese 2d animation, traditional Chinese illustration, painterly texture', 'multiple people, school uniform, sailor collar, modern clothing, kimono, yukata, Japanese clothing, photograph, 3d render'),
}

# Operator-owned presets contain only paths bundled with the worker. Tasks choose
# a preset identifier, never a model or filesystem path.
IMAGE_CONDITIONING_PRESETS = {
    'young_taoist_v1': [('openpose', 'pose.png', 0.9), ('canny', 'robe-canny.png', 0.65)],
    'young_taoist_v2': [('openpose', 'pose.png', 0.9), ('canny', 'robe-canny.png', 0.65)],
}


def image_conditioning(params, config):
    preset = params.get('conditioningPreset')
    if preset is None:
        return [], None
    if not isinstance(preset, str) or preset not in IMAGE_CONDITIONING_PRESETS:
        raise WorkerError('unknown image conditioning preset')
    folder = Path(__file__).with_name('conditioning') / {'young_taoist_v1': 'young-taoist-v1', 'young_taoist_v2': 'young-taoist-v2'}[preset]
    controls, metadata = [], []
    for name, filename, scale in IMAGE_CONDITIONING_PRESETS[preset]:
        model = config.get('image_controlnets', {}).get(name)
        image = folder / filename
        if not model or not Path(model).is_file() or not image.is_file():
            raise WorkerError('conditioning preset is unavailable')
        from PIL import Image
        with Image.open(image) as checked:
            if checked.format != 'PNG' or checked.size != (512, 512):
                raise WorkerError('invalid conditioning image')
        def digest(path):
            h = hashlib.sha256()
            with Path(path).open('rb') as stream:
                for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
                    h.update(block)
            return h.hexdigest()
        controls.append({'model': model, 'image': str(image), 'scale': scale})
        metadata.append({'type': name, 'modelSha256': digest(model),
                         'conditioningSha256': digest(image), 'scale': scale})
    return controls, {'preset': preset, 'controls': metadata}


def available_visual_styles(config):
    model = config.get('image_model')
    if not model or not Path(model).is_file() or not Path(config.get('tokenizer', '')).is_dir():
        return []
    stat = Path(model).stat()
    if (stat.st_size, stat.st_mtime_ns) != config.get('image_model_stat'):
        return []
    return [{'styleId': style, 'imageModel': model_id}
            for style, model_id in VISUAL_STYLE_MODELS.items()
            if config.get('image_model_id') == model_id]


def resolve_visual_style(params, config, require_image_available=False):
    snapshot = params.get('visualStyle')
    if not isinstance(snapshot, dict):
        raise WorkerError('visual style snapshot is required')
    style, model_id = snapshot.get('styleId'), snapshot.get('imageModel')
    version = snapshot.get('version')
    if type(version) is not int or version < 1 or not isinstance(style, str):
        raise WorkerError('unsupported visual style snapshot')
    custom = snapshot.get('customStyle')
    if style == 'custom':
        if not isinstance(custom, dict):
            raise WorkerError('customStyle is required')
        base = custom.get('baseStyleId')
        if not isinstance(base, str) or base not in VISUAL_STYLE_PROMPTS:
            raise WorkerError('unsupported custom base style')
        for key, limit, required in (('name', 80, True), ('prompt', 2000, True), ('negativePrompt', 1000, False)):
            value = custom.get(key)
            if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
                raise WorkerError('invalid customStyle ' + key)
    else:
        base = style
        if base not in VISUAL_STYLE_PROMPTS or custom is not None:
            raise WorkerError('unsupported visual style snapshot')
    # Video conditioning only needs the style words, so an absent image model is not
    # an error there; image requests stay fail-closed on the operator model identity.
    if require_image_available:
        if not isinstance(model_id, str) or model_id != VISUAL_STYLE_MODELS.get(base):
            raise WorkerError('visual style and image model are not compatible')
        if not any(item['styleId'] == base and item['imageModel'] == model_id
                   for item in available_visual_styles(config)):
            raise WorkerError('visual style and image model are not available on this worker')
    elif model_id is not None and (not isinstance(model_id, str) or (model_id in VISUAL_STYLE_MODELS.values()
                                   and model_id != VISUAL_STYLE_MODELS.get(base))):
        raise WorkerError('visual style and image model are not compatible')
    positive, negative = VISUAL_STYLE_PROMPTS[base]
    prompt = params.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise WorkerError('prompt is required')
    user_negative = params.get('negativePrompt', '')
    if not isinstance(user_negative, str):
        raise WorkerError('negativePrompt must be a string')
    custom_positive = custom['prompt'].strip() if style == 'custom' else ''
    custom_negative = custom['negativePrompt'].strip() if style == 'custom' else ''
    return (', '.join(x for x in (positive, custom_positive, prompt.strip()) if x),
            ', '.join(x for x in (negative, custom_negative, user_negative.strip()) if x))


def style_image_request(params, config):
    return resolve_visual_style(params, config, require_image_available=True)


def image(task, config):
    params = task['parameters']
    prompt, negative_prompt = style_image_request(params, config)
    # Media weights are selected by the operator profile, not task payloads.
    model = config['image_model']
    if not model or not (Path(model).is_dir() or (Path(model).is_file() and Path(model).suffix.lower() == '.safetensors')):
        raise WorkerError('image model must be a local diffusers directory or safetensors checkpoint')
    seed = params.get('seed')
    if seed is None:
        seed = int.from_bytes(os.urandom(4), 'big')
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise WorkerError('seed must be an integer between 0 and 4294967295')
    # UUID-only path components prevent traversal and accidental overwrite across attempts.
    project = str(uuid.UUID(str(task['projectId'])))
    task_id = str(uuid.UUID(str(task['id'])))
    attempt = task['attempt']
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise WorkerError('invalid attempt')
    root = Path(config['storage_root']).resolve()
    directory = root / 'assets' / project / task_id
    directory.mkdir(parents=True, exist_ok=True)
    if not directory.resolve().is_relative_to(root):
        raise WorkerError('storage path escapes root')
    target = directory / f'{attempt}.png'
    if target.is_symlink() or target.exists():
        raise WorkerError('attempt output already exists; refusing overwrite')
    fd, temp = tempfile.mkstemp(prefix='.generation-', suffix='.png', dir=directory)
    os.close(fd)
    try:
        payload = json.dumps({'model': model, 'prompt': prompt, 'negativePrompt': negative_prompt, 'seed': seed, 'device': config['device'], 'output': temp, 'tokenizer': config.get('tokenizer', ''), 'steps': config.get('steps', 20), 'size': config.get('image_size', 512), 'scheduler': 'dpmpp_2m_karras', 'guidanceScale': 7.0, 'vae': config.get('image_vae')})
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('render_image.py'))], input=payload, text=True,
                                encoding='utf-8', errors='replace', capture_output=True, timeout=config['timeout'])
        if result.returncode:
            raise WorkerError('image inference failed: ' + result.stderr.strip()[-1500:])
        data = Path(temp).read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) < 32:
            raise WorkerError('image inference did not produce a PNG')
        # Publish the complete file without replacing an existing attempt.
        os.link(temp, target)
        persisted = target.read_bytes()
        if len(persisted) != len(data) or hashlib.sha256(persisted).digest() != hashlib.sha256(data).digest():
            target.unlink(missing_ok=True)
            raise WorkerError('stored image failed verification')
        log_path = directory / f'{attempt}.inference.log'
        log_text = ('stdout:\n' + result.stdout + '\nstderr:\n' + result.stderr)[-16384:]
        try:
            with log_path.open('x', encoding='utf-8') as log:
                log.write(log_text)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {'objectKey': target.relative_to(root).as_posix(), 'sha256': hashlib.sha256(persisted).hexdigest(),
                'sizeBytes': len(persisted), 'mediaType': 'image/png', 'modelVersion': model,
                'imageModel': params['visualStyle']['imageModel'],
                'parameters': {'imageVaeSha256': config.get('image_vae_sha256'), 'prompt': params['prompt'], 'effectivePrompt': prompt, 'negativePrompt': negative_prompt, 'effectiveNegativePrompt': negative_prompt, 'visualStyle': copy.deepcopy(params['visualStyle']), 'seed': seed, 'steps': config.get('steps', 20), 'size': config.get('image_size', 512), 'scheduler': 'dpmpp_2m_karras', 'guidanceScale': 7.0, 'inferenceLog': log_path.relative_to(root).as_posix(), 'inferenceLogSha256': hashlib.sha256(log_text.encode('utf-8')).hexdigest()}}
    finally:
        Path(temp).unlink(missing_ok=True)


def render_export(task, config):
    import importlib.util
    spec = importlib.util.spec_from_file_location('ffmpeg_runner', Path(__file__).resolve().parents[1] / 'media-worker' / 'ffmpeg_runner.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    params = task['parameters']
    project = str(uuid.UUID(str(task['projectId'])))
    task_id = str(uuid.UUID(str(task['id'])))
    attempt = task['attempt']
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise WorkerError('invalid attempt')
    if params['snapshot']['project_id'] != project or params['manifest']['project_id'] != project:
        raise WorkerError('project mismatch')
    root = Path(config['storage_root']).resolve(strict=True)
    dest = root / 'renders' / project / task_id
    dest.mkdir(parents=True, exist_ok=True)
    if not dest.resolve().is_relative_to(root) or any(p.is_symlink() for p in (root / 'renders', root / 'renders' / project, dest)):
        raise WorkerError('invalid render destination')
    target = dest / f'{attempt}.mp4'
    if target.exists() or target.is_symlink():
        raise WorkerError('attempt output already exists')
    report = runner.render(params['snapshot'], params['manifest'], root, dest, config['ffmpeg'], timeout=config['timeout'])
    temp = Path(report['output_path'])
    try:
        os.link(temp, target)
        data = target.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha != report['sha256'] or len(data) != report['size_bytes']:
            target.unlink(missing_ok=True)
            raise WorkerError('render output verification failed')
        return {'objectKey': target.relative_to(root).as_posix(), 'sha256': sha, 'sizeBytes': len(data), 'mediaType': 'video/mp4', 'ffmpegVersion': report['ffmpeg_version']}
    finally:
        temp.unlink(missing_ok=True)



def audio_runtime():
    import importlib.util
    spec = importlib.util.spec_from_file_location('audio_runtime', Path(__file__).resolve().parents[1] / 'audio-worker' / 'audio_runtime.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tts_ready(config):
    """TTS 可用当且仅当 model-selection 的 tts 段三项路径都配置齐全。"""
    tts_cfg = config.get('tts') or {}
    for key in ('python', 'runner', 'weights'):
        if not tts_cfg.get(key):
            return False
    return True


def audio_task(task, config):
    runtime = audio_runtime()
    project, task_id = str(uuid.UUID(str(task['projectId']))), str(uuid.UUID(str(task['id'])))
    attempt = task['attempt']
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise WorkerError('invalid attempt')
    root = Path(config['storage_root']).resolve(strict=True)
    dest = root / 'audio' / project / task_id
    dest.mkdir(parents=True, exist_ok=True)
    if not dest.resolve().is_relative_to(root) or any(p.is_symlink() for p in (root / 'audio', root / 'audio' / project, dest)):
        raise WorkerError('invalid audio destination')
    params = task['parameters']
    cfg = {k: config[k] for k in ('tts', 'model_root') if k in config}
    cfg['ffmpeg'] = config.get('audio_ffmpeg') or config['ffmpeg']
    cfg['timeout'] = config['timeout']
    if task['type'] in ('AUDIO_TTS', 'PRODUCTION_AUDIO'):
        target = dest / f'{attempt}.wav'
        if target.exists() or target.is_symlink(): raise WorkerError('attempt output already exists')
        report = runtime.tts({'project_id': project, 'voice_id': params['voiceId'], 'text': params['text']}, cfg, dest)
        temp = Path(report['output_path'])
        try:
            os.link(temp, target)
            info = runtime.wav_info(target)
            digest = runtime.sha256(target)
            if digest != report['sha256'] or target.stat().st_size != report['size_bytes'] or info != report['audio']:
                target.unlink(missing_ok=True)
                raise WorkerError('stored audio failed verification')
            return {'objectKey': target.relative_to(root).as_posix(), 'sha256': digest, 'sizeBytes': target.stat().st_size, 'mediaType': 'audio/wav', 'engine': report['engine'], 'voiceId': report['voice_id'], 'durationMs': info['duration_ms'], 'sampleRate': info['sample_rate'], 'channels': info['channels']}
        finally:
            temp.unlink(missing_ok=True)
    if params['manifest']['project_id'] != project: raise WorkerError('project mismatch')
    report = runtime.asr({'project_id': project, 'asset_id': params['assetId'], 'language': 'zh-CN'}, params['manifest'], cfg, root, dest)
    return {'assetId': params['assetId'], 'inputSha256': report['input_sha256'], 'engine': report['engine'], 'recognizerId': report['recognizer_id'], 'durationMs': report['audio']['duration_ms'], 'segments': report['segments']}


def frame_extract(task, config):
    project = str(uuid.UUID(str(task['projectId'])))
    task_id = str(uuid.UUID(str(task['id'])))
    attempt = task['attempt']
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise WorkerError('invalid attempt')
    params = task.get('parameters') or {}
    if params.get('position') != 'LAST':
        raise WorkerError('only LAST frame extraction is supported')
    try:
        source = str(uuid.UUID(str(params.get('sourceAssetId'))))
    except (ValueError, TypeError, AttributeError):
        raise WorkerError('invalid sourceAssetId')
    manifest = task.get('inputManifest')
    if not isinstance(manifest, dict) or manifest.get('projectId') != project or not isinstance(manifest.get('assets'), dict):
        raise WorkerError('invalid frame source manifest')
    assets = manifest['assets']
    item = assets.get(source)
    if not isinstance(item, dict):
        raise WorkerError('frame source missing from manifest')
    key = item.get('objectKey')
    size = item.get('sizeBytes')
    if (not isinstance(key, str) or not re.fullmatch(r'videos/' + re.escape(project) + r'/[0-9a-f-]{36}/[1-9][0-9]*\.mp4', key)
            or item.get('mediaType') != 'video/mp4' or not isinstance(item.get('sha256'), str)
            or not re.fullmatch(r'[0-9a-f]{64}', item['sha256'])
            or isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= 200 * 1024 * 1024):
        raise WorkerError('invalid frame source metadata')
    root = Path(config['storage_root']).resolve(strict=True)
    source_path = root
    for part in key.split('/'):
        source_path = source_path / part
        if source_path.is_symlink():
            raise WorkerError('link in frame source path')
    if (not source_path.resolve().is_relative_to(root) or not source_path.is_file()
            or source_path.stat().st_size != size):
        raise WorkerError('frame source missing or corrupted')
    with source_path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
            raise WorkerError('frame source missing or corrupted')
    directory = root / 'assets' / project / task_id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f'{attempt}.png'
    if target.exists() or target.is_symlink():
        raise WorkerError('attempt output already exists; refusing overwrite')
    temp = directory / f'.{attempt}.tmp.png'
    process = subprocess.run([config['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                              '-sseof', '-0.10', '-i', str(source_path), '-frames:v', '1', '-update', '1', str(temp)],
                             capture_output=True, timeout=60)
    if process.returncode:
        raise WorkerError('frame extraction failed：' + process.stderr.decode('utf-8', errors='replace')[-800:])
    try:
        from PIL import Image
        with Image.open(temp) as frame:
            if frame.format != 'PNG':
                raise WorkerError('invalid extracted frame')
            frame.load()
            width, height = frame.size
        try:
            os.link(temp, target)
        except FileExistsError:
            raise WorkerError('attempt output already exists; refusing overwrite')
    finally:
        temp.unlink(missing_ok=True)
    published = target.read_bytes()
    return {'objectKey': target.relative_to(root).as_posix(), 'sha256': hashlib.sha256(published).hexdigest(),
            'sizeBytes': len(published), 'mediaType': 'image/png', 'width': width, 'height': height,
            'modelVersion': 'ffmpeg-frame-extract',
            'parameters': {'sourceAssetId': source, 'position': 'LAST'}}


def video_task(task, config, cancelled=lambda: False):
    if config.get('video_family') != 'minimax_h3' or config.get('video_runtime') != 'native_h3' or config.get('video_runtime_status') != 'NATIVE_READY':
        raise WorkerError('MiniMax H3 独立原生执行器尚未完成验证；不回退旧模型')
    limits = config.get('video_limits', {'max_frames': 124, 'max_pixels': 193536, 'max_pixel_frames': 19329024})
    p = task.get('parameters', {})
    if (type(p.get('frames')) is int and p['frames'] > limits['max_frames']
            or all(type(p.get(k)) is int for k in ('width', 'height', 'frames'))
            and (p['width'] * p['height'] > limits['max_pixels']
                 or p['width'] * p['height'] * p['frames'] > limits.get('max_pixel_frames', 19329024))):
        raise WorkerError('任务超过本工作节点的生成规格，请缩短片段或降低原生尺寸；长视频可分镜制作后合成')
    snapshot = p.get('visualStyle')
    if not isinstance(snapshot, dict):
        raise WorkerError('supported visual style snapshot is required')
    if not isinstance(p.get('prompt'), str) or not p['prompt'].strip():
        raise WorkerError('prompt is required')
    if snapshot.get('videoModel') != 'minimax_h3_fl2va_native':
        raise WorkerError('视频模型标识与 FL2VA 执行器不匹配')
    # The native runtime receives supplied frame assets directly; no frame is generated here.
    # H3 is positive-only: do not feed exclusion-list nouns as positive tokens.
    positive = re.split(r'(?i)(?:\bavoid|negative\s*prompt|exclude)\s*[:：]', p['prompt'], maxsplit=1)[0].strip()
    if not positive:
        raise WorkerError('positive video prompt is required')
    effective_prompt, effective_negative = resolve_visual_style(dict(p, prompt=positive), config)
    styled_params = dict(p, prompt=effective_prompt)
    styled_params.pop('visualStyle', None)
    styled_params.pop('negativePrompt', None)
    styled_params.pop('referenceSources', None)
    styled_task = dict(task, parameters=styled_params)
    result = _isolated_video_task(styled_task, config, cancelled)
    result['parameters'] = dict(result.get('parameters') or {}, prompt=p['prompt'], effectivePrompt=effective_prompt,
                                effectiveNegativePrompt=effective_negative, negativePromptApplied=False,
                                visualStyle=copy.deepcopy(snapshot))
    return result


def _run_video_process(command, payload, timeout, cancelled=lambda: False):
    child_env = dict(os.environ, PYTHONUTF8='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    child_env.pop('PYTHONPATH', None)
    child_env.pop('PYTHONHOME', None)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=child_env,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    deadline = time.monotonic() + timeout
    first = True
    try:
        while True:
            if cancelled():
                raise WorkerError('视频制作已取消')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                stdout, stderr = process.communicate(input=payload if first else None, timeout=min(.5, remaining))
                return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                first = False
    finally:
        if process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                process.kill()
            process.communicate(timeout=15)


def _isolated_video_task(task, config, cancelled=lambda: False):
    cfg = {'model_path': config['video_model_path'], 'ffprobe': config['video_ffprobe'], 'storage_root': config['storage_root'],
           'text_encoder': config.get('video_text_encoder'), 'video_vae': config.get('video_vae'),
           'audio_vae': config.get('video_audio_vae'), 'ffmpeg': config.get('ffmpeg'),
           'max_frame_pixels': config.get('video_limits', {}).get('max_pixel_frames', 19329024), 'device': 'cuda'}
    # A native CUDA/driver crash must not kill the queue consumer or its lease heartbeat.
    # Executable, report location and model paths are operator-owned, never task inputs.
    with tempfile.TemporaryDirectory(prefix='video-report-') as directory:
        report = Path(directory) / 'result.json'
        payload = json.dumps({'task': task, 'config': cfg, 'report': str(report)}, ensure_ascii=False).encode('utf-8')
        try:
            process = _run_video_process([config.get('video_python', sys.executable), str(Path(__file__).with_name('video_infer.py'))],
                                        payload, config['timeout'], cancelled)
        except subprocess.TimeoutExpired as exc:
            raise WorkerError('本地视频推理超时；可降低制作质量后重试，或调整工作节点超时设置') from exc
        if process.returncode:
            if process.returncode & 0xffffffff == 0xc0000005:
                raise WorkerError('本地视频模型的原生运行时崩溃 (0xC0000005)。可降低画面规格后重试；若仍失败，请检查 GPU 驱动与模型运行环境。')
            detail = process.stderr.decode('utf-8', errors='replace')[-1500:]
            raise WorkerError('本地视频推理进程退出 (%s)：%s' % (process.returncode, detail))
        if not report.is_file() or report.stat().st_size > 1024 * 1024:
            raise WorkerError('视频推理未返回有效的产物报告')
        return json.loads(report.read_text(encoding='utf-8'))


def config_from_env():
    token = os.environ.get('WORKER_TOKEN', '')
    if not token:
        raise WorkerError('WORKER_TOKEN is required')
    base = os.environ.get('CONTROL_URL', 'http://127.0.0.1:18080').rstrip('/')
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise WorkerError('invalid CONTROL_URL')
    import importlib.util
    spec = importlib.util.spec_from_file_location('model_selection', Path(__file__).with_name('model_selection.py'))
    selection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(selection)
    # A single operator profile supersedes stale IMAGE_MODEL_PATH/VIDEO_MODEL_PATH.
    selected = selection.load_selection(os.environ.get('MODEL_SELECTION_FILE', selection.DEFAULT_SELECTION))
    config = {'token': token, 'base': base, 'worker_id': os.environ.get('WORKER_ID', 'local-worker'),
            'ollama_url': os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434'),
            'ollama_model': os.environ.get('OLLAMA_MODEL', 'qwen3-4b'),
            'reference_models': [m.strip() for m in os.environ.get('REFERENCE_ALLOWED_MODELS', os.environ.get('OLLAMA_MODEL', 'qwen3-4b')).split(',') if m.strip()],
            'reference_review_model': os.environ.get('REFERENCE_REVIEW_MODEL', '').strip(),
            'reference_max_input_chars': int(os.environ.get('REFERENCE_MAX_INPUT_CHARS', '12000')),
            'reference_num_ctx': int(os.environ.get('REFERENCE_NUM_CTX', '32768')),
            'reference_num_predict': int(os.environ.get('REFERENCE_NUM_PREDICT', '2048')),
            'device': os.environ.get('IMAGE_DEVICE', 'cuda'),
            'steps': int(os.environ.get('IMAGE_STEPS', '20')),
            'image_size': int(os.environ.get('IMAGE_SIZE', '512')),
            'storage_root': os.environ.get('STORAGE_ROOT', str(Path(__file__).resolve().parents[2] / 'storage')),
            'timeout': int(os.environ.get('WORKER_TIMEOUT_SECONDS', '7200')),
            'poll': float(os.environ.get('WORKER_POLL_SECONDS', '3')), 'ffmpeg': os.environ.get('M7_FFMPEG', ''), 'audio_ffmpeg': os.environ.get('M6_FFMPEG', ''), 'video_ffprobe': os.environ.get('VIDEO_FFPROBE', '')}
    config.update(selected)
    config['model_root'] = selected.get('model_root', config.get('model_root'))
    return config


def protected(data, decrypt=False):
    # DPAPI encrypts both the lease credential and result for the current Windows user.
    if os.name != 'nt':
        raise WorkerError('durable reports require Windows DPAPI')
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_byte))]
    raw = ctypes.create_string_buffer(data, len(data))
    source = Blob(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_byte)))
    output = Blob()
    api = ctypes.windll.crypt32
    if decrypt:
        ok = api.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output))
    else:
        ok = api.CryptProtectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output))
    if not ok:
        raise WorkerError('DPAPI report protection failed')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(output.data)


def spool_path(config):
    root = Path(config['storage_root']).resolve()
    folder = root / '.worker-state'
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):
        raise WorkerError('invalid report directory')
    return folder / (hashlib.sha256(config['worker_id'].encode()).hexdigest() + '.report')


def save_report(path, value):
    encoded = protected(json.dumps(value, ensure_ascii=False).encode())
    fd, tmp = tempfile.mkstemp(prefix='.report-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(encoded); file.flush(); os.fsync(file.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def read_report(path):
    return json.loads(protected(path.read_bytes(), decrypt=True))


def available_task_types(config):
    # Only an explicitly validated independent runtime may claim GPU tasks.
    video_ready = (config.get('video_family') == 'minimax_h3' and config.get('video_runtime') == 'native_h3'
                   and config.get('video_runtime_status') == 'NATIVE_READY'
                   and all(config.get(k) and Path(config[k]).is_file() for k in
                           ('video_model_path', 'video_text_encoder', 'video_vae', 'video_audio_vae', 'video_python', 'video_ffprobe', 'ffmpeg')))
    return ['REFERENCE_VIDEO_BEATS', 'REFERENCE_VIDEO_PLAN', 'PRODUCTION_SCRIPT', 'OUTLINE', 'SCRIPT_GENERATION', 'REFERENCE_SUMMARY', 'REFERENCE_REDUCE', 'REFERENCE_SETTINGS', 'REFERENCE_OUTLINE', 'REFERENCE_NOVEL_GENERATE', 'REFERENCE_NOVEL_POLISH', 'REFERENCE_SCRIPT', 'REFERENCE_CORE_ELEMENTS', 'REFERENCE_STORY_BLUEPRINT', 'REFERENCE_CHAPTER_PLAN'] + (['CONCEPT_IMAGE'] if available_visual_styles(config) else []) + (['RENDER_EXPORT'] if config.get('ffmpeg') else []) + (['PRODUCTION_RENDER'] if config.get('ffmpeg') and config.get('video_ffprobe') else []) + (['AUDIO_TTS', 'PRODUCTION_AUDIO'] if tts_ready(config) else []) + (['VIDEO'] if video_ready else []) + (['FRAME_EXTRACT'] if video_ready else [])


def run(config):
    stopping = threading.Event()
    def stop(_signum, _frame): stopping.set()
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    endpoint = config['base'] + '/api/v1/worker/tasks/'
    registration = {'workerId': config['worker_id'], 'version': 'local-worker-1', 'types': available_task_types(config), 'visualStyles': available_visual_styles(config)}
    path = spool_path(config)
    while not stopping.is_set():
        try:
            post(config['base']+'/api/v1/worker/register', registration, 30, config['token'])
            break
        except Exception as exc:
            print('registration failed:', type(exc).__name__, file=sys.stderr, flush=True); stopping.wait(config['poll'])
    def send_report(record):
        while not stopping.is_set():
            try:
                post(endpoint + urllib.parse.quote(record['id'], safe='') + '/' + record['action'], record['envelope'], 30, config['token'])
                path.unlink(missing_ok=True); return
            except urllib.error.HTTPError as exc:
                if exc.code == 409 and record['action'] != 'cancelled':
                    try:
                        status=post(endpoint+record['id']+'/renew',record['envelope'],30,config['token'])
                        if status['state']=='CANCEL_REQUESTED':
                            record['action']='cancelled'; record['envelope'].pop('result',None); record['envelope'].pop('error',None); save_report(path,record); continue
                    except urllib.error.HTTPError as renew_error:
                        if renew_error.code == 409:
                            # Superseded/expired lease is safely discarded; no old result can overwrite it.
                            path.unlink(missing_ok=True); return
                    except Exception: pass
                if 400 <= exc.code < 500 and exc.code not in (408,429):
                    raise WorkerError('report rejected by control plane: %d' % exc.code)
            except Exception as exc: print('report failed:',type(exc).__name__,file=sys.stderr,flush=True)
            stopping.wait(config['poll'])
    if path.exists():
        try: send_report(read_report(path))
        except WorkerError: raise
        except Exception as exc: raise WorkerError('cannot recover protected report: '+type(exc).__name__) from exc
        if path.exists(): return
    while not stopping.is_set():
        try:
            post(config['base']+'/api/v1/worker/heartbeat',{'workerId':config['worker_id']},30,config['token'])
            task=post(endpoint+'claim',{'workerId':config['worker_id'],'types':registration['types']},30,config['token'])
        except Exception as exc:
            print('claim failed:',type(exc).__name__,file=sys.stderr,flush=True); stopping.wait(config['poll']); continue
        if task is None: stopping.wait(config['poll']); continue
        envelope={'workerId':config['worker_id'],'attempt':task['attempt'],'leaseToken':task['leaseToken']}
        done=threading.Event(); cancel=threading.Event()
        def keepalive():
            while not done.wait(20):
                try:
                    post(config['base']+'/api/v1/worker/heartbeat',{'workerId':config['worker_id']},30,config['token'])
                    state=post(endpoint+task['id']+'/renew',envelope,30,config['token'])
                    if state['state']=='CANCEL_REQUESTED': cancel.set()
                except Exception as exc: print('heartbeat/renew failed:',type(exc).__name__,file=sys.stderr,flush=True)
        thread=threading.Thread(target=keepalive,daemon=True); thread.start()
        try:
            if task['type'] in ('PRODUCTION_SCRIPT', 'PRODUCTION_RENDER'):
                import importlib.util
                spec = importlib.util.spec_from_file_location('production', Path(__file__).resolve().parents[1] / 'production-worker' / 'production.py')
                production = importlib.util.module_from_spec(spec); spec.loader.exec_module(production)
                if task['type']=='PRODUCTION_SCRIPT':
                    result = production.screenplay(task['parameters'], config, post, local_url, cancel.is_set)
                else:
                    result = production.render(task, config, cancel.is_set)
            elif task['type']=='SCRIPT_GENERATION':
                import importlib.util
                spec = importlib.util.spec_from_file_location('script_generator', Path(__file__).resolve().parents[1] / 'script-worker' / 'generator.py')
                generator = importlib.util.module_from_spec(spec); spec.loader.exec_module(generator)
                try:
                    result = generator.generate(task['parameters']['snapshot'], {'ollama_url': config['ollama_url'], 'model': task['parameters']['model'], 'timeout': config['timeout']})
                except generator.GenerationError as exc:
                    envelope['result'] = exc.evidence
                    raise
            elif task['type'].startswith('REFERENCE_'):
                import importlib.util
                spec = importlib.util.spec_from_file_location('reference_generator', Path(__file__).resolve().parents[1] / 'reference-worker' / 'generator.py')
                generator = importlib.util.module_from_spec(spec); spec.loader.exec_module(generator)
                try:
                    result = generator.generate(task['type'], task['parameters'], {'ollama_url': config['ollama_url'], 'allowed_models': config['reference_models'], 'review_model': config.get('reference_review_model', ''), 'timeout': config['timeout'], 'max_input_chars': config['reference_max_input_chars'], 'num_ctx': config['reference_num_ctx'], 'num_predict': config['reference_num_predict']}, cancel.is_set)
                except generator.GenerationError as exc:
                    if exc.evidence is not None: envelope['result'] = exc.evidence
                    raise
            elif task['type']=='OUTLINE': result=outline(task['parameters'],config)
            elif task['type']=='CONCEPT_IMAGE': result=image(task,config)
            elif task['type']=='RENDER_EXPORT': result=render_export(task,config)
            elif task['type'] in ('AUDIO_TTS','AUDIO_ASR','PRODUCTION_AUDIO'): result=audio_task(task,config)
            elif task['type']=='VIDEO': result=video_task(task,config,cancel.is_set)
            elif task['type']=='FRAME_EXTRACT': result=frame_extract(task,config)
            else: raise WorkerError('unsupported task type')
            action='complete'; envelope['result']=result
        except Exception as exc:
            action='fail'; envelope['error']=(type(exc).__name__+': '+str(exc))[:2000]
        finally:
            done.set(); thread.join(timeout=35)
        if cancel.is_set(): action='cancelled'; envelope.pop('result',None); envelope.pop('error',None)
        record={'id':task['id'],'action':action,'envelope':envelope}
        save_report(path,record)
        send_report(record)
        if path.exists(): return


if __name__ == '__main__':
    try:
        run(config_from_env())
    except WorkerError as exc:
        if str(exc).startswith('report rejected'):
            print('worker stopped:', exc, file=sys.stderr)
            sys.exit(3)
        print('worker configuration error:', exc, file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        print('worker configuration error:', exc, file=sys.stderr)
        sys.exit(1)

