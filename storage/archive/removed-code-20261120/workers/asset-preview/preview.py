"""Authenticated, single-use local Worker image delivery. Never logs request headers or paths."""
import base64, hashlib, contextlib, json, os, re, sqlite3, ssl, stat, tempfile, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_SIZE = 100 * 1024 * 1024
AAD = b'asset-preview-v1'
PNG = b'\x89PNG\r\n\x1a\n'
class Denied(Exception): pass

def decode(text):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,8192}', text): raise Denied()
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))

def canonical_uuid(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value: raise Denied()
    return value

def verify(token, secret, worker, asset, now=None):
    try:
        raw = decode(token)
        if len(raw) < 29: raise Denied()
        obj = json.loads(AESGCM(hashlib.sha256(secret.encode()).digest()).decrypt(raw[:12], raw[12:], AAD))
        if set(obj) != {'workerId','projectId','assetId','objectKey','sha256','sizeBytes','mediaType','purpose','method','iat','exp','nonce'}: raise Denied()
        now = int(time.time()) if now is None else now
        project = canonical_uuid(obj['projectId']); canonical_uuid(obj['assetId']); canonical_uuid(asset)
        if obj['workerId'] != worker or obj['assetId'] != asset or obj['method'] != 'GET' or obj['purpose'] not in ('preview','download'): raise Denied()
        if type(obj['iat']) is not int or type(obj['exp']) is not int or obj['iat'] > now + 5 or obj['exp'] <= now or obj['exp'] - obj['iat'] != 60: raise Denied()
        if type(obj['sizeBytes']) is not int or not 0 < obj['sizeBytes'] <= MAX_SIZE or not re.fullmatch(r'[0-9a-f]{64}',obj['sha256']) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',obj['nonce']): raise Denied()
        pattern = r'(?:assets|audio|renders|videos)/' + re.escape(project) + r'/([0-9a-f-]{36})/([1-9][0-9]*)\.(png|wav|mp4)'
        match = re.fullmatch(pattern,obj['objectKey'])
        if not match: raise Denied()
        canonical_uuid(match.group(1))
        expected = {'png':'image/png','wav':'audio/wav','mp4':'video/mp4'}[match.group(3)]
        if obj['mediaType'] != expected: raise Denied()
        return obj
    except Exception as exc:
        raise Denied() from exc

def consume(db_path, nonce, exp):
    # The unique key and transaction are durable across process restarts and concurrent requests.
    with contextlib.closing(sqlite3.connect(db_path, timeout=10, isolation_level=None)) as db:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('INSERT INTO used(nonce, expires) VALUES (?,?)', (nonce,exp))
            db.execute('COMMIT')
        except Exception:
            db.execute('ROLLBACK'); raise Denied()

def init_db(db_path):
    path=Path(db_path)
    if not path.parent.is_dir() or path.is_symlink(): raise RuntimeError('invalid nonce database')
    new = not path.exists()
    if new and os.environ.get('PREVIEW_INIT_DB') != '1': raise RuntimeError('nonce database missing; rotate secret before initializing')
    if os.name == 'nt':
        # Windows deployment must provision this directory for the service account only.
        # Refuse operation unless the operator explicitly attests that its ACL is protected.
        if os.environ.get('PREVIEW_DB_ACL_PROTECTED') != '1': raise RuntimeError('nonce database directory ACL not confirmed')
    else:
        if path.parent.stat().st_mode & 0o077: raise RuntimeError('nonce directory must be private')
    with contextlib.closing(sqlite3.connect(path)) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise RuntimeError('nonce database corrupt')
        if new:
            db.execute('CREATE TABLE used(nonce TEXT PRIMARY KEY, expires INTEGER NOT NULL)'); db.commit()
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='used'").fetchone(): raise RuntimeError('nonce table missing; rotate secret before initializing')
    if os.name != 'nt': os.chmod(path,0o600)

def checked_copy(root, obj):
    root=Path(root).resolve(strict=True)
    path=root
    for component in obj['objectKey'].split('/'):
        path=path/component
        st=path.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0) & 0x400: raise Denied()
    # On Windows resolve the final path from the actual opened handle, not just a pathname.
    flags=os.O_RDONLY | getattr(os,'O_BINARY',0) | getattr(os,'O_NOFOLLOW',0)
    fd=os.open(path,flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode): raise Denied()
        if os.name == 'nt':
            import ctypes, msvcrt
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.GetFinalPathNameByHandleW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32]
            kernel.GetFinalPathNameByHandleW.restype=ctypes.c_uint32
            buf=ctypes.create_unicode_buffer(32768)
            n=kernel.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd),buf,len(buf),0)
            if not n or n>=len(buf): raise Denied()
            actual=buf.value
            if actual.startswith('\\\\?\\UNC\\'): actual='\\\\'+actual[8:]
            elif actual.startswith('\\\\?\\'): actual=actual[4:]
            if os.path.normcase(os.path.abspath(actual)) != os.path.normcase(os.path.abspath(str(path))): raise Denied()
        elif Path('/proc/self/fd').is_dir():
            if Path(os.readlink('/proc/self/fd/'+str(fd))).resolve() != path: raise Denied()
        else: raise Denied() # unsupported platform; no unchecked fallback
        out=tempfile.TemporaryFile(); h=hashlib.sha256(); size=0; first=b''
        with os.fdopen(fd,'rb',closefd=False) as src:
            while True:
                chunk=src.read(1024*1024)
                if not chunk: break
                if not first: first=chunk[:12]
                size+=len(chunk)
                if size>obj['sizeBytes'] or size>MAX_SIZE: raise Denied()
                h.update(chunk); out.write(chunk)
        magic_ok = first[:8]==PNG if obj['mediaType']=='image/png' else (first[:4]==b'RIFF' and first[8:12]==b'WAVE') if obj['mediaType']=='audio/wav' else (first[4:8]==b'ftyp')
        if size!=obj['sizeBytes'] or h.hexdigest()!=obj['sha256'] or not magic_ok: raise Denied()
        out.seek(0); return out
    finally: os.close(fd)

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, address, config):
        super().__init__(address, Handler); self.config=config

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status):
        self.send_response(status); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length','0'); self.end_headers()
    def cors(self):
        origin=self.headers.get('Origin')
        if origin not in self.server.config['origins']: raise Denied()
        self.send_header('Access-Control-Allow-Origin',origin); self.send_header('Vary','Origin')
    def do_OPTIONS(self):
        try:
            if self.headers.get('Origin') not in self.server.config['origins'] or self.headers.get('Access-Control-Request-Method')!='GET' or self.headers.get('Access-Control-Request-Headers','').lower() != 'authorization': raise Denied()
            self.send_response(204); self.cors(); self.send_header('Access-Control-Allow-Methods','GET'); self.send_header('Access-Control-Allow-Headers','Authorization'); self.send_header('Cache-Control','no-store'); self.end_headers()
        except Denied: self.reply(403)
    def do_GET(self):
        try:
            if self.headers.get('Origin') not in self.server.config['origins']: raise Denied()
            match=re.fullmatch(r'/v1/assets/([0-9a-f-]{36})',self.path)
            header=self.headers.get('Authorization','')
            if not match or not header.startswith('Bearer '): raise Denied()
            cfg=self.server.config; obj=verify(header[7:],cfg['secret'],cfg['worker'],match.group(1))
            consume(cfg['db'],obj['nonce'],obj['exp'])
            with checked_copy(cfg['root'],obj) as src:
                extension = {'image/png': 'png', 'audio/wav': 'wav', 'video/mp4': 'mp4'}[obj['mediaType']]
                self.send_response(200); self.cors(); self.send_header('Content-Type',obj['mediaType']); self.send_header('Content-Length',str(obj['sizeBytes'])); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Disposition',('inline' if obj['purpose']=='preview' else 'attachment')+'; filename="asset.'+extension+'"'); self.end_headers()
                while chunk:=src.read(1024*1024): self.wfile.write(chunk)
        except (Denied, OSError, ValueError, sqlite3.Error): self.reply(403)

def main():
    host=os.environ.get('PREVIEW_HOST','127.0.0.1'); port=int(os.environ.get('PREVIEW_PORT','8765'))
    secret=os.environ['PREVIEW_SECRET']; worker=os.environ['PREVIEW_WORKER_ID']; origins=os.environ.get('PREVIEW_ORIGINS','').split(',')
    if len(secret.encode())<32 or not worker or not origins or any(not x or urlsplit(x).scheme not in ('http','https') or not urlsplit(x).netloc or urlsplit(x).path or urlsplit(x).query or urlsplit(x).fragment for x in origins): raise RuntimeError('invalid configuration')
    cfg={'secret':secret,'worker':worker,'origins':set(origins),'root':os.environ['PREVIEW_ROOT'],'db':os.environ['PREVIEW_NONCE_DB']}
    init_db(cfg['db']); server=Server((host,port),cfg)
    if host not in ('127.0.0.1','::1','localhost'):
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(os.environ['PREVIEW_TLS_CERT'],os.environ['PREVIEW_TLS_KEY']); server.socket=ctx.wrap_socket(server.socket,server_side=True)
    server.serve_forever()
if __name__=='__main__': main()
