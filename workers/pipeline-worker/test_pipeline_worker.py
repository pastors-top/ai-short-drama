import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import image
import media
from providers import base

FFMPEG = os.environ.get('FFMPEG') or shutil.which('ffmpeg')
FFPROBE = os.environ.get('FFPROBE') or shutil.which('ffprobe')


class FakeControl:
    def place(self, asset, destination):
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(asset['path'], destination)
        return destination


def task(type_, parameters, inputs=()):
    return {'id': str(uuid.uuid4()), 'projectId': str(uuid.uuid4()), 'type': type_, 'attempt': 1,
            'leaseToken': str(uuid.uuid4()), 'parameters': parameters, 'inputs': list(inputs)}


@unittest.skipUnless(FFMPEG and FFPROBE, 'ffmpeg/ffprobe not available')
class MediaJobs(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.config = {'ffmpeg': FFMPEG, 'ffprobe': FFPROBE, 'timeout': 120}
        self.clip = self.dir / 'clip.mp4'
        subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=24:duration=2',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-shortest', '-pix_fmt', 'yuv420p',
                        str(self.clip)], check=True)
        self.voice = self.dir / 'voice.wav'
        subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=1',
                        '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(self.voice)], check=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def work(self, name):
        path = self.dir / name
        path.mkdir()
        return path

    def test_frame_extract_picks_requested_frame(self):
        asset = {'id': str(uuid.uuid4()), 'path': self.clip, 'frames': 48}
        files, artifacts = media.frame(task('FRAME_EXTRACT', {'sourceAssetId': asset['id'], 'frameIndex': -1}, [asset]),
                                       FakeControl(), self.config, self.work('f'), lambda: False)
        self.assertEqual(artifacts[0]['metadata']['frameIndex'], 47)
        self.assertEqual((artifacts[0]['width'], artifacts[0]['height']), (320, 240))
        self.assertTrue(files[0].read_bytes().startswith(b'\x89PNG'))

    def test_render_trims_pads_and_mixes(self):
        video = {'id': str(uuid.uuid4()), 'path': self.clip, 'frames': 48, 'metadata': {'hasAudio': True}}
        silent = {'id': str(uuid.uuid4()), 'path': self.clip, 'frames': 48, 'metadata': {'hasAudio': False}}
        voice = {'id': str(uuid.uuid4()), 'path': self.voice}
        params = {'width': 360, 'height': 640, 'clipAudio': True,
                  'clips': [{'assetId': video['id'], 'inFrame': 0, 'outFrame': 24}, {'assetId': silent['id']}],
                  'audio': [{'assetId': voice['id'], 'startMs': 500}]}
        files, artifacts = media.render(task('CANVAS_RENDER', params, [video, silent, voice]), FakeControl(),
                                        self.config, self.work('r'), lambda: False)
        self.assertEqual((artifacts[0]['width'], artifacts[0]['height']), (360, 640))
        self.assertEqual(artifacts[0]['frames'], 72)
        self.assertAlmostEqual(artifacts[0]['durationMs'], 3000, delta=100)


class FakeProvider(base.ImageProvider):
    def __init__(self, source, status='succeeded'):
        self.source, self.status, self.submits, self.balances = source, status, 0, [Decimal('10'), Decimal('9')]

    def balance(self):
        return self.balances.pop(0) if self.balances else Decimal('9')

    def submit(self, request):
        self.submits += 1
        return {'threadId': 't', 'runId': 'r'}

    def poll(self, handle, download_dir):
        download_dir.mkdir(parents=True, exist_ok=True)
        target = download_dir / 'out.jpeg'
        shutil.copyfile(self.source, target)
        return base.PollResult(self.status, [target] if self.status == 'succeeded' else [], 'boom')


class ImageJob(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.dir = Path(tempfile.mkdtemp())
        self.jpeg = self.dir / 'src.jpeg'
        Image.new('RGB', (90, 160), (10, 20, 30)).save(self.jpeg, format='JPEG')
        self.config = {'state_dir': str(self.dir / 'state'), 'image_providers': {'providers': {'fake': {'poll_seconds': 0}}}}
        self.params = {'provider': 'fake', 'model': 'm', 'prompt': '原样提示词', 'ratio': '9:16', 'resolution': '3K',
                       'count': 1, 'estimatedCredits': 1}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_job(self, provider, t):
        original = image.load
        image.load = lambda name, settings: provider
        try:
            workspace = self.dir / 'w' / t['id']
            workspace.mkdir(parents=True, exist_ok=True)
            return image.generate(t, FakeControl(), self.config, workspace, lambda: False)
        finally:
            image.load = original

    def test_success_converts_to_png_and_records_balances(self):
        provider = FakeProvider(self.jpeg)
        files, artifacts, evidence = self.run_job(provider, task('IMAGE_GENERATE', self.params))
        self.assertTrue(files[0].read_bytes().startswith(b'\x89PNG'))
        self.assertEqual((artifacts[0]['width'], artifacts[0]['height'], artifacts[0]['metadata']['originalFormat']), (90, 160, 'JPEG'))
        self.assertEqual((evidence['balanceBefore'], evidence['balanceAfter']), (10.0, 9.0))

    def test_failure_carries_evidence(self):
        with self.assertRaises(image.ImageJobError) as caught:
            self.run_job(FakeProvider(self.jpeg, 'failed'), task('IMAGE_GENERATE', self.params))
        self.assertEqual(caught.exception.evidence['balanceBefore'], 10.0)
        self.assertEqual(caught.exception.evidence['runId'], 'r')

    def test_retry_resumes_instead_of_resubmitting(self):
        t = task('IMAGE_GENERATE', self.params)
        record = Path(self.config['state_dir']) / 'image-submissions' / (t['id'] + '.json')
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({'threadId': 't', 'runId': 'r', 'balanceBefore': 10.0}), encoding='utf-8')
        provider = FakeProvider(self.jpeg)
        _, _, evidence = self.run_job(provider, t)
        self.assertEqual(provider.submits, 0)
        self.assertTrue(evidence['resumed'])


if __name__ == '__main__':
    unittest.main()
