import hashlib
import importlib.util
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

spec = importlib.util.spec_from_file_location('worker', Path(__file__).with_name('worker.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)

REPO = Path(__file__).resolve().parents[2]
FFMPEG = (REPO / '.temp/tools/ffmpeg/ffmpeg-9.0.2-essentials_build/bin/ffmpeg.exe').resolve()
SOURCE_MP4 = (REPO / '.temp/20261118-character-172207/storage/videos/841a2aed-c903-524c-a7f2-abe60dd90970'
              / '0a3f72b2-8d7a-4960-ba74-64a3f36527e8/1.mp4')


def sha256(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class FrameExtractTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.project = str(uuid.uuid4())
        self.clip = str(uuid.uuid4())
        self.task_id = str(uuid.uuid4())
        dest = self.root / 'videos' / self.project / self.clip
        dest.mkdir(parents=True)
        shutil.copyfile(SOURCE_MP4, dest / '1.mp4')
        self.rel = f'videos/{self.project}/{self.clip}/1.mp4'
        self.digest = sha256(dest / '1.mp4')
        self.size = (dest / '1.mp4').stat().st_size
        self.config = {'storage_root': str(self.root), 'ffmpeg': str(FFMPEG)}

    def tearDown(self):
        self.folder.cleanup()

    def task(self, **overrides):
        asset = {'objectKey': self.rel, 'sha256': self.digest, 'sizeBytes': self.size, 'mediaType': 'video/mp4'}
        asset.update(overrides.pop('asset', {}))
        task = {'projectId': self.project, 'id': self.task_id, 'attempt': 1,
                'parameters': {'sourceAssetId': self.clip, 'position': 'LAST'},
                'inputManifest': {'projectId': self.project, 'assets': {self.clip: asset}}}
        task['parameters'].update(overrides.pop('parameters', {}))
        task.update(overrides)
        return task

    def test_extracts_last_frame_and_publishes(self):
        result = worker.frame_extract(self.task(), self.config)
        self.assertEqual(result['objectKey'], f'assets/{self.project}/{self.task_id}/1.png')
        self.assertEqual(result['mediaType'], 'image/png')
        self.assertEqual(result['width'], 288)
        self.assertEqual(result['height'], 512)
        self.assertEqual(result['modelVersion'], 'ffmpeg-frame-extract')
        self.assertEqual(result['parameters'], {'sourceAssetId': self.clip, 'position': 'LAST'})
        published = self.root / 'assets' / self.project / self.task_id / '1.png'
        self.assertTrue(published.is_file())
        self.assertEqual(result['sha256'], sha256(published))
        self.assertEqual(result['sizeBytes'], published.stat().st_size)

    def test_refuses_overwrite(self):
        worker.frame_extract(self.task(), self.config)
        with self.assertRaises(worker.WorkerError):
            worker.frame_extract(self.task(), self.config)

    def test_rejects_first_position(self):
        with self.assertRaises(worker.WorkerError):
            worker.frame_extract(self.task(parameters={'position': 'FIRST'}), self.config)

    def test_rejects_sha_mismatch(self):
        with self.assertRaises(worker.WorkerError):
            worker.frame_extract(self.task(asset={'sha256': 'f' * 64}), self.config)

    def test_rejects_non_video_media(self):
        with self.assertRaises(worker.WorkerError):
            worker.frame_extract(self.task(asset={'mediaType': 'image/png'}), self.config)


if __name__ == '__main__':
    unittest.main()
