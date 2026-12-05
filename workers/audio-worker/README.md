# Offline Windows SAPI audio adapters

`audio_runtime.tts(request, config, output_root)` uses an explicitly configured, locally installed SAPI voice; no model is downloaded. The request is `{project_id, voice_id, text}`. Configuration, controlled by the worker operator, contains an absolute PowerShell executable path, an `allowed_voices` list, and optional timeout. The generated PCM WAV is checked, hashed and atomically moved into the controlled output root. The returned local `output_path` must be read and uploaded by the trusted worker; it is not a storage reference.

`audio_runtime.asr(request, manifest, config, source_root, work_root)` accepts `{project_id, asset_id, language: "zh-CN"}`. The separately trusted manifest is `{project_id, assets: {asset_id: {key, sha256}}}` and must be obtained by the worker from an authorized asset source, never from user input. Keys are relative POSIX keys beneath the exclusively worker-controlled source root. The input is copied and SHA-256 checked before recognition. ASR accepts signed 16-bit PCM WAV; an operator-configured local FFmpeg converts other supported sample rates or stereo to 16 kHz mono before recognition. It requires an operator-configured installed `recognizer_id`. Results include recognized text, confidence and recognition-engine audio positions and durations in milliseconds. Failures raise `AudioError` with a report; callers must persist it. The executable and SAPI scripts are trusted deployment code, and the worker should run restricted without network and without write access to its input root. OS voices, recognizers, licenses and availability vary; an unavailable engine fails rather than returning mock success.

These are Windows system adapters, not CosyVoice, IndexTTS2, SenseVoice or Paraformer. A local smoke test synthesized Chinese through Microsoft Huihui Desktop and transcribed the resampled output with MS-2052-80-DESK. It recognized most words but made an error; this is not a quality benchmark or M6 acceptance. The local Worker is wired to the persistent task queue and registers TTS audio in media_assets. It uses shared local storage rather than remote upload/download; user playback and broader model selection are not wired up. Speaker diarization and word-level alignment are not supported. SAPI may change audio format despite the requested format; inspect the returned audio fields. Real voice data should only be accepted from trusted controlled storage; parser and native engine isolation is a deployment responsibility.

For tests set `M6_POWERSHELL`, `M6_VOICE`, optionally `M6_RECOGNIZER` and `M6_FFMPEG`, then `py -3.12 -m unittest discover -s workers/audio-worker -p test_audio_runtime.py -v`.

## Persistent tasks

Submit `POST /api/v1/slice/tasks` with an `Idempotency-Key`: `{"projectId":"...","type":"AUDIO_TTS","parameters":{"voiceVersionId":"...","text":"..."}}` or `{"projectId":"...","type":"AUDIO_ASR","parameters":{"assetId":"..."}}`. A successful TTS task response at `GET /api/v1/slice/tasks/{id}` exposes the new `assetId` at top level; submit this ID to ASR. The ASR task result contains `assetId`, `inputSha256`, `engine`, `recognizerId`, `durationMs` and `segments` (`start_ms`, `end_ms`, `text`, `confidence`). Voice and asset ownership are checked against the project and the Worker receives a control-plane manifest. Old mock TTS route remains unavailable.

## AUDIO_SFX (MMAudio)

`workers/local-worker/sfx_infer.py` is the process boundary for MMAudio; the pipeline worker never imports torch itself. It reads one request object from stdin and writes the report to `request['report']`.

Request: `{"task": {id, projectId, attempt, parameters, inputManifest}, "config": {...}, "report": "<absolute path>"}`.
Response on success: `{"objectKey", "engine", "variant", "durationMs", "sampleRate", "channels", "sha256", "elapsedSeconds", "loadSeconds", "vramPeakAllocatedBytes", "vramPeakReservedBytes", "sourceVideo", "steps"}`. On failure the same path gets `{"error": "<type>: <message>"}` and the process exits with code 2, so the caller must read the file before deciding, never only the exit code.

Task contract (`AUDIO_SFX`), server-side whitelist is exactly these four `parameters`:

