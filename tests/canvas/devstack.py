"""本地联调用：便携 PostgreSQL(55432) + 后端(18080) + 可选 render/audio/video worker。

数据保存在 .temp/devstack，重启沿用；管理员密码首次生成后写入 .temp/devstack/admin.txt。
用法：py tests/canvas/devstack.py [--roles render,video,audio,image]
前端：cd frontend; npm run dev  → http://127.0.0.1:5173
"""
import argparse
import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PG = Path(os.environ.get('PG_BIN') or ROOT / '.temp/tools/pgsql-17/pgsql/bin')
FF = ROOT / '.temp/tools/ffmpeg/ffmpeg-9.0.2-essentials_build/bin'
JAVA = Path(os.environ.get('JAVA_EXE') or r'C:\Program Files\Java\jdk-21.0.12.1\bin\java.exe')
JAR = ROOT / 'backend/target/platform-api-0.1.0-SNAPSHOT.jar'
HOME = ROOT / '.temp/devstack'
PGPORT, APIPORT = 55432, 18080


def secret(name, size):
    path = HOME / name
    if not path.exists():
        path.write_text(secrets.token_urlsafe(size), encoding='utf-8')
    return path.read_text(encoding='utf-8').strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--roles', default='render', help='同时启动的 pipeline-worker 角色，逗号分隔；传空串不启动')
    roles = parser.parse_args().roles
    HOME.mkdir(parents=True, exist_ok=True)
    admin, token = secret('admin.txt', 18), secret('worker-token.txt', 32)
    data = HOME / 'pg'
    if not data.exists():
        subprocess.run([str(PG / 'initdb.exe'), '-D', str(data), '-U', 'postgres', '-A', 'trust', '--no-locale', '-E', 'UTF8'], check=True)
    subprocess.run([str(PG / 'pg_ctl.exe'), '-D', str(data), '-l', str(HOME / 'postgres.log'), '-o', '-h 127.0.0.1 -p %d' % PGPORT, '-w', 'start'], check=True)
    env = dict(os.environ, WORKER_TOKEN=token, POSTGRES_PASSWORD='', SERVER_PORT=str(APIPORT),
               SPRING_DATASOURCE_URL='jdbc:postgresql://127.0.0.1:%d/postgres' % PGPORT,
               PLATFORM_ADMIN_USERNAME='admin', PLATFORM_ADMIN_PASSWORD=admin,
               STORAGE_ROOT=str(HOME / 'storage'), IMAGE_PROVIDERS_FILE=str(ROOT / 'config/image-providers.json'),
               SCRIPTS_ROOT=str(ROOT / '.doc/小说'))
    procs = [subprocess.Popen([str(JAVA), '-jar', str(JAR)], env=env, stdout=open(HOME / 'api.log', 'ab'), stderr=subprocess.STDOUT)]
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen('http://127.0.0.1:%d/api/v1/auth/status' % APIPORT, timeout=2)
                break
            except Exception:
                if procs[0].poll() is not None:
                    raise SystemExit('后端启动失败，见 %s' % (HOME / 'api.log'))
                time.sleep(1)
        if roles:
            worker_env = dict(os.environ, CONTROL_URL='http://127.0.0.1:%d' % APIPORT, WORKER_TOKEN=token,
                              WORKER_ID='dev-' + roles.replace(',', '-'), WORKER_ROLES=roles, WORKER_STATE_DIR=str(HOME / 'worker'),
                              FFMPEG=str(FF / 'ffmpeg.exe'), FFPROBE=str(FF / 'ffprobe.exe'))
            procs.append(subprocess.Popen([sys.executable, str(ROOT / 'workers/pipeline-worker/worker.py')], env=worker_env,
                                          stdout=open(HOME / 'worker.log', 'ab'), stderr=subprocess.STDOUT))
        print('API  http://127.0.0.1:%d   登录 admin / %s' % (APIPORT, admin), flush=True)
        print('Worker token 见 %s；Ctrl+C 退出' % (HOME / 'worker-token.txt'), flush=True)
        while all(p.poll() is None for p in procs):
            time.sleep(2)
        print('有进程退出，日志见 %s' % HOME, flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        subprocess.run([str(PG / 'pg_ctl.exe'), '-D', str(data), '-m', 'fast', '-w', 'stop'])


if __name__ == '__main__':
    main()
