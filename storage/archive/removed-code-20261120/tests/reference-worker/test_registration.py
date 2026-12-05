"""Actual local-worker capabilities must include every reference task dispatcher accepts."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class RegistrationTests(unittest.TestCase):
    def test_reference_dispatch_types_are_advertised(self):
        worker = module('registration_local_worker', ROOT / 'workers/local-worker/worker.py')
        generator = module('registration_reference_generator', ROOT / 'workers/reference-worker/generator.py')
        advertised = worker.available_task_types({})
        self.assertTrue(set(generator.TYPES).issubset(advertised))
        self.assertEqual(len(advertised), len(set(advertised)))


if __name__ == '__main__':
    unittest.main()
