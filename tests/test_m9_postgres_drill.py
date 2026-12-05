import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / '.temp/20261111-control-plane-test/pgsql/bin'
SCRIPT = ROOT / 'deployment/local-ops/local_ops.py'
SQL = ROOT / 'backend/src/main/resources/db/migration/V23__local_resource_audit.sql'

@unittest.skipUnless((BIN / 'initdb.exe').exists(), 'isolated PostgreSQL binaries unavailable')
class PostgresDrill(unittest.TestCase):
    def test_real_backup_restore(self):
        with tempfile.TemporaryDirectory(prefix='m9-pg-drill-', dir=ROOT / '.temp') as td:
            root = Path(td); data = root / 'pgdata'; storage = root / 'storage'; storage.mkdir()
            (storage / 'asset.bin').write_bytes(b'isolated media data')
            env = os.environ.copy(); env['PATH'] = str(BIN) + os.pathsep + env['PATH']
            env.update(PGHOST='127.0.0.1', PGUSER='postgres', PGDATABASE='postgres')
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0)); env['PGPORT'] = str(s.getsockname()[1])
            def run(command, check=True):
                if command[0] == 'pg_ctl':
                    return subprocess.run([str(BIN / 'pg_ctl.exe')] + command[1:], env=env, check=check, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
                if (BIN / (command[0] + '.exe')).exists(): command = [str(BIN / (command[0] + '.exe'))] + command[1:]
                return subprocess.run(command, env=env, check=check, capture_output=True, text=True)
            def psql(db, sql):
                return run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-d', db, '-At', '-c', sql]).stdout.strip()
            run(['initdb', '-D', str(data), '-U', 'postgres', '-A', 'trust', '--no-locale'])
            run(['pg_ctl', '-D', str(data), '-l', str(root / 'postgres.log'), '-o', '-h 127.0.0.1 -p ' + env['PGPORT'], '-w', 'start'])
            try:
                run(['createdb', 'm9_source'])
                psql('m9_source', """CREATE TABLE projects (id uuid PRIMARY KEY);
                CREATE TABLE generation_tasks (id uuid PRIMARY KEY, project_id uuid, type text, state text);
                CREATE TABLE task_attempts (task_id uuid, attempt int, started_at timestamptz, finished_at timestamptz);
                CREATE TABLE media_assets (id uuid PRIMARY KEY, project_id uuid, task_id uuid, size_bytes bigint);
                CREATE TABLE cost_records (project_id uuid, task_ref text, kind text, currency text, amount_cents int);
                INSERT INTO projects VALUES ('00000000-0000-0000-0000-000000000001');
                INSERT INTO generation_tasks VALUES ('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001','TEST','DONE');
                INSERT INTO task_attempts VALUES ('00000000-0000-0000-0000-000000000002',1,'2020-01-01 00:00:00+00','2020-01-01 00:00:05+00');
                INSERT INTO media_assets VALUES ('00000000-0000-0000-0000-000000000003','00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002',19);
                INSERT INTO cost_records VALUES ('00000000-0000-0000-0000-000000000001','task','ACTUAL','CNY',12);""")
                run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-d', 'm9_source', '-f', str(SQL)])
                self.assertEqual(psql('m9_source', 'SELECT attempts,finished_attempt_seconds,recorded_asset_bytes FROM ops_task_resource_audit'), '1|5.000000|19')
                backup = root / 'backup'; restore = root / 'restored'
                run([sys.executable, str(SCRIPT), 'backup', '--database', 'm9_source', '--storage', str(storage), '--output', str(backup)])
                run([sys.executable, str(SCRIPT), 'verify', '--backup', str(backup)])
                cmd = [sys.executable, str(SCRIPT), 'restore', '--backup', str(backup), '--maintenance-db', 'postgres', '--target-db', 'm9_restore_drill', '--storage', str(restore)]
                run(cmd)
                self.assertEqual(psql('m9_restore_drill', 'SELECT task_count,attempt_count,recorded_asset_bytes FROM ops_project_resource_audit'), '1|1|19')
                self.assertEqual(psql('m9_restore_drill', 'SELECT amount_cents FROM ops_project_cost_audit'), '12')
                self.assertEqual((restore / 'asset.bin').read_bytes(), (storage / 'asset.bin').read_bytes())
                conflict = cmd.copy(); conflict[-1] = str(root / 'another-restore')
                self.assertNotEqual(run(conflict, check=False).returncode, 0)
                self.assertFalse((root / 'another-restore').exists())
                (backup / 'database.dump').write_bytes(b'corrupt')
                self.assertNotEqual(run([sys.executable, str(SCRIPT), 'verify', '--backup', str(backup)], check=False).returncode, 0)
            finally:
                run(['pg_ctl', '-D', str(data), '-m', 'fast', '-w', 'stop'])

if __name__ == '__main__': unittest.main()


