# MiniMax H3 local video adapter

This adapter uses the independent `workers/native-h3` PyTorch package. It does not
launch ComfyUI, import ComfyUI modules or fall back to Wan. The operator selection
in `config/model-selection.json` owns all checkpoint, tokenizer and Python paths.

Task parameters: prompt, width, height, frames, fps, steps, seed, and optional
firstFrameAssetId / lastFrameAssetId. The server alone builds the top-level inputManifest.
Only verified same-project PNG assets from the same local worker can condition a
task. First frame uses resize; last frame uses centered cover crop. Images enter
both Qwen3-VL visual conditioning and the video VAE keyframe path.

The child process writes to private attempt staging. The adapter requires one
24-fps video stream and one audio stream, expected dimensions/frame count/duration,
full FFmpeg decode and SHA-256 before publishing. Output publication refuses overwrite.
The parent keeps its lease alive and terminates the child process tree on cancellation
or timeout. Default timeout is two hours; it is not an estimate of generation speed.

The profile is `NATIVE_READY` after a real 288×512 / 124-frame / 4-step
FL2VA sample and the HTTP task lifecycle passed. The local worker caps frames
at 124 and area at 193536 pixels. See H3_ADAPTER.md for measured resource use,
SSD cache timing and visual-quality limits.

Run contract tests with H3_TEST_FFMPEG / H3_TEST_FFPROBE set to local binaries:
`python -m unittest discover -s workers/video-worker -p "test_*.py"`.
