import importlib.util
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('worker', Path(__file__).with_name('worker.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)

class VisualStyleTests(unittest.TestCase):
    def test_worker_persists_sampler_and_log(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / 'model.safetensors'
            model.write_bytes(b'model')
            stat = model.stat()
            config = {'image_model': str(model), 'image_model_id': 'verified-model',
                      'image_model_stat': (stat.st_size, stat.st_mtime_ns),
                      'tokenizer': str(Path(__file__).with_name('sd1_tokenizer')),
                      'device': 'cpu', 'storage_root': folder, 'timeout': 10}
            task = {'id': str(uuid.uuid4()), 'projectId': str(uuid.uuid4()), 'attempt': 1,
                    'parameters': {'prompt': 'a person', 'seed': 2, 'visualStyle':
                                   {'styleId': 'custom', 'imageModel': 'verified-model', 'version': 1,
                                    'customStyle': {'name': 'Ink', 'baseStyleId': 'cinematic_realism',
                                                    'prompt': 'ink wash', 'negativePrompt': 'neon'}}}}
            def render(command, input, **kwargs):
                import json
                payload = json.loads(input)
                self.assertEqual(payload['scheduler'], 'dpmpp_2m_karras')
                self.assertEqual(payload['guidanceScale'], 7.0)
                self.assertIn('ink wash', payload['prompt'])
                self.assertIn('neon', payload['negativePrompt'])
                Path(payload['output']).write_bytes(b'\x89PNG\r\n\x1a\n' + b'X' * 30)
                return SimpleNamespace(returncode=0, stdout='done', stderr='')
            with patch.object(worker, 'VISUAL_STYLE_MODELS', {'cinematic_realism': 'verified-model'}), patch.object(worker.subprocess, 'run', side_effect=render):
                result = worker.image(task, config)
            self.assertEqual(result['parameters']['scheduler'], 'dpmpp_2m_karras')
            self.assertEqual(result['parameters']['visualStyle']['customStyle']['name'], 'Ink')
            self.assertIn('done', (root / result['parameters']['inferenceLog']).read_text(encoding='utf-8'))

    def test_conditioning_only_uses_named_preset(self):
        with self.assertRaises(worker.WorkerError):
            worker.image_conditioning({'conditioningPreset': '../../some-file'}, {})
        with self.assertRaises(worker.WorkerError):
            worker.image_conditioning({'conditioningPreset': ['young_taoist_v1']}, {})
        with self.assertRaises(worker.WorkerError):
            worker.image_conditioning({'conditioningPreset': 'young_taoist_v1'}, {})
        self.assertEqual(worker.image_conditioning({}, {}), ([], None))

    def test_unverified_model_does_not_advertise_or_execute(self):
        with tempfile.NamedTemporaryFile(suffix='.safetensors') as model:
            config = {'image_model': model.name, 'image_model_id': 'anything-v5'}
            self.assertEqual(worker.available_visual_styles(config), [])
            self.assertNotIn('CONCEPT_IMAGE', worker.available_task_types(config))
            self.assertIn('REFERENCE_SCRIPT', worker.available_task_types(config))
            # No image model identity may bind once the local image family is disabled.
            self.assertEqual(worker.VISUAL_STYLE_MODELS, {})
            with self.assertRaises(worker.WorkerError):
                worker.style_image_request({'prompt': 'a character', 'visualStyle': {'styleId': 'cinematic_realism', 'imageModel': 'anything-v5', 'version': 1}}, config)
            with self.assertRaises(worker.WorkerError):
                task = {'id': str(uuid.uuid4()), 'projectId': str(uuid.uuid4()), 'attempt': 1,
                        'parameters': {'prompt': 'a character', 'seed': 2, 'visualStyle':
                                       {'styleId': 'cinematic_realism', 'imageModel': 'anything-v5', 'version': 1}}}
                worker.image(task, dict(config, device='cpu', storage_root=tempfile.gettempdir(), timeout=10))

    def test_exact_match_and_layered_prompts(self):
        with tempfile.NamedTemporaryFile(suffix='.safetensors') as model, patch.object(worker, 'VISUAL_STYLE_MODELS', {'cinematic_realism': 'verified-model'}):
            stat = Path(model.name).stat()
            config = {'image_model': model.name, 'image_model_id': 'verified-model', 'image_model_stat': (stat.st_size, stat.st_mtime_ns), 'tokenizer': str(Path(__file__).with_name('sd1_tokenizer'))}
            params = {'prompt': 'a character', 'negativePrompt': 'watermark', 'visualStyle': {'styleId': 'cinematic_realism', 'imageModel': 'verified-model', 'version': 1}}
            positive, negative = worker.style_image_request(params, config)
            self.assertIn('a character', positive)
            self.assertIn('cinematic realism', positive)
            self.assertIn('watermark', negative)
            self.assertIn('anime', negative)
            params['visualStyle']['imageModel'] = 'another-model'
            with self.assertRaises(worker.WorkerError): worker.style_image_request(params, config)

    def test_video_conditions_on_style_and_keeps_supplied_frame(self):
        config = {'video_family': 'minimax_h3', 'video_runtime': 'native_h3', 'video_runtime_status': 'NATIVE_READY'}
        self.assertEqual(worker.VISUAL_STYLE_MODELS, {})
        # Without any image model identity the video path still resolves style words.
        for label, image_model in (('no imageModel', None), ('stale imageModel', 'anything-v5')):
            with self.subTest(label):
                params = {'prompt': 'scene', 'firstFrameAssetId': 'frame', 'visualStyle': {'styleId': 'cinematic_realism', 'version': 1, 'videoModel': 'minimax_h3_fl2va_native'}}
                if image_model is not None:
                    params['visualStyle']['imageModel'] = image_model
                task = {'parameters': params}
                with patch.object(worker, '_isolated_video_task', side_effect=lambda t, c, cancelled: {'parameters': t['parameters']}) as run:
                    result = worker.video_task(task, config)
                self.assertEqual(run.call_args.args[0]['parameters']['firstFrameAssetId'], 'frame')
                self.assertIn('cinematic realism', result['parameters']['effectivePrompt'])
                self.assertEqual(result['parameters']['prompt'], 'scene')
                self.assertEqual(task['parameters']['prompt'], 'scene')

    def test_custom_style_validation_and_video_conditioning(self):
        import copy
        snapshot = {'styleId': 'custom', 'version': 3,
                    'videoModel': 'minimax_h3_fl2va_native', 'customStyle':
                    {'name': 'Ink', 'baseStyleId': 'chinese_2d', 'prompt': 'ink wash', 'negativePrompt': 'neon'}}
        params = {'prompt': 'a river', 'negativePrompt': 'watermark', 'visualStyle': snapshot}
        original = copy.deepcopy(params)
        positive, negative = worker.resolve_visual_style(params, {})
        self.assertIn('ink wash', positive)
        self.assertIn('a river', positive)
        self.assertIn('neon', negative)
        config = {'video_family': 'minimax_h3', 'video_runtime': 'native_h3', 'video_runtime_status': 'NATIVE_READY'}
        with patch.object(worker, '_isolated_video_task', return_value={'parameters': {}}) as run:
            result = worker.video_task({'parameters': params}, config)
        sent = run.call_args.args[0]['parameters']
        self.assertIn('ink wash', sent['prompt'])
        self.assertNotIn('neon', sent['prompt'])
        self.assertNotIn('negativePrompt', sent)
        self.assertEqual(result['parameters']['visualStyle'], snapshot)
        self.assertFalse(result['parameters']['negativePromptApplied'])
        self.assertEqual(params, original)
        offline_snapshot = copy.deepcopy(snapshot)
        offline_snapshot['imageModel'] = None
        with patch.object(worker, '_isolated_video_task', return_value={'parameters': {}}):
            offline = worker.video_task({'parameters': dict(params, visualStyle=offline_snapshot)}, config)
        self.assertIsNone(offline['parameters']['visualStyle']['imageModel'])
        for mutate in (lambda s: s.update(version=True),
                       lambda s: s['customStyle'].update(baseStyleId='bad'),
                       lambda s: s['customStyle'].update(name=' '),
                       lambda s: s['customStyle'].update(prompt='x' * 2001),
                       lambda s: s['customStyle'].update(negativePrompt=None)):
            invalid = copy.deepcopy(snapshot)
            mutate(invalid)
            with self.assertRaises(worker.WorkerError):
                worker.resolve_visual_style(dict(params, visualStyle=invalid), {})

    def test_clip_length_guard_with_local_tokenizer(self):
        try:
            from transformers import CLIPTokenizer
        except ImportError:
            self.skipTest('transformers not installed in this Python environment')
        from image_prompt_limits import validate_prompt_lengths
        tokenizer = CLIPTokenizer.from_pretrained(str(Path(__file__).with_name('sd1_tokenizer')), local_files_only=True)
        tokenizer.model_max_length = 77
        validate_prompt_lengths(tokenizer, {'prompt': 'a river', 'negativePrompt': 'neon'})
        for key in ('prompt', 'negativePrompt'):
            with self.assertRaisesRegex(ValueError, key + ' exceeds'):
                validate_prompt_lengths(tokenizer, {key: 'river ' * 100})

if __name__ == '__main__': unittest.main()
