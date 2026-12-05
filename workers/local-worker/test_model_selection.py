import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location('selection', Path(__file__).with_name('model_selection.py'))
selection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selection)
spec = importlib.util.spec_from_file_location('prepare_cache', Path(__file__).resolve().parents[1] / 'native-h3' / 'prepare_cache.py')
prepare_cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_cache)


class ModelSelectionTests(unittest.TestCase):
    def fixture(self, root):
        profile = json.loads(selection.DEFAULT_SELECTION.read_text(encoding='utf-8'))
        profile['model_root'] = str(root)
        # The shipped profile carries no image section, so build a neutral family
        # here to keep the weight-validation paths under test. 'test_only' is
        # whitelisted in model_selection but has no inference implementation.
        profile['disabled_image_families'] = []
        profile['image'] = {'family': 'test_only', 'model_root': str(root),
                            'checkpoint': 'image.safetensors',
                            'tokenizer_path': str(root / 'tokenizer')}
        (root / 'tokenizer').mkdir()
        # TURBO cache pins the shipped checkpoint path under model_root; pin it to the
        # fixture weight instead so the temporary profile is self-consistent.
        profile['video'].pop('checkpoint_cache_path', None)
        for key in [profile['image']['checkpoint']] + [profile['video'][k] for k in ('checkpoint', 'text_encoder', 'video_vae', 'audio_vae')]:
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture')
        path = root / 'selection.json'
        path.write_text(json.dumps(profile), encoding='utf-8')
        return path, profile

    def test_verified_cache_and_metadata_mismatches_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, profile = self.fixture(root)
            cache = root / 'cache'
            cache.mkdir()
            profile['video']['cache_root'] = str(cache)
            path.write_text(json.dumps(profile), encoding='utf-8')
            entries, records = [], {}
            for key in ('checkpoint', 'text_encoder', 'video_vae', 'audio_vae'):
                relative = profile['video'][key]
                source = (root / relative).resolve()
                target = cache / (key + '.safetensors')
                target.write_bytes(source.read_bytes())
                source_stat, cache_stat = source.stat(), target.stat()
                digest = hashlib.sha256(source.read_bytes()).hexdigest()
                entries.append({'object_key': relative, 'local_path': str(source),
                                'size_bytes': source_stat.st_size, 'sha256': digest})
                records[relative] = {'source_path': str(source), 'source_size': source_stat.st_size,
                    'source_mtime_ns': source_stat.st_mtime_ns, 'sha256': digest, 'cache_file': target.name,
                    'cache_size': cache_stat.st_size, 'cache_mtime_ns': cache_stat.st_mtime_ns}
            registry = root / 'registry.json'
            registry.write_text(json.dumps({'entries': entries}), encoding='utf-8')
            manifest = cache / 'manifest.json'
            manifest.write_text(json.dumps({'schema_version': 1, 'entries': records}), encoding='utf-8')
            with mock.patch.object(selection, 'REGISTRY', registry):
                self.assertEqual(selection.load_selection(path)['video_model_path'], str(cache / 'checkpoint.safetensors'))
                # A modified cache causes all four weights to fall back, not a mixed set.
                (cache / 'audio_vae.safetensors').write_bytes(b'changed')
                result = selection.load_selection(path)
                self.assertEqual(result['video_model_path'], str((root / profile['video']['checkpoint']).resolve()))
                (cache / 'audio_vae.safetensors').write_bytes(b'fixture')
                # Restore its recorded cache metadata before checking source mismatch independently.
                st = (cache / 'audio_vae.safetensors').stat()
                records[profile['video']['audio_vae']]['cache_mtime_ns'] = st.st_mtime_ns
                manifest.write_text(json.dumps({'schema_version': 1, 'entries': records}), encoding='utf-8')
                (root / profile['video']['text_encoder']).write_bytes(b'changed')
                self.assertEqual(selection.load_selection(path)['video_model_path'], str((root / profile['video']['checkpoint']).resolve()))
                # Manifest digest mismatch also fails closed.
                (root / profile['video']['text_encoder']).write_bytes(b'fixture')
                st = (root / profile['video']['text_encoder']).stat()
                records[profile['video']['text_encoder']]['source_mtime_ns'] = st.st_mtime_ns
                records[profile['video']['checkpoint']]['sha256'] = '0' * 64
                manifest.write_text(json.dumps({'schema_version': 1, 'entries': records}), encoding='utf-8')
                self.assertEqual(selection.load_selection(path)['video_model_path'], str((root / profile['video']['checkpoint']).resolve()))
                manifest.unlink()
                self.assertEqual(selection.load_selection(path)['video_model_path'], str((root / profile['video']['checkpoint']).resolve()))

    def test_prepare_rejects_hash_mismatch_and_publishes_verified_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, profile = self.fixture(root)
            entries = []
            for key in ('checkpoint', 'text_encoder', 'video_vae', 'audio_vae'):
                relative = profile['video'][key]
                source = (root / relative).resolve()
                entries.append({'object_key': relative, 'local_path': str(source),
                    'size_bytes': source.stat().st_size, 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
            registry = root / 'registry.json'
            registry.write_text(json.dumps({'entries': entries}), encoding='utf-8')
            bad = root / 'bad'
            for entry in entries:
                target = bad / entry['object_key']
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'wrong!!')
            with self.assertRaisesRegex(ValueError, 'hash or size'):
                prepare_cache.prepare(path, registry, bad, root / 'bad-cache')
            self.assertFalse((root / 'bad-cache' / 'manifest.json').exists())
            # Distinct content ensures each content-addressed destination is unique.
            for index, entry in enumerate(entries):
                source = Path(entry['local_path'])
                source.write_bytes(bytes([index]) * 7)
                entry['sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            registry.write_text(json.dumps({'entries': entries}), encoding='utf-8')
            cache = root / 'good-cache'
            prepare_cache.prepare(path, registry, root, cache)
            profile['video']['cache_root'] = str(cache)
            path.write_text(json.dumps(profile), encoding='utf-8')
            with mock.patch.object(selection, 'REGISTRY', registry):
                self.assertTrue(Path(selection.load_selection(path)['video_model_path']).is_relative_to(cache))
            with self.assertRaises(FileExistsError):
                prepare_cache.prepare(path, registry, root, cache)

    def test_missing_companion_and_escape_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, profile = self.fixture(root)
            (root / profile['video']['audio_vae']).unlink()
            with self.assertRaises(FileNotFoundError):
                selection.load_selection(path)
            (root / profile['video']['audio_vae']).write_bytes(b'fixture')
            # Absolute path escape.
            profile['image']['checkpoint'] = str(root.parent / 'outside.safetensors')
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'relative to model_root'):
                selection.load_selection(path)
            # Traversal escape.
            (root.parent / 'outside.safetensors').write_bytes(b'outside')
            profile['image']['checkpoint'] = '../outside.safetensors'
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'relative to model_root'):
                selection.load_selection(path)
            # Non-safetensors suffix is rejected even though the file exists.
            (root / 'weights.bin').write_bytes(b'bin')
            profile['image']['checkpoint'] = 'weights.bin'
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'invalid local model weight'):
                selection.load_selection(path)
            # A referenced weight that does not exist is rejected.
            profile['image']['checkpoint'] = 'absent.safetensors'
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaises(FileNotFoundError):
                selection.load_selection(path)
            # The neutral family is allowed, and its checkpoint resolves.
            profile['image']['checkpoint'] = 'image.safetensors'
            path.write_text(json.dumps(profile), encoding='utf-8')
            self.assertTrue(selection.load_selection(path)['image_model'].endswith('image.safetensors'))
            # Disabling that family blocks it before any weight is resolved.
            profile['disabled_image_families'] = ['test_only']
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'globally disabled'):
                selection.load_selection(path)
            # An unknown family cannot smuggle weights past the whitelist.
            profile['disabled_image_families'] = []
            profile['image']['family'] = 'unknown_family'
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'unsupported image family'):
                selection.load_selection(path)
            # The disabled family is named even when the disable list is emptied, so
            # renaming or un-listing cannot restore it.
            profile['image']['family'] = 'sd15'
            path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'image family sd15 is globally disabled'):
                selection.load_selection(path)
            profile['image']['family'] = 'test_only'
            path.write_text(json.dumps(profile), encoding='utf-8')


if __name__ == '__main__':
    unittest.main()
