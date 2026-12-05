"""Boundary tests for the MMAudio SFX process adapter; no model is loaded or downloaded."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / 'workers' / 'local-worker' / 'sfx_infer.py'
SPEC = importlib.util.spec_from_file_location('sfx_infer', RUNNER)
sfx_infer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sfx_infer)


def request(parameters=None, source=None, report=None, **config):
    settings = {'weightsDir': str(REPO / '.models' / 'sfx' / 'MMAudio' / 'weights'),
                'extWeightsDir': str(REPO / '.models' / 'sfx' / 'MMAudio' / 'ext_weights'),
                'hfCache': str(REPO / '.models' / 'sfx' / 'MMAudio' / 'hf-cache'),
                'repo': str(REPO / '.temp' / 'MMAudio'), 'variant': 'large_44k_v2',
                'defaultSteps': 25, 'defaultSampleRate': 44100, 'output': 'sfx.wav', 'source': source}
    settings.update(config)
    return {'task': {'id': 'task', 'projectId': 'project', 'attempt': 1,
                     'parameters': dict({'prompt': 'rain on a tin roof', 'seconds': 5}, **(parameters or {})),
                     'inputManifest': {'assets': {}}},
            'config': settings, 'report': str(report or 'report.json')}


class SfxTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_out_of_range_parameters(self):
        for parameters, field in (({'seconds': 0}, 'seconds'), ({'seconds': 31}, 'seconds'),
                                  ({'steps': 0}, 'steps'), ({'steps': 101}, 'steps'),
                                  ({'variant': 'medium_44k'}, 'variant'), ({'prompt': ''}, 'prompt'),
                                  ({'prompt': 'x' * 501}, 'prompt')):
            with self.subTest(field=field, parameters=parameters):
                with self.assertRaises(ValueError) as caught:
                    sfx_infer.generate(request(parameters))
                self.assertIn(field, str(caught.exception))

    def test_rejects_missing_sfx_configuration(self):
        broken = request()
        del broken['config']['weightsDir']
        with self.assertRaises(ValueError) as caught:
            sfx_infer.generate(broken)
        self.assertIn('config missing', str(caught.exception))
        self.assertIn('weightsDir', str(caught.exception))
        # the empty string is treated the same as a missing key
        blank = request(weightsDir='')
        with self.assertRaises(ValueError) as caught:
            sfx_infer.generate(blank)
        self.assertIn('weightsDir', str(caught.exception))

    def test_rejects_missing_weight_file(self):
        with self.assertRaises(ValueError) as caught:
            sfx_infer.generate(request(output=str(self.root / 'sfx.wav'),
                                       weightsDir=str(self.root / 'no-weights')))
        self.assertIn('no-weights', str(caught.exception))

    def _run(self, payload):
        import io
        report = self.root / 'report.json'
        payload['report'] = str(report)
        saved, sys.stdin = sys.stdin, io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode('utf-8')))
        try:
            code = sfx_infer.main()
        finally:
            sys.stdin = saved
        return code, json.loads(report.read_text(encoding='utf-8'))

    def test_report_without_object_key_is_a_failure(self):
        original = sfx_infer.generate
        sfx_infer.generate = lambda payload: {'engine': 'MMAudio-large_44k_v2', 'durationMs': 5000}
        try:
            code, written = self._run(request())
        finally:
            sfx_infer.generate = original
        self.assertEqual(code, 0)
        self.assertNotIn('objectKey', written)

    def test_error_report_exits_two(self):
        code, written = self._run(request(parameters={'seconds': 0}))
        self.assertEqual(code, 2)
        self.assertIn('seconds', written['error'])


if __name__ == '__main__':
    unittest.main()
