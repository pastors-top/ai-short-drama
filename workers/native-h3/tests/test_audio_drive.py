"""CPU checks for source-audio lipsync: encoder shape, round trip and lock mask."""
import math
import sys
import tempfile
import uuid
from pathlib import Path
import torch
from native_h3.vae import AudioVAE
from native_h3.sampler import sample_dual_clock


SAMPLE_RATE = 32000
SAMPLES = 165600  # 5.175 s -> 207 latent frames at 40 frames per second


class FakeAudioEncoder:
    """Linear stand-in for MiniMaxH3AudioVAE: one latent frame per 800 samples."""

    sample_rate = SAMPLE_RATE

    def encode(self, wave):
        # [B,2,T] -> [B,32,2,T//800], mirroring MiniMaxH3AudioVAE.encode
        steps = wave.shape[-1] // 800
        frames = torch.stack([wave[..., i*800:(i+1)*800].mean(dim=-1) for i in range(steps)], dim=-1)
        return frames.unsqueeze(1).repeat(1, 32, 1, 1)

    def decode(self, z):
        # z [1,32,1,T] -> [1,1,T*800], one single-channel waveform per latent frame
        return z[:, :1].repeat(1, 1, 1, 800).reshape(1, 1, -1)


def sine(seconds=SAMPLES / SAMPLE_RATE):
    t = torch.arange(int(seconds * SAMPLE_RATE), dtype=torch.float32) / SAMPLE_RATE
    left = 0.5 * torch.sin(2 * math.pi * 220 * t)
    right = 0.5 * torch.sin(2 * math.pi * 330 * t)
    return torch.stack([left, right], dim=0).unsqueeze(0), t.numel()


def test_audio_vae_encode_shape():
    waveform, samples = sine()
    assert samples == SAMPLES
    with tempfile.TemporaryDirectory() as temp:
        vae = AudioVAE(FakeAudioEncoder(), 'cpu', torch.float32)
        latent = vae.encode(waveform)
        assert list(latent.shape) == [1, 32, 2, 207], latent.shape
        decoded, rate = vae.decode(latent)
        assert rate == SAMPLE_RATE, rate
        assert decoded.shape == (1, 2, 207 * 800), decoded.shape
        # The entry point returns CPU float32 and never echoes the input tensor.
        assert latent.dtype == torch.float32 and latent.device.type == 'cpu'
        assert latent.data_ptr() != waveform.data_ptr()
        with torch.inference_mode():
            try:
                vae.encode(torch.zeros(1, 1, 800))
            except ValueError as exc:
                assert '[1,2,T]' in str(exc), exc
            else:
                raise AssertionError('mono waveform accepted')
            try:
                vae.encode(torch.zeros(1, 2, 799))
            except ValueError as exc:
                assert '800' in str(exc), exc
            else:
                raise AssertionError('short waveform accepted')
    print('PASS audio encode shape [1,32,2,207] and decode 165600 samples')


def test_audio_encode_roundtrip_duration():
    waveform, samples = sine()
    vae = AudioVAE(FakeAudioEncoder(), 'cpu', torch.float32)
    latent = vae.encode(waveform)
    decoded, _ = vae.decode(latent)
    # Frame quantisation is exact for a full frame count: 207 * 800 == 165600.
    assert decoded.shape[-1] == samples == latent.shape[-1] * 800
    # A trailing partial frame is zero padded and then dropped, so the returned
    # latent length is floor(T/800); decoding it can only lose that remainder,
    # which is strictly less than 800 samples (one hop).
    for extra in (1, 399, 799):
        tail = torch.zeros(1, 2, 800 + extra)
        tail[..., :] = waveform[..., :1]
        tail_latent = vae.encode(tail)
        assert list(tail_latent.shape) == [1, 32, 2, 1], (extra, tail_latent.shape)
        assert abs(tail_latent.shape[-1] * 800 - tail.shape[-1]) <= 800
    print('PASS encode/decode round trip keeps %d samples (frame exact)' % samples)


class FixedVelocity:
    """Records the payload/mask it is called with and returns a constant velocity.

    The audio term is masked exactly like MiniMaxH3Model.forward does when
    audio_denoise_mask is supplied (model.py:626), so a zero mask means the
    audio velocity really is zero.
    """

    def __init__(self):
        self.masks = []
        self.payloads = []

    def __call__(self, state, timestep, context, options, minimax_payload, audio_denoise_mask=None):
        self.masks.append(audio_denoise_mask)
        self.payloads.append(dict(minimax_payload))
        audio = torch.full_like(state[1], 0.75)
        if audio_denoise_mask is not None:
            audio = audio * audio_denoise_mask
        return [torch.full_like(state[0], 0.25), audio]


