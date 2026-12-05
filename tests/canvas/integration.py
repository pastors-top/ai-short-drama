"""Canvas pipeline regression on real PostgreSQL + API + pipeline-worker (render role).
Image and video generation are played by in-test fake workers; no provider credits are spent.

  py -3 tests/canvas/integration.py
Requires backend/target/platform-api-0.1.0-SNAPSHOT.jar, PG_BIN and FFMPEG/FFPROBE (defaults under .temp/tools)."""
import hashlib
import http.cookiejar
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PG = Path(os.environ.get('PG_BIN') or ROOT / '.temp/tools/pgsql-17/pgsql/bin')
FF = ROOT / '.temp/tools/ffmpeg/ffmpeg-9.0.2-essentials_build/bin'
FFMPEG = os.environ.get('FFMPEG') or str(FF / 'ffmpeg.exe')
FFPROBE = os.environ.get('FFPROBE') or str(FF / 'ffprobe.exe')
JAVA = Path(os.environ.get('JAVA_EXE') or r'C:\Program Files\Java\jdk-21.0.12.1\bin\java.exe')
JAR = ROOT / 'backend/target/platform-api-0.1.0-SNAPSHOT.jar'
WORK = Path(tempfile.mkdtemp(prefix='canvas-it-', dir=ROOT / '.temp'))


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


pgport, apiport = free_port(), free_port()
API = 'http://127.0.0.1:%d' % apiport
WORKER_TOKEN, ADMIN_PASSWORD = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
STORAGE = WORK / 'storage'
env = dict(os.environ, WORKER_TOKEN=WORKER_TOKEN, POSTGRES_PASSWORD='', SERVER_PORT=str(apiport),
           SPRING_DATASOURCE_URL='jdbc:postgresql://127.0.0.1:%d/postgres' % pgport,
           PLATFORM_ADMIN_USERNAME='admin', PLATFORM_ADMIN_PASSWORD=ADMIN_PASSWORD,
           STORAGE_ROOT=str(STORAGE), IMAGE_PROVIDERS_FILE=str(ROOT / 'config/image-providers.json'),
           SCRIPTS_ROOT=str(ROOT / '.doc/小说'))


def pg(*args):
    subprocess.run([str(PG / (args[0] + '.exe')), *args[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def psql(statement):
    return subprocess.run([str(PG / 'psql.exe'), '-h', '127.0.0.1', '-p', str(pgport), '-U', 'postgres', '-Atc', statement],
                          capture_output=True, text=True, check=True).stdout.strip()


class Http:
    def __init__(self, prefix, token=None):
        self.prefix, self.token, self.csrf = prefix, token, None
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None, headers=None, raw=None):
        h = {'Content-Type': 'application/json'}
        if self.token:
            h['Authorization'] = 'Bearer ' + self.token
        if self.csrf:
            h['X-CSRF-Token'] = self.csrf
        h.update(headers or {})
        data = raw if raw is not None else (None if body is None else json.dumps(body, ensure_ascii=False).encode())
        request = urllib.request.Request(self.prefix + path, data, h, method=method)
        try:
            with self.opener.open(request, timeout=60) as r:
                content = r.read()
                kind = r.headers.get('Content-Type', '')
                return r.status, (json.loads(content) if content and 'json' in kind else content)
        except urllib.error.HTTPError as e:
            content = e.read()
            try:
                return e.code, json.loads(content)
            except ValueError:
                return e.code, content.decode('utf-8', 'replace')


def ok(result, status=200):
    assert result[0] == status, result
    return result[1]


def png(width, height, color):
    from PIL import Image
    path = WORK / ('%dx%d-%s.png' % (width, height, uuid.uuid4().hex[:6]))
    Image.new('RGB', (width, height), color).save(path, format='PNG')
    return path


def multipart(name, filename, data):
    boundary = uuid.uuid4().hex
    body = ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: application/octet-stream\r\n\r\n'
            % (boundary, name, filename)).encode() + data + ('\r\n--%s--\r\n' % boundary).encode()
    return body, {'Content-Type': 'multipart/form-data; boundary=' + boundary}


def mp4(width, height, frames):
    path = WORK / ('clip-%d.mp4' % frames)
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=%dx%d:rate=24' % (width, height),
                    '-f', 'lavfi', '-i', 'sine=frequency=440', '-frames:v', str(frames), '-t', '%.4f' % (frames / 24),
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)], check=True)
    return path


