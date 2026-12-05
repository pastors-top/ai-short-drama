"""Real PostgreSQL / HTTP security regression. Creates and stops its own servers only."""
import concurrent.futures
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.temp/20261112-auth-test'
WORK.mkdir(exist_ok=True)
PG = ROOT / '.temp/20261111-control-plane-test/pgsql/bin'
JAVA = Path(r'C:\Program Files\Java\jdk-21.0.12.1\bin\java.exe')
JAR = Path(os.environ.get('PRODUCTION_TEST_JAR', ROOT / 'backend/target/platform-api-0.1.0-SNAPSHOT.jar'))

def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]

pgport, apiport = port(), port()
data = WORK / ('pg-' + uuid.uuid4().hex)
base = f'http://127.0.0.1:{apiport}/api/v1'
password, worker, legacy = secrets.token_urlsafe(24), secrets.token_urlsafe(32), secrets.token_urlsafe(32)
env = dict(os.environ, WORKER_TOKEN=worker, PLATFORM_USER_TOKEN=legacy, POSTGRES_PASSWORD='',
           SERVER_PORT=str(apiport), SPRING_DATASOURCE_URL=f'jdbc:postgresql://127.0.0.1:{pgport}/postgres')
env.pop('PLATFORM_ADMIN_PASSWORD', None)
env.pop('PLATFORM_ADMIN_USERNAME', None)
app = None
log = None

def pg(*args):
    if args[0] != 'psql':
        subprocess.run([str(PG / (args[0]+'.exe')), *args[1:]], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return ''
    return subprocess.run([str(PG / (args[0]+'.exe')), *args[1:]], capture_output=True, text=True,
                          check=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout

def sql(statement):
    return pg('psql', '-h', '127.0.0.1', '-p', str(pgport), '-U', 'postgres', '-d', 'postgres', '-Atc', statement).strip()

class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = None
    def request(self, path, body=None, method=None, token=None, csrf=True, headers=None):
        h = {'Content-Type': 'application/json', 'Idempotency-Key': str(uuid.uuid4())}
        if token: h['Authorization'] = 'Bearer ' + token
        if csrf and self.csrf: h['X-CSRF-Token'] = self.csrf
        if headers: h.update(headers)
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers=h, method=method or ('GET' if body is None else 'POST'))
        try:
            with self.opener.open(req, timeout=15) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None, r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), e.headers
    def login(self, username, password):
        result = self.request('/auth/login', {'username': username, 'password': password}, headers={'X-Studio-Login': '1'})
        if result[0] == 200: self.csrf = result[1]['csrfToken']
        return result

def ok(result, code=200):
    assert result[0] == code, (result[0], result[1] if result[0] != 200 else 'unexpected status')
    return result[1]

