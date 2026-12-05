# SPDX-License-Identifier: GPL-3.0-or-later
# res_multistep adapted from ComfyUI comfy/k_diffusion/sampling.py, GPL-3.0-or-later.
"""Joint H3 flow sampler with deterministic second-order RES multistep."""
import sys
import torch


def sigma_schedule(steps, shift=12.0):
    if not 1 <= steps <= 100: raise ValueError('invalid sampling steps')
    # Discrete simple schedule: choose from 1000 linearly spaced base times.
    base = torch.tensor([(1000 - int(i * 1000 / steps))/1000 for i in range(steps)] + [0.0], dtype=torch.float32)
    return shift * base / (1 + (shift - 1) * base)


@torch.inference_mode()
def sample(model, context, tags, width, height, frames, steps, seed, device='cuda', keyframes=None, diagnostics=None):
    if frames < 5 or frames % 17 != 5: raise ValueError('frame count must be 17k+5')
    video_t = 2 + ((frames-5)//17)*5
    audio_t = round(frames / 24 * 40)
    generator = torch.Generator(device='cpu').manual_seed(seed)
    video = torch.randn((1, 24, video_t, height//16, width//16), generator=generator, dtype=torch.float32).to(device)
    audio = torch.randn((1, 32, 2, audio_t), generator=generator, dtype=torch.float32).to(device)
    context = context.to(device=device, dtype=torch.bfloat16)
    tags = tags.to(device=device)
    payload = {'text_token_tags': tags, 'seed': seed, 'audio_scale': 4.0}
    if keyframes:
        payload['keyframes'] = keyframes
        payload['cond_video_latents'] = [kf['latent'] for kf in keyframes]
    sigmas = sigma_schedule(steps).to(device)
    # Denoised x0 = x - sigma * velocity (CONST flow model).
    # The deterministic RES multistep coefficients below mirror the upstream
    # sampler with eta=0.  Treat the two latent streams as one packed vector.
    old_denoised = None
    old_sigma_down = None
    for i in range(steps):
        sigma = sigmas[i]
        velocity = model([video, audio], sigma.view(1)*1000, context,
                         {'sample_sigmas': sigmas}, minimax_payload=payload)
        if any(not bool(torch.isfinite(x).all()) for x in velocity):
            raise RuntimeError('non-finite H3 velocity at step %d' % (i+1))
        values = [float(x.abs().max()) for x in velocity]
        if diagnostics is not None: diagnostics.append({'step': i+1, 'sigma': float(sigma), 'videoVelocityAbsMax': values[0], 'audioVelocityAbsMax': values[1]})
        print('H3 step %d/%d sigma=%.6f velocity_absmax=(%.4g, %.4g)' % (i+1, steps, sigma, *values), file=sys.stderr, flush=True)
        states = [video, audio]
        denoised = [x - sigma * v for x, v in zip(states, velocity)]
        sigma_down = sigmas[i+1]
        if float(sigma_down) == 0.0 or old_denoised is None:
            states = [x + v * (sigma_down-sigma) for x, v in zip(states, velocity)]
        else:
            t, t_old, t_next, t_prev = (-z.log() for z in (sigma, old_sigma_down, sigma_down, sigmas[i-1]))
            h = t_next - t
            c2 = (t_prev-t_old)/h
            phi1 = torch.expm1(-h)/(-h)
            phi2 = (phi1-1)/(-h)
            b1 = torch.nan_to_num(phi1-phi2/c2, nan=0.0)
            b2 = torch.nan_to_num(phi2/c2, nan=0.0)
            states = [torch.exp(-h)*x+h*(b1*d+b2*old) for x,d,old in zip(states,denoised,old_denoised)]
        if any(not bool(torch.isfinite(x).all()) for x in states):
            raise RuntimeError('non-finite H3 latent at step %d' % (i+1))
        video, audio = states
        old_denoised, old_sigma_down = denoised, sigma_down

    return video, audio / 4.0


def native_flow_schedule(steps, shift=12.0):
    """T8 shifted uniform flow grid, including both endpoints."""
    if not 1 <= steps <= 100 or shift <= 0:
        raise ValueError('invalid native flow schedule')
    base = torch.linspace(1.0, 0.0, steps + 1, dtype=torch.float32)
    return shift * base / (1.0 + (shift - 1.0) * base)


@torch.inference_mode()
def sample_dual_clock(model, context, tags, width, height, frames, steps, seed, device='cuda', diagnostics=None, refs=None, keyframes=None, cond_audio_latent=None, audio_lock=False):
    """Independent T8 full-noise T2VA path; raw video/audio velocity Euler."""
    if frames < 5 or frames % 17 != 5:
        raise ValueError('frame count must be 17k+5')
    video_t = 2 + ((frames - 5) // 17) * 5
    audio_t = round(frames / 24 * 40)
    if audio_lock:
        # Lock-source mode: the audio stream starts from the encoded source
        # latent and is frozen by a zero velocity mask every step, so the
        # sampled audio equals the source latent exactly. Only the video
        # branch is denoised.
        if cond_audio_latent is None:
            raise ValueError('audio_lock requires cond_audio_latent')
        expected = (1, 32, 2, audio_t)
        if tuple(cond_audio_latent.shape) != expected:
            raise ValueError('cond_audio_latent must be %s, got %s' % (expected, tuple(cond_audio_latent.shape)))
    generator = torch.Generator(device='cpu').manual_seed(seed)
    video = torch.randn((1, 24, video_t, height//16, width//16), generator=generator, dtype=torch.float32).to(device)
    if audio_lock:
        audio = cond_audio_latent.to(device=device, dtype=torch.float32)
    else:
        audio = torch.randn((1, 32, 2, audio_t), generator=generator, dtype=torch.float32).to(device)
    context = context.to(device=device, dtype=torch.bfloat16)
    tags = tags.to(device=device)
    sigmas = native_flow_schedule(steps, 12.0).to(device)
    from .model import time_shift_sigma
    audio_sigmas = time_shift_sigma(sigmas, 12.0, 3.0)
    options = {'sample_sigmas': sigmas, 'minimax_h3_sigma_shift_video': 12.0, 'minimax_h3_sigma_shift_audio': 3.0}
    payload = {'text_token_tags': tags, 'seed': seed, 'audio_scale': 1.0}
    if refs and keyframes:
        raise ValueError('hybrid reference and keyframe conditioning is not supported')
    if refs:
        payload['refs'] = refs
        visual = [r['latent'] for r in refs if r.get('kind') in ('image', 'video', 'video_audio')]
        if visual:
            payload['cond_video_latents'] = visual
    if keyframes:
        payload['keyframes'] = keyframes
        payload['cond_video_latents'] = [frame['latent'] for frame in keyframes]
    extra = {}
    if audio_lock:
        # The audio rows are pinned to the conditioning timestep by
        # audio_denoise_mask=0 (model.py:686-694), so the audio velocity stays
        # zero and the source latent is preserved element for element. The
        # source is also published as a ref_audio segment (the upstream
        # add_source_as_reference default), whose rt*2 rows are filled from
        # cond_audio_latents; both must be supplied together or the layout
        # row count and the cond audio rows disagree.
        ref_list = list(payload.get('refs') or [])
        if not any(r.get('kind') == 'audio' for r in ref_list):
            ref_list.append({'kind': 'audio', 'ref_audio_t': audio_t})
        payload['refs'] = ref_list
        payload['cond_audio_latents'] = [cond_audio_latent]
        payload['audio_cond_noise_aug'] = 1.0
        extra['audio_denoise_mask'] = torch.zeros_like(audio)
    for i in range(steps):
        sigma, audio_sigma = sigmas[i], audio_sigmas[i]
        velocity = model([video, audio], sigma.view(1)*1000, context, options, minimax_payload=payload, **extra)
        if any(not bool(torch.isfinite(x).all()) for x in velocity):
            raise RuntimeError('non-finite H3 velocity at step %d' % (i+1))
        values = [float(x.abs().max()) for x in velocity]
        if diagnostics is not None:
            diagnostics.append({'step': i+1, 'sigmaVideo': float(sigma), 'sigmaAudio': float(audio_sigma), 'videoVelocityAbsMax': values[0], 'audioVelocityAbsMax': values[1]})
        print('H3 dual-clock step %d/%d sigma=(%.6f, %.6f) velocity_absmax=(%.4g, %.4g)' % (i+1, steps, sigma, audio_sigma, *values), file=sys.stderr, flush=True)
        video = video + velocity[0] * (sigmas[i+1] - sigma)
        audio = audio + velocity[1] * (audio_sigmas[i+1] - audio_sigma)
        if not bool(torch.isfinite(video).all()) or not bool(torch.isfinite(audio).all()):
            raise RuntimeError('non-finite H3 latent at step %d' % (i+1))
    return video, audio
