import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'deployment/local-ops/local_ops.py'
spec = importlib.util.spec_from_file_location('local_ops', SCRIPT)
ops = importlib.util.module_from_spec(spec); spec.loader.exec_module(ops)

class LocalOpsTest(unittest.TestCase):
    def test_backup_restore_and_rejections(self):
        # Deliberately isolated in the workspace, never an existing database or storage.
        root = Path('.temp').resolve()
        with tempfile.TemporaryDirectory(prefix='m9-ops-', dir=root) as tmp:
            base = Path(tmp); source = base / 'source'; source.mkdir()
            (source / 'nested').mkdir(); (source / 'nested' / 'x').write_bytes(b'asset')
            backup = base / 'backup'; target = base / 'restored'; calls = []
            def fake_run(args, env=None):
                calls.append(args)
                if args[0] == 'pg_dump': Path(args[args.index('--file') + 1]).write_bytes(b'dump')
            with patch.object(ops, 'run', fake_run):
                ops.backup(SimpleNamespace(database='source_db', storage=str(source), output=str(backup)))
                ops.validate(backup)
                args = SimpleNamespace(backup=str(backup), storage=str(target), maintenance_db='postgres', target_db='m9_restore_test')
                ops.restore(args)
                self.assertEqual((target / 'nested' / 'x').read_bytes(), b'asset')
                self.assertEqual([c[0] for c in calls], ['pg_dump', 'createdb', 'pg_restore'])
                with self.assertRaises(ValueError): ops.restore(args)
                with self.assertRaises(ValueError): ops.backup(SimpleNamespace(database='x', storage=str(source), output=str(source / 'backup')))
                (backup / 'storage.tar').write_bytes(b'corrupt')
                with self.assertRaises(ValueError): ops.validate(backup)
                self.assertEqual(len(calls), 3)

if __name__ == '__main__': unittest.main()