def drive_latent(frames):
    t = torch.arange(round(frames / 24 * 40), dtype=torch.float32)
    base = torch.sin(t * 0.11)
    return base.view(1, 1, 1, -1).repeat(1, 32, 2, 1).contiguous().float()


def test_lock_source_keeps_audio_latent():
    frames = 22  # audio frames = round(22/24*40) = 37
    source = drive_latent(frames)
    assert list(source.shape) == [1, 32, 2, 37], source.shape
    locked = FixedVelocity()
    _, audio_locked = sample_dual_clock(locked, torch.zeros(1, 2, 5120),
                                        torch.ones(2, dtype=torch.long), 32, 32, frames, 3, 7,
                                        device='cpu', cond_audio_latent=source, audio_lock=True)
    assert torch.equal(audio_locked, source), (audio_locked - source).abs().max()
    # A zero mask pinned to the audio latent shape locks the stream, and the
    # source is published as a ref_audio reference (add_source_as_reference)
    # whose rows are filled from cond_audio_latents; the two must agree.
    assert len(locked.masks) == 3
    assert all(m is not None and float(m.abs().max()) == 0.0 for m in locked.masks)
    assert all(m.shape == source.shape for m in locked.masks)
    for p in locked.payloads:
        assert p['cond_audio_latents'][0] is source, p['cond_audio_latents'][0].data_ptr()
        assert p['audio_cond_noise_aug'] == 1.0, p['audio_cond_noise_aug']
        assert any(r.get('kind') == 'audio' and r.get('ref_audio_t') == round(frames / 24 * 40)
                   for r in p['refs']), p['refs']

    free = FixedVelocity()
    _, audio_free = sample_dual_clock(free, torch.zeros(1, 2, 5120), torch.ones(2, dtype=torch.long),
                                      32, 32, frames, 3, 7, device='cpu')
    assert audio_free.shape == source.shape
    assert not torch.equal(audio_free, source)
    assert all(m is None for m in free.masks)
    assert all('cond_audio_latents' not in p and 'audio_cond_noise_aug' not in p for p in free.payloads)

    for bad, message in ((None, 'cond_audio_latent'), (torch.zeros(1, 32, 2, 36), 'must be')):
        try:
            sample_dual_clock(FixedVelocity(), torch.zeros(1, 2, 5120), torch.ones(2, dtype=torch.long),
                              32, 32, frames, 1, 7, device='cpu', cond_audio_latent=bad, audio_lock=True)
        except ValueError as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError('audio_lock accepted %r' % (None if bad is None else tuple(bad.shape),))
    print('PASS lock-source audio equals the source latent under a zero mask')


def test_contract_drive_audio_whitelist():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'video-worker'))
    from h3_contract import VideoError, validate_task
    base = {'prompt': 'a boy speaks', 'width': 256, 'height': 128, 'frames': 22,
            'fps': 24, 'steps': 8, 'seed': 1}
    task = {'projectId': str(uuid.uuid4()), 'id': str(uuid.uuid4()), 'attempt': 1,
            'parameters': dict(base, driveAudioAssetId=str(uuid.uuid4()))}
    assert validate_task(task)[3]['driveAudioAssetId'] == task['parameters']['driveAudioAssetId']
    for value in ('drive-audio', '', 7):
        broken = {'projectId': task['projectId'], 'id': task['id'], 'attempt': 1,
                  'parameters': dict(base, driveAudioAssetId=value)}
        try:
            validate_task(broken)
        except VideoError as exc:
            assert 'canonical UUID' in str(exc), exc
        else:
            raise AssertionError('accepted driveAudioAssetId=%r' % (value,))
    both = {'projectId': task['projectId'], 'id': task['id'], 'attempt': 1,
            'parameters': dict(base, driveAudioAssetId=str(uuid.uuid4()),
                               referenceImages=[{'assetId': str(uuid.uuid4()), 'sha256': '0' * 64,
                                                 'role': 'character', 'label': 'boy'}])}
    # Drive audio and reference images use independent conditioning segments
    # (cond_audio_latents vs cond_video_latents), so they may coexist.
    mixed = validate_task(both)[3]
    assert mixed['driveAudioAssetId'] == both['parameters']['driveAudioAssetId']
    assert mixed['referenceImages'] == both['parameters']['referenceImages']
    print('PASS contract whitelist, canonical UUID and coexisting drive audio with reference images')


if __name__ == '__main__':
    test_audio_vae_encode_shape()
    test_audio_encode_roundtrip_duration()
    test_lock_source_keeps_audio_latent()
    test_contract_drive_audio_whitelist()
    print('PASS audio drive')
