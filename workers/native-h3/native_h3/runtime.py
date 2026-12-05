"""Local, offline MiniMax H3 text-to-audiovideo execution."""
import gc
import hashlib
import math
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path
import torch
import numpy as np
from PIL import Image, ImageOps
from .loader import DiTLoader
from .sampler import sample_dual_clock
from .text_encoder import load_text_encoder
from .vae import load_video_vae, load_audio_vae
from .codecs import encode_mp4


# Identity is pinned to the workflow's locally verified checkpoint bytes.
WEIGHTS = {
    'model_path': ('minimax_h3_fl2va_pruned_int8_convrot.safetensors', 'e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a'),
    'text_encoder': ('qwen3vl_32b_heretic_minimax_h3_nvfp4.safetensors', 'a166c7bbbe66a22065159e478335fee4a633c4a3e3bb34c8e8ac4cc91bf4996f'),
    'video_vae': ('minimax_h3_video_vae_int8_convrot.safetensors', '9bb2d96f218c76babd85e0611b85ca8fb330a90546c01a0005e8a58a59593410'),
    'audio_vae': ('minimax_h3_audio_vae_fp32.safetensors', '8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48'),
}

_VERIFIED_IDENTITIES = {}

def _identity(stat):
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

def verify_weights(config):
    result = {}
    for key, (name, expected) in WEIGHTS.items():
        path = Path(config[key]).resolve(strict=True)
        if path.name != name:
            raise ValueError('Incorrect H3 checkpoint: ' + key)
        path_before = _identity(path.stat())
        with path.open('rb') as stream:
            handle_before = _identity(__import__('os').fstat(stream.fileno()))
            if handle_before[:3] != path_before[:3]:
                raise ValueError('H3 checkpoint identity mismatch: ' + str(path))
            identity_key = (str(path), path_before, expected)
            actual = _VERIFIED_IDENTITIES.get(identity_key)
            if actual is None:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            handle_after = _identity(__import__('os').fstat(stream.fileno()))
        path_after = _identity(path.stat())
        if handle_before != handle_after or path_before != path_after or handle_after[:3] != path_after[:3]:
            raise ValueError('H3 checkpoint changed during verification: ' + str(path))
        if actual != expected:
            raise ValueError('H3 checkpoint SHA-256 mismatch: ' + key)
        _VERIFIED_IDENTITIES[identity_key] = actual
        result[key] = {'name': name, 'sha256': actual}
        print('Verified H3 weight %s sha256=%s' % (key, actual), file=sys.stderr, flush=True)
    return result


def _release():
    gc.collect()
    if torch.cuda.is_available(): torch.cuda.empty_cache()


def _pcm_waveform(path, samples, ffmpeg_path):
    """Read a stereo 32 kHz 16-bit PCM WAV, converting with ffmpeg when needed."""
    with wave.open(str(path), 'rb') as wav:
        channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        data = wav.readframes(wav.getnframes())
    if (channels, width, rate) != (2, 2, 32000):
        # The workspace is read-only for engine inputs: the converted copy goes
        # next to the staged MP4, never beside the verified project asset.
        converted = tempfile.NamedTemporaryFile(suffix='-drive32k.wav', delete=False)
        converted.close()
        converted = Path(converted.name)
        subprocess.run([str(ffmpeg_path), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                        '-protocol_whitelist', 'file,pipe', '-i', str(path),
                        '-ac', '2', '-ar', '32000', '-c:a', 'pcm_s16le', str(converted)],
                       capture_output=True, timeout=600, check=True)
        try:
            with wave.open(str(converted), 'rb') as wav:
                channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
                data = wav.readframes(wav.getnframes())
        finally:
            converted.unlink(missing_ok=True)
        if (channels, width, rate) != (2, 2, 32000):
            raise ValueError('drive audio conversion did not produce stereo 32 kHz s16 PCM')
    pcm = np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768.0
    if pcm.size % 2: raise ValueError('drive audio PCM frame is truncated')
    pcm = pcm.reshape(-1, 2).T
    if pcm.shape[1] < samples:
        pcm = np.pad(pcm, ((0, 0), (0, samples - pcm.shape[1])))
    else:
        pcm = pcm[:, :samples]
    return torch.from_numpy(np.ascontiguousarray(pcm)).unsqueeze(0)


