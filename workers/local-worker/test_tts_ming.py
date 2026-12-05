"""TTS 已由 Ming 运行时接管：参数构造、缺件报错、post 默认值、sapi 清零。"""
import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audio_runtime = load('audio_runtime', HERE.parent / 'audio-worker' / 'audio_runtime.py')
model_selection = load('model_selection', HERE / 'model_selection.py')

TTS = {
    'engine': 'ming',
    'weights': '.models/tts/Ming-3.0-tts-0.5B/weights',
    'python': '.models/tts/Ming-3.0-tts-0.5B/runtime/venv/Scripts/python.exe',
    'runner': '.models/tts/Ming-3.0-tts-0.5B/runtime/run_infer.py',
    'style': '性别: 男童.\n\n音高: 中音.',
    'seed': 1895,
    'temperature': 0.0,
    'post': {'notch': True, 'lowpass': False},
}


class TtsMingTests(unittest.TestCase):
    def config(self, **overrides):
        tts = dict(TTS)
        tts.update(overrides.pop('tts', {}))
        cfg = {'tts': tts, 'model_root': str(ROOT), 'timeout': 30,
               'ffmpeg': 'ffmpeg.exe'}
        cfg.update(overrides)
        return cfg

    def test_missing_python_raises_with_path(self):
        cfg = self.config()
        cfg['tts'] = dict(TTS, python='')
        with self.assertRaises(audio_runtime.AudioError) as ctx:
            audio_runtime.tts({'project_id': '3f1b2c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d',
                               'voice_id': 'ming', 'text': '你好'}, cfg, '.')
        self.assertIn('tts.python', str(ctx.exception))

    def test_missing_weights_raises_with_path(self):
        cfg = self.config()
        cfg['tts'] = dict(TTS, weights='')
        with self.assertRaises(audio_runtime.AudioError) as ctx:
            audio_runtime.tts({'project_id': '3f1b2c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d',
                               'voice_id': 'ming', 'text': '你好'}, cfg, '.')
        self.assertIn('tts.weights', str(ctx.exception))

    def test_engine_is_ming_not_sapi(self):
        cfg = self.config()
        cfg['tts'] = dict(TTS, python=str(ROOT / 'nope' / 'python.exe'))
        try:
            audio_runtime.tts({'project_id': '3f1b2c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d',
                               'voice_id': 'ming', 'text': '你好'}, cfg, '.')
        except audio_runtime.AudioError as exc:
            self.assertEqual(exc.report['engine'], 'Ming-3.0-tts-0.5B')

    def test_post_defaults(self):
        profile = json.loads((ROOT / 'config' / 'model-selection.json')
                             .read_text(encoding='utf-8'))
        self.assertEqual(profile['tts']['post'], {'notch': True, 'lowpass': False})
        self.assertEqual(profile['tts']['engine'], 'ming')
        self.assertEqual(profile['tts']['seed'], 1895)
        self.assertEqual(profile['tts']['temperature'], 0.0)

    def test_selection_carries_tts_paths(self):
        profile = json.loads((ROOT / 'config' / 'model-selection.json')
                             .read_text(encoding='utf-8'))
        for key in ('python', 'runner', 'weights'):
            self.assertTrue(profile['tts'][key], key)

    def test_worker_has_no_sapi(self):
        source = (HERE.parent / 'pipeline-worker' / 'media.py').read_text(encoding='utf-8').lower()
        self.assertEqual(source.count('sapi'), 0)
        runtime = (HERE.parent / 'audio-worker' / 'audio_runtime.py'
                   ).read_text(encoding='utf-8').lower()
        tts_part = runtime.split('def tts(')[1].split('def asr(')[0]
        self.assertEqual(tts_part.count('sapi'), 0)


if __name__ == '__main__':
    unittest.main()
