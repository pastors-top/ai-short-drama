import copy
import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from ffmpeg_runner import RenderError, digest, render


FFMPEG = os.environ.get('M7_FFMPEG')
FFPROBE = os.environ.get('M7_FFPROBE')


@unittest.skipUnless(FFMPEG and FFPROBE, 'set M7_FFMPEG and M7_FFPROBE')
class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.assets = self.root / 'assets'; self.assets.mkdir()
        self.output = self.root / 'output'; self.output.mkdir()
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=25:duration=2', '-c:v', 'libx264', str(self.assets / 'video.mp4')], check=True)
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-c:a', 'pcm_s16le', str(self.assets / 'audio.wav')], check=True)
        project, version, video, audio = (str(uuid.uuid4()) for _ in range(4))
        self.snapshot = {'project_id': project, 'timeline_version_id': version, 'width': 160, 'height': 120, 'fps': 25, 'sample_rate': 48000, 'clips': [
            {'asset_id': video, 'kind': 'VIDEO', 'source_in_ms': 0, 'source_out_ms': 2000, 'timeline_start_ms': 0},
            {'asset_id': audio, 'kind': 'AUDIO', 'source_in_ms': 0, 'source_out_ms': 2000, 'timeline_start_ms': 0}]}
        self.manifest = {'project_id': project, 'timeline_version_id': version, 'assets': {
            video: {'key': 'video.mp4', 'sha256': digest(self.assets / 'video.mp4')},
            audio: {'key': 'audio.wav', 'sha256': digest(self.assets / 'audio.wav')}}}

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, snapshot=None, manifest=None):
        return render(snapshot or self.snapshot, manifest or self.manifest, self.assets, self.output, FFMPEG)

    def test_real_mp4_and_sha(self):
        result = self.call()
        path = Path(result['output_path'])
        self.assertEqual(result['sha256'], digest(path))
        probe = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
        self.assertEqual({x['codec_name'] for x in probe['streams']}, {'h264', 'aac'})
        self.assertAlmostEqual(float(probe['format']['duration']), 2.0, delta=0.12)
        self.assertTrue(result['command'])
        self.assertIn('ffmpeg version', result['ffmpeg_version'])

    def test_rejects_traversal_mismatch_and_unsupported(self):
        asset = self.snapshot['clips'][0]['asset_id']
        for key in ('../outside.mp4', '/outside.mp4', 'C:/outside.mp4', 'x\\outside.mp4'):
            manifest = copy.deepcopy(self.manifest); manifest['assets'][asset]['key'] = key
            with self.assertRaises(RenderError): self.call(manifest=manifest)
        manifest = copy.deepcopy(self.manifest); manifest['assets'][asset]['sha256'] = '0' * 64
        with self.assertRaises(RenderError): self.call(manifest=manifest)
        snapshot = copy.deepcopy(self.snapshot); snapshot['clips'][0]['kind'] = 'SUBTITLE'
        with self.assertRaises(RenderError): self.call(snapshot=snapshot)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_ffmpeg_failure_is_failure_with_log(self):
        (self.assets / 'video.mp4').write_bytes(b'not video')
        asset = self.snapshot['clips'][0]['asset_id']
        self.manifest['assets'][asset]['sha256'] = digest(self.assets / 'video.mp4')
        with self.assertRaises(RenderError) as caught: self.call()
        self.assertEqual(caught.exception.report['status'], 'FAILED')
        self.assertTrue(caught.exception.report['stderr'])
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == '__main__': unittest.main()
