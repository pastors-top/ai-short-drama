import tempfile
import hashlib
import os
import shutil
import subprocess
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from h3_contract import VideoError, validate_task, verify_and_publish, verified_frame_images


def task():
    return {'projectId': str(uuid.uuid4()), 'id': str(uuid.uuid4()), 'attempt': 1,
            'parameters': {'prompt': 'A cat', 'width': 256, 'height': 128,
                           'frames': 5, 'fps': 24, 'steps': 20, 'seed': 1}}


class ContractTests(unittest.TestCase):
    def test_valid_and_invalid_task_boundaries(self):
        t = task()
        self.assertEqual(validate_task(t)[3]['frames'], 5)
        for name, value in [('fps', 8), ('frames', 9), ('width', 144), ('seed', True),
                            ('firstFrame', '../../secret')]:
            t = task(); t['parameters'][name] = value
            with self.subTest(name=name), self.assertRaises(VideoError):
                validate_task(t)

    def test_reject_missing_audio_and_do_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); t = task(); source = root / '.video-staging' / t['projectId'] / t['id'] / str(t['attempt']) / 'output.mp4'; source.parent.mkdir(parents=True); source.write_bytes(b'not a video')
            probe = root / 'ffprobe'; probe.touch(); ffmpeg = root / 'ffmpeg'; ffmpeg.touch()
            class Result:
                stdout = b'{"streams":[{"codec_type":"video"}],"format":{}}'
            with patch('h3_contract.subprocess.run', return_value=Result()):
                with self.assertRaisesRegex(VideoError, 'one video and one audio'):
                    verify_and_publish(source, t, {'storage_root': tmp, 'ffprobe': probe, 'ffmpeg': ffmpeg})
            self.assertFalse((root / 'videos').exists())


class FrameManifestTests(unittest.TestCase):
    def test_verified_png_and_cross_project_or_hash_rejected(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); t = task(); asset = str(uuid.uuid4())
            t['parameters']['firstFrameAssetId'] = asset
            image_path = root / 'assets' / t['projectId'] / str(uuid.uuid4()) / '1.png'
            image_path.parent.mkdir(parents=True)
            Image.new('RGB', (40, 30), 'red').save(image_path)
            data = image_path.read_bytes()
            item = {'objectKey': image_path.relative_to(root).as_posix(), 'sizeBytes': len(data),
                    'sha256': hashlib.sha256(data).hexdigest(), 'mediaType': 'image/png'}
            t['inputManifest'] = {'projectId': t['projectId'], 'assets': {asset:item}}
            self.assertEqual(verified_frame_images(t, root)['firstFrameAssetId'].size, (40, 30))
            item['sha256'] = '0'*64
            with self.assertRaisesRegex(VideoError, 'hash mismatch'): verified_frame_images(t, root)
            item['sha256'] = hashlib.sha256(data).hexdigest()
            t['inputManifest']['projectId'] = str(uuid.uuid4())
            with self.assertRaisesRegex(VideoError, 'project frame manifest'): verified_frame_images(t, root)
            t['inputManifest']['projectId'] = t['projectId']
            item['objectKey'] = item['objectKey'].replace(t['projectId'], str(uuid.uuid4()))
            with self.assertRaisesRegex(VideoError, 'asset metadata'): verified_frame_images(t, root)
            item['objectKey'] = image_path.relative_to(root).as_posix()
            folder = image_path.parent
            moved = root / 'other-assets'
            folder.rename(moved)
            if os.name == 'nt':
                subprocess.run(['cmd', '/c', 'mklink', '/J', str(folder), str(moved)], check=True, capture_output=True)
            else:
                folder.symlink_to(moved, target_is_directory=True)
            with self.assertRaisesRegex(VideoError, 'link in frame asset path'):
                verified_frame_images(t, root)
            if os.name == 'nt': folder.rmdir()
            else: folder.unlink()


@unittest.skipUnless(os.environ.get('H3_TEST_FFMPEG') and os.environ.get('H3_TEST_FFPROBE'), 'set H3_TEST_FFMPEG and H3_TEST_FFPROBE')
class RealMediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.t = task(); self.t['parameters']['frames'] = 22
        self.config = {'storage_root': self.root, 'ffprobe': os.environ['H3_TEST_FFPROBE'], 'ffmpeg': os.environ['H3_TEST_FFMPEG']}
        self.stage = self.root / '.video-staging' / self.t['projectId'] / self.t['id'] / '1'
        self.stage.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def fixture(self, name, fps=24, audio=True):
        output = self.stage / name
        cmd = [self.config['ffmpeg'], '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=size=256x128:rate={fps}']
        if audio:
            cmd += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=32000', '-c:a', 'aac']
        cmd += ['-frames:v', '22', '-t', str(22/fps), '-c:v', 'mpeg4', '-y', str(output)]
        subprocess.run(cmd, check=True, capture_output=True)
        return output

    def test_valid_publish_and_no_overwrite(self):
        source = self.fixture('valid.mp4')
        result = verify_and_publish(source, self.t, self.config)
        dest = self.root / result['objectKey']
        self.assertTrue(dest.is_file())
        self.assertEqual(result['sizeBytes'], source.stat().st_size)
        self.assertEqual(result['durationMs'], 917)
        with self.assertRaises(FileExistsError):
            verify_and_publish(source, self.t, self.config)
        self.assertEqual(dest.read_bytes(), source.read_bytes())

    def test_reject_audio_missing_and_wrong_fps(self):
        for name, fps, audio in [('silent.mp4', 24, False), ('slow.mp4', 12, True)]:
            with self.subTest(name=name), self.assertRaises(VideoError):
                verify_and_publish(self.fixture(name, fps, audio), self.t, self.config)
        self.assertFalse((self.root / 'videos').exists())

    def test_reject_cross_project_and_link(self):
        source = self.fixture('valid.mp4')
        other = task(); other['parameters']['frames'] = 22
        with self.assertRaisesRegex(VideoError, 'invalid staged output'):
            verify_and_publish(source, other, self.config)
        # Windows junctions need no symlink privilege and are reparse points too.
        moved = self.root / 'other-project-output'
        self.stage.rename(moved)
        if os.name == 'nt':
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(self.stage), str(moved)], check=True, capture_output=True)
        else:
            self.stage.symlink_to(moved, target_is_directory=True)
        with self.assertRaisesRegex(VideoError, 'link in staging'):
            verify_and_publish(self.stage / 'valid.mp4', self.t, self.config)
        # Remove the junction itself, never recursively traverse its target.
        if os.name == 'nt':
            self.stage.rmdir()
        else:
            self.stage.unlink()
        self.assertFalse((self.root / 'videos').exists())


if __name__ == '__main__':
    unittest.main()


def test_positive_only_prompt():
    from h3_contract import positive_prompt
    assert positive_prompt('empty walls. Avoid: grain, shovel') == 'empty walls.'
    assert positive_prompt('boy in an empty room') == 'boy in an empty room'