def start():
    global app, log
    log = open(WORK / 'api.log', 'a', encoding='utf-8')
    app = subprocess.Popen([str(JAVA), '-jar', str(JAR)], env=env, stdout=log, stderr=subprocess.STDOUT,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(80):
        try:
            if Client().request('/auth/status')[0] == 200: return
        except OSError: pass
        if app.poll() is not None: raise RuntimeError('API exited; inspect auth-test/api.log')
        time.sleep(.5)
    raise RuntimeError('API did not become ready')

def stop():
    if app:
        app.terminate()
        try: app.wait(timeout=15)
        except subprocess.TimeoutExpired: app.kill(); app.wait()
        log.close()

try:
    pg('initdb', '-D', str(data), '-U', 'postgres', '-A', 'trust', '--no-locale', '-E', 'UTF8')
    pg('pg_ctl', '-D', str(data), '-l', str(WORK/'postgres.log'), '-o', f'-h 127.0.0.1 -p {pgport}', '-w', 'start')
    start()
    anon = Client()
    assert ok(anon.request('/auth/status')) == {'configured': False}
    assert anon.request('/projects', token=legacy)[0] == 401
    stop()
    env.update(PLATFORM_ADMIN_USERNAME='admin', PLATFORM_ADMIN_PASSWORD=password)
    start()
    for _ in range(20):
        if ok(anon.request('/auth/status'))['configured']: break
        time.sleep(.2)
    assert anon.request('/auth/login', {'username':'admin', 'password':password})[0] == 403
    assert anon.request('/auth/login', {'username':'admin', 'password':password}, headers={'X-Studio-Login':'1', 'Sec-Fetch-Site':'cross-site'})[0] == 403
    assert anon.login('admin', 'incorrect-password')[0] == 401
    admin = Client()
    login = admin.login('ADMIN', password)
    admin_id = ok(login)['user']['id']
    cookie_header = login[2]['Set-Cookie']
    assert 'HttpOnly' in cookie_header and 'SameSite=Strict' in cookie_header and 'Max-Age=43200' in cookie_header
    assert admin.request('/projects', {'name':'csrf denied'}, csrf=False)[0] == 403
    assert admin.request('/projects', {'name':'csrf denied'}, headers={'X-CSRF-Token':'wrong'})[0] == 403
    assert anon.request('/projects')[0] == 401
    assert anon.request('/projects', token=worker)[0] == 401
    assert ok(admin.request('/auth/session'))['user']['username'] == 'admin'
    assert ok(admin.request('/accounts'))[0]['role'] == 'ADMIN'
    assert admin.request('/accounts/'+admin_id, {'displayName':'Admin', 'role':'MEMBER', 'enabled':True}, 'PATCH')[0] == 409
    assert admin.request('/accounts/'+admin_id, {'displayName':'Admin', 'role':'ADMIN', 'enabled':False}, 'PATCH')[0] == 409
    member_password = secrets.token_urlsafe(24)
    body = {'username':'editor', 'displayName':'编剧', 'password':member_password, 'role':'MEMBER'}
    member_id = ok(admin.request('/accounts', body), 201)['id']
    assert admin.request('/accounts', body)[0] == 409
    assert admin.request('/accounts', dict(body, username='short', password='123'))[0] == 400
    member = Client(); ok(member.login('editor', member_password))
    assert member.request('/accounts')[0] == 403
    assert member.request('/accounts', dict(body, username='intruder'))[0] == 403
    read = ok(member.request('/auth/tokens', {'name':'read', 'scope':'READ', 'expiresInDays':1}), 201)
    read_secret, read_id = read['secret'], read['token']['id']
    assert read_secret not in json.dumps(ok(member.request('/auth/tokens')))
    assert ok(anon.request('/projects', token=read_secret)) == []
    assert anon.request('/projects', {'name':'denied'}, token=read_secret)[0] == 403
    assert anon.request('/auth/tokens', token=read_secret)[0] == 403
    assert admin.request('/auth/tokens/'+read_id, method='DELETE')[0] == 404
    write = ok(member.request('/auth/tokens', {'name':'write', 'scope':'WRITE', 'expiresInDays':1}), 201)
    write_secret = write['secret']
    project = ok(anon.request('/projects', {'name':'shared project'}, token=write_secret), 201)
    assert any(p['id'] == project['id'] for p in ok(admin.request('/projects')))
    assert anon.request('/accounts', token=write_secret)[0] == 403
    assert anon.request('/worker/tasks/claim', {'workerId':'test', 'types':['VIDEO']}, token=write_secret)[0] == 401
    assert anon.request('/worker/tasks/claim', {'workerId':'test', 'types':['VIDEO']}, token=worker)[0] == 204
    assert sql('select count(*) from platform_api_tokens where last_used_at is not null') == '2'
    assert sql('select password_hash from platform_accounts where username=\'admin\'').startswith('pbkdf2-sha256$600000$')
    assert sql(f"select digest from platform_api_tokens where id='{read_id}'") == hashlib.sha256(read_secret.encode()).hexdigest()
    ok(member.request('/auth/tokens/'+read_id, method='DELETE'), 204)
    assert anon.request('/projects', token=read_secret)[0] == 401
    ok(member.request('/auth/tokens/'+read_id, method='DELETE'), 204)
    sql(f"update platform_api_tokens set expires_at=now()-interval '1 second' where id='{write['token']['id']}'")
    assert anon.request('/projects', token=write_secret)[0] == 401
    live = ok(member.request('/auth/tokens', {'name':'disable', 'scope':'WRITE', 'expiresInDays':1}), 201)['secret']
    ok(admin.request('/accounts/'+member_id, {'displayName':'编剧', 'role':'MEMBER', 'enabled':False}, 'PATCH'))
    assert member.request('/projects')[0] == 401
    assert anon.request('/projects', token=live)[0] == 401
    assert anon.login('editor', member_password)[0] == 401
    ok(admin.request('/accounts/'+member_id, {'displayName':'编剧', 'role':'MEMBER', 'enabled':True}, 'PATCH'))
    assert anon.request('/projects', token=live)[0] == 401
    ok(member.login('editor', member_password))
    live = ok(member.request('/auth/tokens', {'name':'reset', 'scope':'WRITE', 'expiresInDays':1}), 201)['secret']
    next_password = secrets.token_urlsafe(24)
    ok(admin.request('/accounts/'+member_id+'/password', {'password':next_password}), 204)
    assert member.request('/projects')[0] == 401 and anon.request('/projects', token=live)[0] == 401
    assert anon.login('editor', member_password)[0] == 401
    ok(member.login('editor', next_password))
    assert member.request('/auth/password', {'currentPassword':'incorrect', 'newPassword':member_password})[0] == 400
    ok(member.request('/auth/password', {'currentPassword':next_password, 'newPassword':member_password}), 204)
    assert member.request('/projects')[0] == 401
    # Database expiry applies even if the browser still sends the cookie.
    sql(f"update platform_sessions set expires_at=now()-interval '1 second' where account_id='{admin_id}'")
    assert admin.request('/projects')[0] == 401
    ok(admin.login('admin',password))
    second_password = secrets.token_urlsafe(24)
    second_id = ok(admin.request('/accounts', {'username':'admin2', 'displayName':'管理员二', 'role':'ADMIN', 'password':second_password}),201)['id']
    second = Client(); ok(second.login('admin2',second_password))
    # Last-admin invariant holds under concurrent self-demotion.
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(client.request, '/accounts/'+ident, {'displayName':'Admin', 'role':'MEMBER', 'enabled':True}, 'PATCH') for client,ident in [(admin,admin_id),(second,second_id)]]
        assert sorted(f.result()[0] for f in futures) == [200,409]
    assert sql("select count(*) from platform_accounts where role='ADMIN' and enabled") == '1'
    # Login throttle: the 11th attempt in a minute must be refused before password hashing.
    for _ in range(11):
        result = anon.login('unknown-user', 'incorrect-password')
        if result[0] == 429: break
    assert result[0] == 429 and result[2]['Retry-After'] == '60', result[0]
    survivor = admin if admin.request('/auth/session')[0] == 200 else second
    raw_cookie = next(iter(survivor.jar)).value
    ok(survivor.request('/auth/logout', {}, 'POST'),204)
    assert anon.request('/projects', headers={'Cookie':'studio_session='+raw_cookie})[0] == 401
    print('PASS: V29 migration/bootstrap, legacy denial, cookie/CSRF, roles, last-admin concurrency, password hashing, token scopes/ownership/expiry/revocation, disable/reset/change-password, session expiry/logout, worker isolation and login throttling')
finally:
    stop()
    if data.exists(): pg('pg_ctl', '-D', str(data), '-m', 'fast', '-w', 'stop')
