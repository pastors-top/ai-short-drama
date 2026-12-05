import os
import tempfile
import unittest
import uuid
import wave
from pathlib import Path
from audio_runtime import AudioError, asr, sha256, tts, wav_info

POWERSHELL = os.environ.get('M6_POWERSHELL')
VOICE = os.environ.get('M6_VOICE')

class AudioTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = str(uuid.uuid4())
        self.config = {'powershell': POWERSHELL or 'missing', 'allowed_voices': [VOICE or 'missing'], 'recognizer_id': 'missing'}
    def tearDown(self): self.temp.cleanup()

    @unittest.skipUnless(POWERSHELL and VOICE, 'set M6_POWERSHELL and M6_VOICE')
    def test_real_chinese_sapi_wav(self):
        result = tts({'project_id': self.project, 'voice_id': VOICE, 'text': '你好，欢迎进行中文语音测试。'}, self.config, self.root)
        path = Path(result['output_path'])
        self.assertEqual(sha256(path), result['sha256'])
        self.assertGreater(result['audio']['duration_ms'], 100)
        self.assertEqual(result['audio']['sample_width'], 2)
        self.assertEqual(result['voice_id'], VOICE)

    @unittest.skipUnless(POWERSHELL and VOICE and os.environ.get('M6_FFMPEG') and os.environ.get('M6_RECOGNIZER'), 'set M6_FFMPEG and M6_RECOGNIZER')
    def test_sapi_asr_real_synthetic_chinese(self):
        import subprocess
        self.config['recognizer_id'] = os.environ['M6_RECOGNIZER']
        generated = tts({'project_id': self.project, 'voice_id': VOICE, 'text': '你好，欢迎来到中文语音测试。'}, self.config, self.root)
        wav = self.root / 'input.wav'
        subprocess.run([os.environ['M6_FFMPEG'], '-v', 'error', '-y', '-i', generated['output_path'], '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(wav)], check=True)
        asset = str(uuid.uuid4())
        manifest = {'project_id': self.project, 'assets': {asset: {'key': 'input.wav', 'sha256': sha256(wav)}}}
        result = asr({'project_id': self.project, 'asset_id': asset, 'language': 'zh-CN'}, manifest, self.config, self.root, self.root)
        self.assertTrue(result['segments'])
        self.assertTrue(any('\u4e00' <= c <= '\u9fff' for c in result['segments'][0]['text']))
        self.assertGreater(result['segments'][0]['end_ms'], result['segments'][0]['start_ms'])
    def test_rejects_voice_and_bad_asr_path_before_execution(self):
        with self.assertRaises(AudioError): tts({'project_id': self.project, 'voice_id': 'unapproved', 'text': '你好'}, self.config, self.root)
        asset = str(uuid.uuid4()); request = {'project_id': self.project, 'asset_id': asset, 'language': 'zh-CN'}
        manifest = {'project_id': self.project, 'assets': {asset: {'key': '../outside.wav', 'sha256': '0'*64}}}
        with self.assertRaises(AudioError): asr(request, manifest, self.config, self.root, self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_truncated_wav(self):
        path = self.root / 'x.wav'
        with wave.open(str(path),'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\0\0'*16000)
        path.write_bytes(path.read_bytes()[:-100])
        with self.assertRaises(ValueError): wav_info(path)

if __name__ == '__main__': unittest.main()

