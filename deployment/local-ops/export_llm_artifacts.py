"""把旧写作链路（小说 / 剧本 / 大纲 / 参考工作台）的库内产物只读导出为 JSONL。

本地连接读取标准 libpq 环境变量（PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE）；
设置 EXPORT_SSH=user@host 与 EXPORT_CONTAINER=<容器名> 时改为经 SSH 在数据库容器内执行 psql。会话强制只读。
用法：py deployment/local-ops/export_llm_artifacts.py [--out storage/archive/llm-artifacts]
输出：<out>/<时间戳>/<表>.jsonl 与 manifest.json（每表行数、sha256，导出后再次计数核对）。
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PSQL = Path(os.environ.get('PG_BIN') or ROOT / '.temp/tools/pgsql-17/pgsql/bin') / ('psql.exe' if os.name == 'nt' else 'psql')
TABLES = [
    'projects', 'novels', 'novel_chapters', 'story_bibles', 'characters', 'character_relationships', 'outline_versions',
    'scripts', 'episodes', 'scenes', 'dialogues', 'shots', 'storyboards',
    'script_generation_reviews', 'script_generation_scene_sources',
]


SSH_TARGET = os.environ.get('EXPORT_SSH')
CONTAINER = os.environ.get('EXPORT_CONTAINER')
PSQL_ARGS = ['-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-f', '-']
SESSION_ENV = {'PGOPTIONS': '-c default_transaction_read_only=on', 'PGCLIENTENCODING': 'UTF8'}


def command():
    if not SSH_TARGET:
        return [str(PSQL)] + PSQL_ARGS
    if not CONTAINER:
        sys.exit('EXPORT_SSH 需要同时设置 EXPORT_CONTAINER')
    docker_env = [x for k, v in SESSION_ENV.items() for x in ('-e', "'%s=%s'" % (k, v))]
    return ['ssh', '-o', 'BatchMode=yes', SSH_TARGET, 'docker', 'exec', '-i'] + docker_env + [
        CONTAINER, 'psql', '-U', os.environ.get('PGUSER', 'postgres'), '-d', os.environ.get('PGDATABASE', 'postgres')] + PSQL_ARGS


def psql(sql, out=None):
    process = subprocess.run(command(), input=sql.encode('utf-8'), env=dict(os.environ, **SESSION_ENV),
                             stdout=out or subprocess.PIPE, stderr=subprocess.PIPE)
    if process.returncode:
        sys.exit('psql failed: ' + process.stderr.decode('utf-8', errors='replace').strip())
    return None if out else process.stdout.decode('utf-8').strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(ROOT / 'storage/archive/llm-artifacts'))
    args = parser.parse_args()
    if not SSH_TARGET and not PSQL.is_file():
        sys.exit('psql not found: %s（可设 PG_BIN）' % PSQL)
    rows = psql("SELECT table_schema || '.' || table_name FROM information_schema.tables "
                "WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema')").splitlines()
    by_schema = {}
    for row in rows:
        schema, table = row.split('.', 1)
        by_schema.setdefault(schema, set()).add(table)
    target = Path(args.out) / datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    manifest = {'exportedAt': datetime.datetime.now().astimezone().isoformat(), 'database': os.environ.get('PGDATABASE', ''),
                'host': SSH_TARGET and '%s:%s' % (SSH_TARGET, CONTAINER) or os.environ.get('PGHOST', ''), 'schemas': {}}
    for schema, existing in sorted(by_schema.items()):
        tables = [t for t in TABLES if t in existing] + sorted(t for t in existing if t.startswith('rw_'))
        if not tables:
            continue
        (target / schema).mkdir(parents=True)
        entry = manifest['schemas'][schema] = {'tables': {}, 'missingTables': [t for t in TABLES if t not in existing]}
        for table in tables:
            name = '"%s"."%s"' % (schema, table)
            before = int(psql('SELECT count(*) FROM %s' % name))
            path = target / schema / (table + '.jsonl')
            with path.open('wb') as out:
                psql('COPY (SELECT row_to_json(t) FROM %s t) TO STDOUT' % name, out)
            lines = sum(1 for _ in path.open('rb'))
            after = int(psql('SELECT count(*) FROM %s' % name))
            if not before == lines == after:
                sys.exit('%s: 行数不一致（导出前 %d / 文件 %d / 导出后 %d）' % (name, before, lines, after))
            entry['tables'][table] = {'rows': lines, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            if lines:
                print('%-14s %-34s %8d rows' % (schema[:14], table, lines))
    if not manifest['schemas']:
        sys.exit('没有找到旧写作链路的表')
    (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('written: %s（%s）' % (target, '、'.join('%s %d 张表' % (s, len(e['tables'])) for s, e in manifest['schemas'].items())))


if __name__ == '__main__':
    main()