| field | type | required | range | notes |
|---|---|---|---|---|
| `prompt` | string | yes | ≤500 chars | English first; Chinese is accepted but not guaranteed |
| `seconds` | int | yes | 1–30 | target duration |
| `steps` | int | no | 1–100, default 25 | sampler steps |
| `variant` | string | no | `small_44k` / `large_44k_v2`, default `large_44k_v2` | model size |

`sourceAssetId` is validated by the control plane and turned into `task['inputs']`; the worker only reads `task['inputs']` and never parses `sourceAssetId`. Zero inputs means text-to-audio, one `kind=VIDEO` input means video-to-audio. The artifact is `audio/wav` with `durationMs`, `sampleRate`, `channels` and `engine` (`MMAudio-large_44k_v2` or `MMAudio-small_44k`) reported on the artifact, engine reported as `MMAudio-<variant>`.

Configuration lives in the `sfx` block of `config/model-selection.json` (`deployment/gpu-worker/model-selection.linux.json` for the container):

| key | meaning |
|---|---|
| `engine` | must be `mmaudio`, otherwise `AUDIO_SFX` is not advertised |
| `variant` | default model size when the task omits it |
| `python` | interpreter that can import torch and mmaudio |
| `runner` | `workers/local-worker/sfx_infer.py` |
| `weights_dir`, `ext_weights_dir` | vendored `.pth` files; must be directories |
| `hf_cache` | directory whose `hub/` holds the CLIP and bigvgan snapshots |
| `sample_rate`, `default_steps` | inference defaults |
| `variants` | per-variant `weights` / `vae` / `synchformer` file names |

The `audio` role advertises `AUDIO_SFX` only when `engine == "mmaudio"` and both files and both directories exist; a missing TTS does not suppress SFX and vice versa. Each gap is logged on startup as a separate `problems` entry.

Five traps, all verified the hard way:

1. `os.chdir(<MMAudio repo root>)` before importing — `ModelConfig` builds checkpoint paths from `./weights` and `./ext_weights`, so a different cwd silently downloads the weights into the cwd.
2. The whole inference runs inside one `torch.inference_mode()` scope. Without it bigvgan recomputes weight-norm and raises `Inference tensors cannot be saved for backward`.
3. Write with `soundfile.write(..., subtype="PCM_16")`, never `torchaudio.save` — torchaudio 2.9 saves through torchcodec, which wants FFmpeg 4–7 while the host ships 9.
4. Set `HF_HOME`, `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` so CLIP and bigvgan load from the vendored cache and the run never reaches the network.
5. The audio tensor is `(B, C, T)`; `soundfile.write` needs `(T, C)`, so index the batch and transpose.

The vendored checkpoint paths are swapped into `all_model_cfg[variant]` before `cfg.download_if_needed()`, so the upstream downloader only verifies md5 and never fetches.

Run one job by hand (payload on stdin):

```powershell
.\\.temp\\sfx-venv\\Scripts\\python.exe workers\\local-worker\\sfx_infer.py < payload.json
```

`payload.json` carries the task, the `config` block shown above plus `repo` (the MMAudio checkout), `output` (absolute `.wav` path) and optional `source` (absolute video path). Tests: `py -3.12 -m unittest discover -s workers/audio-worker -p test_sfx_runtime.py -v` (no model is loaded).

Worker environment: `M6_POWERSHELL` is the trusted executable path; `M6_SAPI_VOICES` is a JSON array of exact allowed voice names; `M6_RECOGNIZER` is the configured zh-CN recognizer ID; `M6_FFMPEG` is a trusted local executable for resampling (falls back to `M7_FFMPEG`); `STORAGE_ROOT` must refer to the same protected local storage containing source and output objects. TTS/ASR capabilities are advertised only when their relevant configuration exists. The Worker verifies stored bytes and WAV duration, but the control plane records `WORKER_REPORTED` metadata and does not independently read the file. Worker authentication currently uses the existing shared worker token; lease ownership also checks worker ID, attempt and token. Cancellation prevents completion but follows the existing Worker model: native operations may run until they return or time out, and an unregistered output file may remain. Inputs should be exclusively controlled by the Worker to prevent path races.
