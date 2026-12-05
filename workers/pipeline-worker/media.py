"""Local media jobs. Each job works inside a private per-attempt workspace and returns
(files, artifacts): files are uploaded by index, artifacts describe them to the control plane."""
import hashlib
import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKERS = REPO / 'workers'


class JobError(Exception):
    pass


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _kill(process):
    if process.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            process.kill()
        process.communicate(timeout=15)


def run_process(command, timeout, cancelled, payload=None, env=None):
    """Runs a child that may crash natively; cancellation and timeout kill the whole tree."""
    process = subprocess.Popen(command, stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    deadline = time.monotonic() + timeout
    first = True
    try:
        while True:
            if cancelled():
                raise JobError('cancelled')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise JobError('timed out after %ds' % timeout)
            try:
                out, err = process.communicate(input=payload if first else None, timeout=min(1.0, remaining))
                return process.returncode, out, err
            except subprocess.TimeoutExpired:
                first = False
    finally:
        _kill(process)


def probe(config, path):
    result = subprocess.run([config['ffprobe'], '-v', 'error', '-count_frames', '-show_streams', '-show_format',
                             '-of', 'json', str(path)], capture_output=True, timeout=300)
    if result.returncode:
        raise JobError('ffprobe failed: ' + result.stderr.decode('utf-8', 'replace')[-800:])
    info = json.loads(result.stdout)
    video = next((s for s in info['streams'] if s.get('codec_type') == 'video'), None)
    if video is None:
        raise JobError('no video stream')
    return {'width': int(video['width']), 'height': int(video['height']),
            'frames': int(video.get('nb_read_frames') or 0),
            'durationMs': round(float(info['format']['duration']) * 1000),
            'hasAudio': any(s.get('codec_type') == 'audio' for s in info['streams'])}


# ---- VIDEO (MiniMax H3 fl2va) ----

def video(task, control, config, workspace, cancelled):
    if not config.get('video'):
        raise JobError('video runtime not configured on this worker')
    from PIL import Image, ImageOps
    p = task['parameters']
    project = task['projectId']
    inputs = {a['id']: a for a in task['inputs']}
    manifest = {'projectId': project, 'assets': {}}
    for field in ('firstFrameAssetId', 'lastFrameAssetId'):
        if field not in p:
            continue
        key = 'assets/%s/%s/1.png' % (project, p[field])
        target = control.place(inputs[p[field]], workspace / key)
        # The native runtime stretches the first frame; crop to the target aspect first.
        with Image.open(target) as image:
            fitted = ImageOps.fit(image.convert('RGB'), (p['width'], p['height']), method=Image.Resampling.LANCZOS)
        fitted.save(target, format='PNG')
        manifest['assets'][p[field]] = {'objectKey': key, 'sha256': _digest(target), 'sizeBytes': target.stat().st_size,
                                        'mediaType': 'image/png'}
    for ref in p.get('referenceImages', []):
        key = 'assets/%s/%s/1.png' % (project, ref['assetId'])
        target = control.place(inputs[ref['assetId']], workspace / key)
        manifest['assets'][ref['assetId']] = {'objectKey': key, 'sha256': ref['sha256'], 'sizeBytes': target.stat().st_size,
                                              'mediaType': 'image/png'}
    v = config['video']
    runtime_task = {'id': task['id'], 'projectId': project, 'attempt': task['attempt'], 'parameters': p,
                    'inputManifest': manifest}
    cfg = {'model_path': v['video_model_path'], 'text_encoder': v['video_text_encoder'], 'video_vae': v['video_vae'],
           'audio_vae': v['video_audio_vae'], 'ffprobe': config['ffprobe'], 'ffmpeg': config['ffmpeg'],
           'storage_root': str(workspace), 'device': 'cuda',
           'max_frame_pixels': v['video_limits'].get('max_pixel_frames', 19329024)}
    report = workspace / 'video-report.json'
    payload = json.dumps({'task': runtime_task, 'config': cfg, 'report': str(report)}, ensure_ascii=False).encode('utf-8')
    env = dict(os.environ, PYTHONUTF8='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)
    code, _, err = run_process([v['video_python'], str(WORKERS / 'local-worker' / 'video_infer.py')],
                               config['timeout'], cancelled, payload, env)
    if code:
        if code & 0xffffffff == 0xc0000005:
            raise JobError('H3 native runtime crashed (0xC0000005); lower the size or check the GPU driver')
        raise JobError('H3 exited %s: %s' % (code, err.decode('utf-8', 'replace')[-1500:]))
    result = json.loads(report.read_text(encoding='utf-8'))
    output = workspace / result['objectKey']
    info = probe(config, output)
    if (info['width'], info['height'], info['frames']) != (p['width'], p['height'], p['frames']):
        raise JobError('H3 output geometry mismatch')
    return [output], [{'index': 0, 'width': info['width'], 'height': info['height'], 'frames': info['frames'],
                       'durationMs': info['durationMs'], 'hasAudio': info['hasAudio'],
                       'metadata': {'seed': p['seed'], 'modelVersion': result.get('modelVersion'),
                                    'sampler': result.get('sampler')}}]


# ---- FRAME_EXTRACT ----

def frame(task, control, config, workspace, cancelled):
    from PIL import Image
    p = task['parameters']
    source = task['inputs'][0]
    path = control.place(source, workspace / 'source.mp4')
    frames = source.get('frames') or probe(config, path)['frames']
    index = frames - 1 if p['frameIndex'] == -1 else p['frameIndex']
    if not 0 <= index < frames:
        raise JobError('frame index out of range')
    output = workspace / 'frame.png'
    code, _, err = run_process([config['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', str(path),
                                '-vf', 'select=eq(n\\,%d)' % index, '-fps_mode', 'passthrough', '-frames:v', '1',
                                str(output)], 300, cancelled)
    if code or not output.is_file():
        raise JobError('frame extraction failed: ' + err.decode('utf-8', 'replace')[-800:])
    with Image.open(output) as image:
        if image.format != 'PNG':
            raise JobError('invalid extracted frame')
        width, height = image.size
    return [output], [{'index': 0, 'width': width, 'height': height,
                       'metadata': {'sourceAssetId': source['id'], 'frameIndex': index}}]


# ---- AUDIO_TTS (Ming) ----

def tts(task, control, config, workspace, cancelled):
    if not config.get('tts'):
        raise JobError('Ming TTS not configured on this worker')
    runtime = _module('audio_runtime', WORKERS / 'audio-worker' / 'audio_runtime.py')
    p = task['parameters']
    settings = dict(config['tts'])
    if p.get('style'):
        settings['style'] = p['style']
    if 'seed' in p:
        settings['seed'] = p['seed']
    report = runtime.tts({'project_id': task['projectId'], 'voice_id': 'ming-voice-design', 'text': p['text']},
                         {'tts': settings, 'model_root': str(REPO), 'timeout': config['timeout']}, workspace)
    output = Path(report['output_path'])
    info = report['audio']
    return [output], [{'index': 0, 'durationMs': info['duration_ms'], 'sampleRate': info['sample_rate'],
                       'channels': info['channels'], 'engine': report['engine'],
                       'metadata': {'style': settings.get('style'), 'seed': settings.get('seed')}}]


# ---- AUDIO_SFX (MMAudio) ----

def sfx(task, control, config, workspace, cancelled):
    if not config.get('sfx'):
        raise JobError('MMAudio SFX not configured on this worker')
    p = task['parameters']
    settings = dict(config['sfx'])
    variant = p.get('variant') or settings['variant']
    manifest = {'projectId': task['projectId'], 'assets': {}}
    source = None
    if task['inputs']:
        asset = task['inputs'][0]
        source = control.place(asset, workspace / 'source.mp4')
        manifest['assets'][asset['id']] = {'objectKey': 'source.mp4',
                                           'sha256': _digest(source), 'sizeBytes': source.stat().st_size,
                                           'mediaType': asset.get('mediaType') or 'video/mp4'}
    runtime_task = {'id': task['id'], 'projectId': task['projectId'], 'attempt': task['attempt'],
                    'parameters': p, 'inputManifest': manifest}
    cfg = {'repo': str(REPO / '.temp' / 'MMAudio'), 'weightsDir': str(REPO / settings['weights_dir']),
           'extWeightsDir': str(REPO / settings['ext_weights_dir']), 'hfCache': str(REPO / settings['hf_cache']),
           'variant': variant, 'defaultSteps': settings.get('default_steps', 25),
           'defaultSampleRate': settings.get('sample_rate', 44100), 'output': str(workspace / 'sfx.wav'),
           'source': str(source) if source else None}
    report_path = workspace / 'sfx-report.json'
    payload = json.dumps({'task': runtime_task, 'config': cfg, 'report': str(report_path)},
                         ensure_ascii=False).encode('utf-8')
    env = dict(os.environ, PYTHONUTF8='1', HF_HOME=cfg['hfCache'], HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)
    code, _, err = run_process([settings['python'], str(REPO / settings['runner'])], config['timeout'], cancelled,
                               payload, env)
    if not report_path.is_file():
        raise JobError('MMAudio exited %s without a report: %s' % (code, err.decode('utf-8', 'replace')[-1500:]))
    report = json.loads(report_path.read_text(encoding='utf-8'))
    if code or report.get('error') or not report.get('objectKey'):
        detail = report.get('error') or err.decode('utf-8', 'replace')[-1500:]
        raise JobError('MMAudio exited %s: %s' % (code, detail))
    output = workspace / report['objectKey']
    if not output.is_file():
        raise JobError('MMAudio did not write ' + report['objectKey'])
    return [output], [{'index': 0, 'durationMs': int(report['durationMs']), 'sampleRate': int(report['sampleRate']),
                       'channels': int(report['channels']), 'engine': report['engine'],
                       'metadata': {'variant': report.get('variant', variant),
                                    'sourceAssetId': task['inputs'][0]['id'] if task['inputs'] else None,
                                    'elapsedSeconds': report.get('elapsedSeconds'),
                                    'vramPeakAllocatedBytes': report.get('vramPeakAllocatedBytes')}}]


# ---- CANVAS_RENDER ----

def render(task, control, config, workspace, cancelled):
    p = task['parameters']
    inputs = {a['id']: a for a in task['inputs']}
    width, height = p['width'], p['height']
    args = [config['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-y']
    graph, labels = [], []
    files = {}
    def source(asset_id, suffix):
        if asset_id not in files:
            files[asset_id] = len(files)
            args.extend(['-i', str(control.place(inputs[asset_id], workspace / ('in-%d%s' % (files[asset_id], suffix))))])
        return files[asset_id]
    total_ms = 0
    for n, clip in enumerate(p['clips']):
        asset = inputs[clip['assetId']]
        index = source(clip['assetId'], '.mp4')
        start, end = clip.get('inFrame', 0), clip.get('outFrame', asset['frames'])
        seconds = (end - start) / 24
        graph.append('[%d:v]trim=start_frame=%d:end_frame=%d,setpts=PTS-STARTPTS,fps=24,'
                     'scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1[v%d]'
                     % (index, start, end, width, height, width, height, n))
        if p.get('clipAudio', True) and (asset.get('metadata') or {}).get('hasAudio'):
            graph.append('[%d:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,aresample=48000,'
                         'aformat=channel_layouts=stereo[a%d]' % (index, start / 24, end / 24, n))
        else:
            graph.append('anullsrc=r=48000:cl=stereo,atrim=duration=%.6f[a%d]' % (seconds, n))
        labels.append('[v%d][a%d]' % (n, n))
        total_ms += round(seconds * 1000)
    graph.append('%sconcat=n=%d:v=1:a=1[vcat][acat]' % (''.join(labels), len(labels)))
    mix = ['[acat]']
    for n, item in enumerate(p.get('audio', [])):
        index = source(item['assetId'], '.wav')
        graph.append('[%d:a]aresample=48000,aformat=channel_layouts=stereo,adelay=%d:all=1[m%d]' % (index, item['startMs'], n))
        mix.append('[m%d]' % n)
    if len(mix) > 1:
        graph.append('%samix=inputs=%d:duration=first:normalize=0[aout]' % (''.join(mix), len(mix)))
        audio_label = '[aout]'
    else:
        audio_label = '[acat]'
    output = workspace / 'render.mp4'
    args += ['-filter_complex', ';'.join(graph), '-map', '[vcat]', '-map', audio_label,
             '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '24',
             '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(output)]
    code, _, err = run_process(args, config['timeout'], cancelled)
    if code or not output.is_file():
        raise JobError('render failed: ' + err.decode('utf-8', 'replace')[-1500:])
    info = probe(config, output)
    return [output], [{'index': 0, 'width': info['width'], 'height': info['height'], 'frames': info['frames'],
                       'durationMs': info['durationMs'], 'metadata': {'clips': len(p['clips'])}}]


JOBS = {'VIDEO': video, 'FRAME_EXTRACT': frame, 'AUDIO_TTS': tts, 'AUDIO_SFX': sfx, 'CANVAS_RENDER': render}