class FakeWorker:
    def __init__(self, worker_id, types, providers=()):
        self.id = worker_id
        self.http = Http(API + '/api/v1/worker', WORKER_TOKEN)
        ok(self.http.call('POST', '/register', {'workerId': worker_id, 'version': 'fake', 'types': types,
                                                 'limits': {}, 'providers': list(providers)}))

    def claim(self):
        status, task = self.http.call('POST', '/tasks/claim', {'workerId': self.id})
        assert status in (200, 204), (status, task)
        return task if status == 200 else None

    def lease(self, task):
        return {'workerId': self.id, 'attempt': task['attempt'], 'leaseToken': task['leaseToken']}

    def upload(self, task, index, path):
        return self.http.call('PUT', '/tasks/%s/artifacts/%d' % (task['id'], index), raw=Path(path).read_bytes(),
                              headers={'Content-Type': 'application/octet-stream', 'X-Worker-Id': self.id,
                                       'X-Attempt': str(task['attempt']), 'X-Lease-Token': task['leaseToken']})

    def report(self, task, action, **body):
        return self.http.call('POST', '/tasks/%s/%s' % (task['id'], action), dict(self.lease(task), **body))


api = worker_process = None
try:
    assert JAR.is_file(), 'build the jar first: mvn -f backend/pom.xml -DskipTests package'
    pg('initdb', '-D', str(WORK / 'pg'), '-U', 'postgres', '-A', 'trust', '--no-locale', '-E', 'UTF8')
    pg('pg_ctl', '-D', str(WORK / 'pg'), '-l', str(WORK / 'postgres.log'), '-o', '-h 127.0.0.1 -p %d' % pgport, '-w', 'start')
    STORAGE.mkdir()
    api_log = open(WORK / 'api.log', 'w', encoding='utf-8')
    api = subprocess.Popen([str(JAVA), '-jar', str(JAR)], env=env, stdout=api_log, stderr=subprocess.STDOUT)
    user = Http(API + '/api/v1')
    for _ in range(120):
        try:
            if user.call('GET', '/auth/status')[0] == 200:
                break
        except OSError:
            pass
        assert api.poll() is None, 'API exited; see ' + str(WORK / 'api.log')
        time.sleep(.5)
    for _ in range(40):
        if ok(user.call('GET', '/auth/status')).get('configured'):
            break
        time.sleep(.25)
    login = ok(user.call('POST', '/auth/login', {'username': 'admin', 'password': ADMIN_PASSWORD}, {'X-Studio-Login': '1'}))
    user.csrf = login['csrfToken']
    project = ok(user.call('POST', '/projects', {'name': '山河无主'}, {'Idempotency-Key': str(uuid.uuid4())}), 201)['id']

    def create(type_, parameters, status=201):
        return ok(user.call('POST', '/projects/%s/tasks' % project, {'type': type_, 'parameters': parameters},
                            {'Idempotency-Key': str(uuid.uuid4())}), status)

    providers = ok(user.call('GET', '/image-providers'))
    assert float(providers['creditConfirmThreshold']) == 2 and 'cli' not in json.dumps(providers)
    image = {'provider': 'xyq', 'model': 'AnyDream_2.0', 'prompt': '风格句。构图句。', 'ratio': '9:16', 'resolution': '3K',
             'promptSource': {'file': '.doc/小说/山河无主/剧本/第一章-一场丧事-图片提示词.md', 'section': '1.1', 'sha256': '0' * 64}}

    # Credit gate: 3 credits needs explicit confirmation; the server does the arithmetic.
    gate = create('IMAGE_GENERATE', dict(image, count=3), 409)
    assert gate['code'] == 'CREDIT_CONFIRMATION_REQUIRED' and float(gate['estimatedCredits']) == 3, gate
    confirmed = create('IMAGE_GENERATE', dict(image, count=3, creditConfirmed=True))
    assert confirmed['state'] == 'QUEUED' and float(confirmed['parameters']['estimatedCredits']) == 3
    assert ok(user.call('POST', '/tasks/%s/cancel' % confirmed['id']))['state'] == 'CANCELLED'
    assert create('IMAGE_GENERATE', dict(image, ratio='5:4'), 400)

    # Image worker: one run per provider at a time; uploads are hashed and sniffed by the server.
    imager = FakeWorker('fake-image', ['IMAGE_GENERATE'], ['xyq'])
    first, second = create('IMAGE_GENERATE', image), create('IMAGE_GENERATE', image)
    task = imager.claim()
    assert task['id'] == first['id'] and task['parameters']['prompt'] == image['prompt']
    assert FakeWorker('fake-image-2', ['IMAGE_GENERATE'], ['xyq']).claim() is None
    assert imager.upload(task, 0, mp4(64, 64, 5))[0] == 415
    frame_png = png(320, 576, (200, 30, 30))
    uploaded = ok(imager.upload(task, 0, frame_png))
    assert uploaded['sha256'] == hashlib.sha256(frame_png.read_bytes()).hexdigest()
    done = ok(imager.report(task, 'complete', result={'artifacts': [{'index': 0, 'width': 320, 'height': 576}],
                                                       'balanceBefore': 836, 'balanceAfter': 835}))
    assert done['state'] == 'SUCCEEDED' and len(done['assets']) == 1
    assert ok(imager.report(task, 'complete', result={'artifacts': []}))['state'] == 'SUCCEEDED'
    assert psql("SELECT charged FROM credit_ledger WHERE task_id='%s'" % task['id']) == '1.00'
    image_asset = done['assets'][0]
    content = ok(user.call('GET', '/projects/%s/assets/%s/content' % (project, image_asset['id'])))
    assert hashlib.sha256(content).hexdigest() == image_asset['sha256']
    task2 = imager.claim()
    assert task2['id'] == second['id']
    assert ok(imager.report(task2, 'fail', error='provider run failed: boom',
                            result={'balanceBefore': 835, 'balanceAfter': 835}))['state'] == 'FAILED'
    assert psql("SELECT charged FROM credit_ledger WHERE task_id='%s'" % task2['id']) == '0.00'

    # Video: the first frame is an input the leased worker may download; others may not.
    video_params = {'prompt': '少年在雪地里回头', 'width': 320, 'height': 576, 'frames': 22, 'firstFrameAssetId': image_asset['id']}
    assert create('VIDEO', dict(video_params, frames=23), 400)
    assert create('VIDEO', dict(video_params, referenceImages=[{'assetId': image_asset['id'], 'label': '江砚'}]), 400)
    video = create('VIDEO', video_params)
    assert video['parameters']['steps'] == 8 and video['parameters']['runtimeSnapshot']['engine'] == 'minimax_h3_fl2va_native'
    gpu = FakeWorker('fake-gpu', ['VIDEO'])
    task = gpu.claim()
    assert [i['id'] for i in task['inputs']] == [image_asset['id']]
    fetched = ok(gpu.http.call('GET', '/assets/%s' % image_asset['id'], headers={'X-Worker-Id': 'fake-gpu'}))
    assert hashlib.sha256(fetched).hexdigest() == image_asset['sha256']
    assert gpu.http.call('GET', '/assets/%s' % image_asset['id'], headers={'X-Worker-Id': 'fake-image'})[0] == 404
    ok(gpu.upload(task, 0, mp4(320, 576, 22)))
    bad = gpu.report(task, 'complete', result={'artifacts': [{'index': 0, 'width': 320, 'height': 576, 'frames': 21, 'durationMs': 875}]})
    assert bad[0] == 400, bad
    video_done = ok(gpu.report(task, 'complete', result={'artifacts': [{'index': 0, 'width': 320, 'height': 576, 'frames': 22,
                                                                         'durationMs': 917, 'hasAudio': True}]}))
    video_asset = video_done['assets'][0]
    assert video_asset['kind'] == 'VIDEO' and video_asset['metadata']['hasAudio'] is True

    # Cancellation reaches a running worker through lease renewal.
    running = create('VIDEO', dict(video_params, seed=7))
    task = gpu.claim()
    assert ok(user.call('POST', '/tasks/%s/cancel' % running['id']))['state'] == 'CANCEL_REQUESTED'
    assert ok(gpu.http.call('POST', '/tasks/%s/renew' % task['id'], gpu.lease(task)))['state'] == 'CANCEL_REQUESTED'
    assert gpu.report(task, 'complete', result={'artifacts': []})[0] == 409
    assert ok(gpu.report(task, 'cancelled'))['state'] == 'CANCELLED'

    # Real pipeline worker in the render role: frame extraction and composite render.
    worker_env = dict(os.environ, CONTROL_URL=API, WORKER_TOKEN=WORKER_TOKEN, WORKER_ID='render-it', WORKER_ROLES='render',
                      WORKER_STATE_DIR=str(WORK / 'worker'), FFMPEG=FFMPEG, FFPROBE=FFPROBE, WORKER_POLL_SECONDS='0.5')
    worker_log = open(WORK / 'worker.log', 'w', encoding='utf-8')
    worker_process = subprocess.Popen([sys.executable, str(ROOT / 'workers/pipeline-worker/worker.py')], env=worker_env,
                                      stdout=worker_log, stderr=subprocess.STDOUT)
    extract = create('FRAME_EXTRACT', {'sourceAssetId': video_asset['id']})
    render = create('CANVAS_RENDER', {'width': 360, 'height': 640, 'clips': [
        {'assetId': video_asset['id'], 'outFrame': 11}, {'assetId': video_asset['id']}]})
    deadline = time.time() + 180
    while time.time() < deadline:
        states = {t['id']: t for t in ok(user.call('GET', '/projects/%s/tasks?ids=%s,%s' % (project, extract['id'], render['id'])))}
        if all(t['state'] in ('SUCCEEDED', 'FAILED') for t in states.values()):
            break
        time.sleep(1)
    for t in states.values():
        assert t['state'] == 'SUCCEEDED', (t['type'], t['state'], t['error'], (WORK / 'worker.log').read_text(encoding='utf-8')[-2000:])
    last_frame = states[extract['id']]['assets'][0]
    assert (last_frame['kind'], last_frame['width'], last_frame['height']) == ('IMAGE', 320, 576)
    assert last_frame['metadata']['frameIndex'] == 21
    composite = states[render['id']]['assets'][0]
    assert (composite['kind'], composite['width'], composite['height'], composite['frames']) == ('RENDER', 360, 640, 33)
    assert not any((WORK / 'worker' / 'work').glob('*/*')), 'workspace not cleaned'

    # Canvas document: whole-document saves guarded by revision.
    canvas = ok(user.call('GET', '/projects/%s/canvas' % project))
    assert canvas['revision'] == 0 and canvas['document'] == {'nodes': [], 'edges': []}
    doc = {'nodes': [{'id': 'n1', 'type': 'image', 'position': {'x': 0, 'y': 0}, 'data': {'taskIds': [first['id']]}}], 'edges': []}
    assert ok(user.call('PUT', '/projects/%s/canvas' % project, {'revision': 0, 'document': doc}))['revision'] == 1
    assert user.call('PUT', '/projects/%s/canvas' % project, {'revision': 0, 'document': doc})[0] == 409
    assert ok(user.call('PUT', '/projects/%s/canvas' % project, {'revision': 1, 'document': doc}))['revision'] == 2
    assert ok(user.call('GET', '/projects/%s/canvas' % project))['document'] == doc

    # Script library: prompts verbatim, edits-of-entries flagged, shots and voices parsed.
    library = ok(user.call('GET', '/library'))
    drama = next(d for d in library if d['name'] == '山河无主')
    prompts_path = next(f['path'] for f in drama['files'] if f['kind'] == 'PROMPTS')
    script_path = next(f['path'] for f in drama['files'] if f['kind'] == 'SCRIPT')
    from urllib.parse import quote
    prompts = ok(user.call('GET', '/library/prompts?path=' + quote(prompts_path)))
    entries = {e['section']: e for e in prompts['entries']}
    style = '三渲二国漫写实，写实骨相，电影级质感'
    assert entries['1.1']['status'] == 'READY' and entries['1.1']['prompt'].startswith(style), entries['1.1']
    assert entries['1.1']['source']['sha256'] == hashlib.sha256(entries['1.1']['prompt'].encode()).hexdigest()
    assert entries['1.2']['status'] == 'NEEDS_PROMPT' and entries['1.2']['base'] == '1.1' and entries['1.2']['replacement']
    assert entries['1.9']['status'] == 'NEEDS_PROMPT' and entries['1.9']['base'] == '1.8'
    assert entries['1.4']['status'] == 'READY' and entries['1.4']['ratio'] == '3:4'
    assert entries['2.1']['ratio'] == '9:16'
    keyframes = {k['shot']: k for k in prompts['keyframes']}
    assert keyframes['A04']['references'] == ['2.2', '1.1']
    shot_list = ok(user.call('GET', '/library/shots?path=' + quote(script_path)))
    shots = shot_list['shots']
    assert shots[0]['shot'] == 'A01' and shots[0]['seconds'] == 5 and shots[0]['firstFrame'] == '场景·巷口晨雪'
    assert shot_list['requirements'] == '竖屏 9:16，24 帧/秒，硬切；主光侧逆 45° 硬光；低饱和、做旧；同一段内风向统一。', shot_list['requirements']
    voices = {v['character']: v for v in ok(user.call('GET', '/library/voices?drama=' + quote('山河无主')))}
    assert voices['江砚']['style'].startswith('性别: 男童.')
    assert user.call('GET', '/library/prompts?path=' + quote('../../backend/pom.xml'))[0] == 404
    print('library: %d prompts (%d ready), %d keyframes, %d shots, %d voices' % (
        len(entries), sum(e['status'] == 'READY' for e in entries.values()), len(keyframes), len(shots), len(voices)))

    # Importing finished images: stored as PNG, deduplicated by the original bytes, usable as a first frame.
    from PIL import Image
    jpeg = WORK / 'import.jpg'
    Image.new('RGB', (288, 512), (40, 60, 70)).save(jpeg, format='JPEG')
    body, headers = multipart('file', '巷口晨雪.jpg', jpeg.read_bytes())
    imported = ok(user.call('POST', '/projects/%s/assets' % project, raw=body, headers=headers), 201)
    assert (imported['kind'], imported['mediaType'], imported['taskId'], imported['width']) == ('IMAGE', 'image/png', None, 288)
    assert imported['metadata']['originalSha256'] == hashlib.sha256(jpeg.read_bytes()).hexdigest()
    assert imported['metadata']['fileName'] == '巷口晨雪.jpg'
    stored = ok(user.call('GET', '/projects/%s/assets/%s/content' % (project, imported['id'])))
    assert stored[:4] == b'\x89PNG' and hashlib.sha256(stored).hexdigest() == imported['sha256']
    assert ok(user.call('POST', '/projects/%s/assets' % project, raw=body, headers=headers))['id'] == imported['id']
    text_body, text_headers = multipart('file', 'notes.txt', b'not an image at all')
    assert user.call('POST', '/projects/%s/assets' % project, raw=text_body, headers=text_headers)[0] == 415
    assert user.call('POST', '/projects/%s/assets' % uuid.uuid4(), raw=body, headers=headers)[0] == 404
    from_import = create('VIDEO', dict(video_params, width=288, height=512, firstFrameAssetId=imported['id']))
    task = gpu.claim()
    assert task['id'] == from_import['id'] and [i['id'] for i in task['inputs']] == [imported['id']]
    fetched = ok(gpu.http.call('GET', '/assets/%s' % imported['id'], headers={'X-Worker-Id': 'fake-gpu'}))
    assert hashlib.sha256(fetched).hexdigest() == imported['sha256']
    ok(user.call('POST', '/tasks/%s/cancel' % from_import['id']))
    assert ok(gpu.report(task, 'cancelled'))['state'] == 'CANCELLED'

    assert Http(API + '/api/v1/worker', 'wrong').call('POST', '/tasks/claim', {'workerId': 'fake-gpu'})[0] == 401
    assert Http(API + '/api/v1').call('GET', '/projects/%s/assets' % project)[0] == 401
    assets = ok(user.call('GET', '/projects/%s/assets' % project))
    assert sorted(a['kind'] for a in assets) == ['IMAGE', 'IMAGE', 'IMAGE', 'RENDER', 'VIDEO']
    for a in assets:
        assert (STORAGE / psql("SELECT object_key FROM project_assets WHERE id='%s'" % a['id'])).is_file()
    print('canvas integration: OK')
finally:
    if worker_process:
        worker_process.terminate()
        worker_process.wait(timeout=15)
    if api:
        api.terminate()
        try:
            api.wait(timeout=20)
        except subprocess.TimeoutExpired:
            api.kill()
    if (WORK / 'pg').exists():
        try:
            pg('pg_ctl', '-D', str(WORK / 'pg'), '-m', 'fast', '-w', 'stop')
        except subprocess.CalledProcessError:
            pass
    print('work dir:', WORK)
