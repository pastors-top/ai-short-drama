"""Mux decoded H3 frames and audio with a local ffmpeg executable."""
import subprocess
import tempfile
from pathlib import Path
import numpy as np
import torch
import wave


def encode_mp4(frames, waveform, sample_rate, fps, output, ffmpeg_path='ffmpeg'):
    frames = torch.as_tensor(frames).detach().cpu()
    if frames.ndim != 4 or frames.shape[-1] != 3 or frames.shape[0] < 1:
        raise ValueError('frames must be [T,H,W,3]')
    if fps <= 0 or sample_rate <= 0:
        raise ValueError('fps and sample_rate must be positive')
    if not torch.isfinite(frames).all() or frames.min() < 0 or frames.max() > 1:
        raise ValueError('frames must contain finite pixels in [0,1]')
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='native-h3-') as temp:
        audio_args = []
        if waveform is not None:
            audio = torch.as_tensor(waveform).detach().float().cpu()
            if audio.ndim == 3 and audio.shape[0] == 1:
                audio = audio[0]
            if audio.ndim != 2 or audio.shape[0] not in (1,2) or not torch.isfinite(audio).all():
                raise ValueError('waveform must be finite [1 or 2, samples] or [1, 1 or 2, samples]')
            pcm = (audio.clamp(-1,1).T.numpy() * 32767).astype('<i2')
            audio_path = str(Path(temp) / 'audio.wav')
            with wave.open(audio_path, 'wb') as wav:
                wav.setnchannels(audio.shape[0]); wav.setsampwidth(2); wav.setframerate(sample_rate); wav.writeframes(pcm.tobytes())
            audio_args = ['-i', audio_path, '-c:a', 'aac']
        h,w = frames.shape[1:3]
        cmd = [str(ffmpeg_path), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-', *audio_args, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(output)]
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors)
            try:
                for frame in frames:
                    proc.stdin.write((frame.mul(255).round().byte().numpy()).tobytes())
                proc.stdin.close()
                code = proc.wait()
            except BrokenPipeError:
                code = proc.wait()
            if code:
                errors.seek(0)
                raise RuntimeError('ffmpeg failed: ' + errors.read().decode('utf8', errors='replace')[-4000:])
    return str(output)
