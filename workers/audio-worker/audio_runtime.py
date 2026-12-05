"""Offline audio adapters: TTS runs the local Ming runtime, ASR uses Windows SAPI.

No task-supplied executable or shell commands.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import wave
from pathlib import Path, PurePosixPath


class AudioError(Exception):
    def __init__(self, message, report):
        super().__init__(message)
        self.report = report


def uid(value):
    return str(uuid.UUID(str(value)))


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def wav_info(path):
    with wave.open(str(path), 'rb') as f:
        channels, width, rate, frames = f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getnframes()
        if f.getcomptype() != 'NONE' or channels not in (1, 2) or width != 2 or not 8000 <= rate <= 48000 or not 0 < frames <= rate * 3600:
            raise ValueError('unsupported or empty PCM WAV')
        total = 0
        while chunk := f.readframes(65536):
            total += len(chunk)
        if total != frames * channels * width: raise ValueError('truncated WAV')
        return {'channels': channels, 'sample_width': width, 'sample_rate': rate, 'frames': frames, 'duration_ms': round(frames * 1000 / rate)}


def invoke(script, request, powershell, timeout):
    binary = Path(powershell).resolve(strict=True)
    if not binary.is_file(): raise ValueError('trusted PowerShell executable unavailable')
    command = [str(binary), '-NoProfile', '-NonInteractive', '-File', str(Path(__file__).with_name(script))]
    process = subprocess.run(command, input=json.dumps(request, ensure_ascii=False).encode('utf-8'), capture_output=True, timeout=timeout)
    if process.returncode:
        raise RuntimeError('SAPI failed: ' + process.stderr.decode('utf-8', errors='replace')[-8192:])
    return json.loads(process.stdout.decode('utf-8-sig'))


def _ming_path(config, key):
    """解析 model-selection 的 tts 段路径；缺失即抛错，绝不回落到其它引擎。"""
    tts_cfg = config.get('tts') or {}
    raw = tts_cfg.get(key)
    if not raw:
        raise ValueError('tts.%s is not configured' % key)
    path = Path(raw)
    if not path.is_absolute():
        root = config.get('model_root') or Path(__file__).resolve().parents[2]
        path = Path(root) / raw
    return path


def tts(request, config, output_root):
    report = {'status': 'FAILED', 'operation': 'TTS', 'engine': 'Ming-3.0-tts-0.5B'}
    try:
        if set(request) != {'project_id', 'voice_id', 'text'}: raise ValueError('invalid TTS request fields')
        uid(request['project_id'])
        voice, text = request['voice_id'], request['text']
        if not isinstance(voice, str) or not voice: raise ValueError('voice is not configured')
        if not isinstance(text, str) or not text.strip() or len(text) > 5000: raise ValueError('invalid text')
        tts_cfg = config.get('tts') or {}
        python = _ming_path(config, 'python')
        runner = _ming_path(config, 'runner')
        weights = _ming_path(config, 'weights')
        if not python.is_file(): raise ValueError('tts python not found: %s' % python)
        if not runner.is_file(): raise ValueError('tts runner not found: %s' % runner)
        if not weights.is_dir(): raise ValueError('tts weights not found: %s' % weights)
        dest = Path(output_root).resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix='tts-', dir=dest) as tmp:
            audio = Path(tmp) / 'audio.wav'
            task = str(tts_cfg.get('task') or 'VOICE_DESIGN')
            if task == 'FREEFORM':
                instruction = tts_cfg.get('instruction')
                if not instruction: raise ValueError('tts.instruction is required for FREEFORM')
                task_args = ['--task', 'FREEFORM', '--instruction', str(instruction)]
            else:
                task_args = ['--task', 'VOICE_DESIGN', '--style', str(tts_cfg.get('style') or '')]
            command = [
                str(python), str(runner),
                '--model_path', str(weights),
            ] + task_args + [
                '--language_id', 'Chinese',
                '--text', ('[Breathing]' if tts_cfg.get('breathing', True) else '') + text,
                '--use_zero_spk_emb',
                '--raw_text', '--no_text_normalization', '--no_trim_silence',
                '--seed', str(tts_cfg.get('seed', 1895)),
                '--temperature', repr(float(tts_cfg.get('temperature', 0.0))),
                '--output', str(audio),
            ]
            post = tts_cfg.get('post') or {}
            speed = tts_cfg.get('speed')
            if task != 'FREEFORM' and speed:
                if speed not in ('慢速', '中速', '快速'):
                    raise ValueError('tts.speed must be 慢速/中速/快速')
                command.extend(['--speed', speed])
            if post.get('notch'): command.append('--notch')
            if post.get('lowpass'): command.append('--lowpass')
            process = subprocess.run(command, capture_output=True, timeout=config.get('timeout', 600))
            if process.returncode or not audio.is_file():
                raise RuntimeError('ming tts failed: ' + process.stderr.decode('utf-8', errors='replace')[-8192:])
            info = wav_info(audio)
            digest, size = sha256(audio), audio.stat().st_size
            output = dest / (str(uuid.uuid4()) + '.wav')
            os.replace(audio, output)
        report.update(status='SUCCEEDED', voice_id=voice, output_path=str(output), sha256=digest, size_bytes=size, audio=info)
        return report
    except Exception as exc:
        report['error'] = '%s: %s' % (type(exc).__name__, exc)
        raise AudioError(report['error'], report) from exc


def asr(request, manifest, config, source_root, work_root):
    report = {'status': 'FAILED', 'operation': 'ASR', 'engine': 'System.Speech.Recognition'}
    try:
        if set(request) != {'project_id', 'asset_id', 'language'} or request['language'] != 'zh-CN': raise ValueError('invalid ASR request')
        project, asset = uid(request['project_id']), uid(request['asset_id'])
        if project != uid(manifest['project_id']): raise ValueError('manifest project mismatch')
        item = manifest['assets'][asset]; key, expected = item['key'], item['sha256']
        if not isinstance(key, str) or not key or key.startswith('/') or '\\' in key or ':' in key or any(p in ('', '.', '..') for p in key.split('/')): raise ValueError('invalid object key')
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected): raise ValueError('invalid asset digest')
        root, work = Path(source_root).resolve(strict=True), Path(work_root).resolve(strict=True)
        path = root
        for part in PurePosixPath(key).parts:
            path = path / part
            if path.is_symlink(): raise ValueError('symlink forbidden')
        path = path.resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() != '.wav': raise ValueError('invalid input file')
        with tempfile.TemporaryDirectory(prefix='asr-', dir=work) as tmp:
            audio = Path(tmp) / 'input.wav'; shutil.copyfile(path, audio)
            if sha256(audio) != expected: raise ValueError('asset digest mismatch')
            info = wav_info(audio)
            if info['channels'] != 1 or info['sample_rate'] != 16000:
                binary = Path(config.get('ffmpeg', '')).resolve(strict=True)
                if not binary.is_file(): raise ValueError('trusted FFmpeg required for ASR conversion')
                converted = Path(tmp) / 'asr.wav'
                command = [str(binary), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-protocol_whitelist', 'file,pipe', '-i', str(audio), '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(converted)]
                conversion = subprocess.run(command, capture_output=True, timeout=config.get('timeout', 120))
                if conversion.returncode: raise RuntimeError('audio conversion failed: ' + conversion.stderr.decode('utf-8', errors='replace')[-4096:])
                converted_info = wav_info(converted)
                if converted_info['channels'] != 1 or converted_info['sample_rate'] != 16000: raise ValueError('invalid converted WAV')
                audio = converted
            recognizer = config['recognizer_id']
            result = invoke('sapi_asr.ps1', {'input_file': str(audio), 'recognizer_id': recognizer}, config['powershell'], config.get('timeout', 120))
            if result.get('recognizer_id') != recognizer or not isinstance(result.get('segments'), list): raise ValueError('invalid recognizer result')
            for seg in result['segments']:
                if not isinstance(seg.get('text'), str) or not seg['text'].strip() or '\uFFFD' in seg['text'] or not isinstance(seg.get('start_ms'), int) or not isinstance(seg.get('end_ms'), int) or not 0 <= seg['start_ms'] < seg['end_ms'] <= info['duration_ms'] + 50: raise ValueError('invalid recognition timestamps')
        report.update(status='SUCCEEDED', recognizer_id=recognizer, input_sha256=expected, audio=info, segments=result['segments'])
        return report
    except Exception as exc:
        report['error'] = '%s: %s' % (type(exc).__name__, exc)
        raise AudioError(report['error'], report) from exc