def generate(task, config, contract):
    started = time.monotonic()
    project, task_id, attempt, p = contract.validate_task(task)
    budget = int(config.get('max_frame_pixels', 19329024))
    if p['frames'] > 124 or p['steps'] != 8 or p['width'] * p['height'] * p['frames'] > budget:
        raise ValueError('FL2VA profile requires at most 124 frames, exactly 8 steps and width*height*frames within the local budget')
    device = torch.device(config.get('device', 'cuda'))
    if device.type != 'cuda' or not torch.cuda.is_available():
        raise RuntimeError('native H3 requires a CUDA device for this runtime')
    expected_snapshot = {
        'engine': 'minimax_h3_fl2va_native', 'sampler': 'dual_clock_euler',
        'scheduler': 'native_flow', 'steps': 8, 'shiftVideo': 12, 'shiftAudio': 3,
        'weightsSha256': {
            'checkpoint': WEIGHTS['model_path'][1], 'textEncoder': WEIGHTS['text_encoder'][1],
            'videoVae': WEIGHTS['video_vae'][1], 'audioVae': WEIGHTS['audio_vae'][1],
        },
    }
    if p.get('runtimeSnapshot') != expected_snapshot:
        raise ValueError('H3 runtime snapshot does not match the selected TURBO profile')
    weight_identity = verify_weights(config)
    torch.cuda.reset_peak_memory_stats(device)
    root = Path(config['storage_root']).resolve(strict=True)
    images = contract.verified_frame_images(task, root)
    reference_images = contract.verified_reference_images(task, root)
    drive_audio_path = contract.verified_drive_audio(task, root)
    ordered = []
    for field in ('firstFrameAssetId', 'lastFrameAssetId'):
        if field in images:
            image = images[field]
            if field == 'firstFrameAssetId':
                image = image.resize((p['width'], p['height']), Image.Resampling.LANCZOS)
            else:
                image = ImageOps.fit(image, (p['width'], p['height']), method=Image.Resampling.LANCZOS, centering=(0.5,0.5))
            ordered.append((field, image))
    reference_ordered = []
    for metadata, image in reference_images:
        scale = min(1.0, math.sqrt((p['width'] * p['height']) / (image.width * image.height)))
        ref_width = max(32, round(image.width * scale / 32) * 32)
        ref_height = max(32, round(image.height * scale / 32) * 32)
        resized = image.resize((ref_width, ref_height), Image.Resampling.LANCZOS)
        reference_ordered.append((metadata, resized))
    directory = root
    for part in ('.video-staging', project, task_id, str(attempt)):
        directory = directory / part
        if contract._is_link(directory): raise contract.VideoError('link in staging path')
        directory.mkdir(exist_ok=True)
        if not directory.resolve(strict=True).is_relative_to(root):
            raise contract.VideoError('staging path escapes storage root')
    staged = directory / (uuid.uuid4().hex + '.mp4')
    try:
        print('H3 stage text-encode starting', file=sys.stderr, flush=True)
        encoder = load_text_encoder(config['text_encoder'], device=str(device), max_tokens=4096 if reference_ordered else 512)
        effective_prompt = contract.positive_prompt(p['prompt'])
        if reference_ordered:
            labels = '\n'.join('<Picture %d> is the %s reference for %s.' % (m['pictureOrdinal'], m['role'], m['label']) for m, _ in reference_ordered)
            effective_prompt = labels + '\n' + effective_prompt
        vision_images = [image for _, image in reference_ordered] if reference_ordered else [x[1] for x in ordered]
        context, mask, tags = encoder.encode(effective_prompt, images=vision_images or None, image_max_edge=None if reference_ordered else 384)
        conditioning_report = {'textShape': list(context.shape), 'tokenCount': int(tags.numel()),
                               'visualTokenCount': int((tags == 0).sum())}
        if reference_ordered and conditioning_report['visualTokenCount'] <= 0:
            raise RuntimeError('reference images did not produce visual tokens')
        if not bool(torch.isfinite(context).all()):
            raise RuntimeError('non-finite H3 text/image conditioning')
        print('H3 stage text-encode complete %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
        del encoder, mask
        _release()
        keyframes = []
        if ordered:
            frame_vae = load_video_vae(config['video_vae'], device=str(device))
            for field, image in ordered:
                pixels = torch.from_numpy(np.asarray(image, dtype=np.float32).copy()).unsqueeze(0) / 255.0
                latent = frame_vae.encode(pixels)
                if not bool(torch.isfinite(latent).all()): raise RuntimeError('non-finite H3 keyframe latent')
                keyframes.append({'resolved_frame_index': 0 if field == 'firstFrameAssetId' else p['frames']-1, 'latent': latent})
            del frame_vae
            _release()
        refs = []
        reference_report = []
        if reference_ordered:
            reference_vae = load_video_vae(config['video_vae'], device=str(device))
            for metadata, image in reference_ordered:
                pixels = torch.from_numpy(np.asarray(image, dtype=np.float32).copy()).unsqueeze(0) / 255.0
                latent = reference_vae.encode(pixels)
                if not bool(torch.isfinite(latent).all()): raise RuntimeError('non-finite H3 reference latent')
                if tuple(latent.shape) != (1, 24, 1, image.height // 16, image.width // 16):
                    raise RuntimeError('unexpected H3 reference latent shape')
                refs.append({'kind': 'image', 'latent_h': image.height // 16, 'latent_w': image.width // 16, 'latent': latent})
                reference_report.append(dict(metadata, width=image.width, height=image.height, latentShape=list(latent.shape),
                                             latentSha256=hashlib.sha256(latent.contiguous().numpy().tobytes()).hexdigest()))
            del reference_vae
            _release()
        conditioning_report['referenceImages'] = reference_report
        conditioning_report['contextSha256'] = hashlib.sha256(context.detach().cpu().float().contiguous().numpy().tobytes()).hexdigest()
        conditioning_report['keyframes'] = [{'frame': k['resolved_frame_index'], 'latentShape': list(k['latent'].shape), 'latentAbsMax': float(k['latent'].abs().max())} for k in keyframes]
        # Lock-source audio drive: the source WAV is aligned to the audio clock
        # and encoded once; the sampler freezes that latent and the muxed track
        # is the source waveform itself.
        drive_samples = round(p['frames'] / 24 * 40) * 800
        drive_waveform = None
        cond_audio_latent = None
        if drive_audio_path is not None:
            drive_waveform = _pcm_waveform(drive_audio_path, drive_samples, config['ffmpeg'])
            print('H3 stage audio encode starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
            drive_vae = load_audio_vae(config['audio_vae'], device=str(device))
            cond_audio_latent = drive_vae.encode(drive_waveform)
            del drive_vae
            _release()
            if tuple(cond_audio_latent.shape) != (1, 32, 2, drive_samples // 800):
                raise RuntimeError('unexpected H3 drive audio latent shape')
            if not bool(torch.isfinite(cond_audio_latent).all()):
                raise RuntimeError('non-finite H3 drive audio latent')
        diagnostics = []
        print('H3 stage DiT load starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
        dit_loader = DiTLoader(config['model_path'], device=str(device))
        with dit_loader as model:
            print('H3 stage sampling starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
            video, audio = sample_dual_clock(model, context, tags, p['width'], p['height'], p['frames'], p['steps'], p['seed'], device=str(device), diagnostics=diagnostics, refs=refs, keyframes=keyframes,
                                             cond_audio_latent=cond_audio_latent, audio_lock=cond_audio_latent is not None)
            torch.cuda.synchronize(device)
            events = dit_loader.reader.profile_events
            io_profile = {'readBytes': dit_loader.reader.read_bytes, 'readSeconds': round(dit_loader.reader.read_seconds, 3),
                          'residentBytes': dit_loader.reader.resident_bytes, 'residentReused': dit_loader.reader.resident_reused,
                          'residentSeconds': round(dit_loader.reader.resident_seconds, 3),
                          'sampledChunks': len(events), 'sampledH2dMs': sum(e[0].elapsed_time(e[1]) for e in events),
                          'sampledDequantMs': sum(e[1].elapsed_time(e[2]) for e in events),
                          'sampledGemmMs': sum(e[2].elapsed_time(e[3]) for e in events)}
        del model, dit_loader, context, tags
        _release()
        print('H3 stage video decode starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
        video_vae = load_video_vae(config['video_vae'], device=str(device))
        frames = video_vae.decode(video)
        print('H3 decoded native frames=%d dimensions=%dx%d' % (frames.shape[0], frames.shape[2], frames.shape[1]), file=sys.stderr, flush=True)
        del video_vae, video
        _release()
        print('H3 stage audio decode starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
        if drive_waveform is not None:
            # The locked source latent carries the whole track; the muxed audio
            # is the source waveform, not a VAE round trip of it.
            if tuple(audio.shape) != tuple(cond_audio_latent.shape) or not torch.equal(audio, cond_audio_latent.to(audio.device, audio.dtype)):
                raise RuntimeError('locked audio stream drifted from the source latent')
            waveform, rate = drive_waveform, 32000
            del audio, cond_audio_latent
        else:
            audio_vae = load_audio_vae(config['audio_vae'], device=str(device))
            waveform, rate = audio_vae.decode(audio)
            del audio_vae, audio
        _release()
        print('H3 stage mux starting %.3fs' % (time.monotonic()-started), file=sys.stderr, flush=True)
        encode_mp4(frames, waveform, rate, p['fps'], staged, config['ffmpeg'])
        del frames, waveform
        result = contract.verify_and_publish(staged, task, config)
        result.update(modelVersion=Path(config['model_path']).name, sampler='dual_clock_euler/native_flow', sigmaShiftVideo=12.0, sigmaShiftAudio=3.0, parameters=p,
                      weights=weight_identity, effectivePrompt=effective_prompt, ioProfile=io_profile, conditioning=conditioning_report, samplerDiagnostics=diagnostics, elapsedSeconds=round(time.monotonic()-started, 3),
                      vramPeakAllocatedBytes=torch.cuda.max_memory_allocated(device),
                      vramPeakReservedBytes=torch.cuda.max_memory_reserved(device))
        if drive_audio_path is not None:
            with drive_audio_path.open('rb') as stream:
                drive_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            result['audioDrive'] = {'assetId': p['driveAudioAssetId'], 'sha256': drive_digest,
                                    'latentShape': [1, 32, 2, drive_samples // 800],
                                    'samples': drive_samples}
        return result
    finally:
        staged.unlink(missing_ok=True)
        _release()
