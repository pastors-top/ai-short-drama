import base64, hashlib, importlib.util, json, os, tempfile, time, unittest, uuid
import threading, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
spec=importlib.util.spec_from_file_location('preview',Path(__file__).with_name('preview.py')); p=importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
SECRET='x'*32
class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.project=str(uuid.uuid4()); self.asset=str(uuid.uuid4()); self.task=str(uuid.uuid4()); self.data=p.PNG+b'example valid fixture'; self.key=f'assets/{self.project}/{self.task}/1.png'; f=self.root/self.key; f.parent.mkdir(parents=True); f.write_bytes(self.data)
        now=int(time.time()); self.claim={'workerId':'w1','projectId':self.project,'assetId':self.asset,'objectKey':self.key,'sha256':hashlib.sha256(self.data).hexdigest(),'sizeBytes':len(self.data),'mediaType':'image/png','purpose':'preview','method':'GET','iat':now,'exp':now+60,'nonce':base64.urlsafe_b64encode(os.urandom(24)).decode()}
        self.db=str(self.root/'nonce.db'); os.environ['PREVIEW_DB_ACL_PROTECTED']='1'; os.environ['PREVIEW_INIT_DB']='1'; p.init_db(self.db)
    def tearDown(self): self.tmp.cleanup()
    def token(self,obj=None):
        iv=os.urandom(12); raw=iv+AESGCM(hashlib.sha256(SECRET.encode()).digest()).encrypt(iv,json.dumps(obj or self.claim).encode(),p.AAD); return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()
    def test_valid_and_copy(self):
        obj=p.verify(self.token(),SECRET,'w1',self.asset)
        with p.checked_copy(self.root,obj) as f: self.assertEqual(f.read(),self.data)
    def test_unauthorized_wrong_worker_asset_tamper_and_expired(self):
        token=self.token()
        for tok,secret,worker,asset,now in [(token,'y'*32,'w1',self.asset,None),(token,SECRET,'w2',self.asset,None),(token,SECRET,'w1',str(uuid.uuid4()),None),(token[:-2]+'AA',SECRET,'w1',self.asset,None),(token,SECRET,'w1',self.asset,self.claim['exp'])]:
            with self.subTest(worker=worker,now=now),self.assertRaises(p.Denied): p.verify(tok,secret,worker,asset,now)
    def test_project_and_traversal(self):
        for key in [f'assets/{uuid.uuid4()}/{self.task}/1.png',f'assets/{self.project}/../1.png']:
            obj=dict(self.claim,objectKey=key)
            with self.assertRaises(p.Denied): p.verify(self.token(obj),SECRET,'w1',self.asset)
    def test_hash_size_and_mime(self):
        for field,value in [('sha256','0'*64),('sizeBytes',len(self.data)+1)]:
            with self.assertRaises(p.Denied): p.checked_copy(self.root,dict(self.claim,**{field:value}))
        with self.assertRaises(p.Denied): p.verify(self.token(dict(self.claim,mediaType='image/svg+xml')),SECRET,'w1',self.asset)
        (self.root/self.key).write_bytes(b'not png'+self.data)
        with self.assertRaises(p.Denied): p.checked_copy(self.root,self.claim)
    def test_nonce_persists_and_concurrent(self):
        def attempt(_):
            try: p.consume(self.db,self.claim['nonce'],self.claim['exp']); return True
            except p.Denied: return False
        with ThreadPoolExecutor(max_workers=8) as pool: self.assertEqual(sum(pool.map(attempt,range(8))),1)
        with self.assertRaises(p.Denied): p.consume(self.db,self.claim['nonce'],self.claim['exp'])
    def test_reparse_or_symlink(self):
        target=self.root/self.key; target.unlink()
        try: target.symlink_to(self.root/'outside')
        except OSError: self.skipTest('symlink creation unavailable')
        with self.assertRaises(p.Denied): p.checked_copy(self.root,self.claim)
    def test_audio_wav_valid_and_copy(self):
        wav = b'RIFF' + b'\x00\x00\x00\x00' + b'WAVE' + b'fixture'
        key = f'audio/{self.project}/{self.task}/1.wav'
        f = self.root/key; f.parent.mkdir(parents=True); f.write_bytes(wav)
        claim = dict(self.claim, objectKey=key, mediaType='audio/wav', sha256=hashlib.sha256(wav).hexdigest(), sizeBytes=len(wav))
        obj = p.verify(self.token(claim), SECRET, 'w1', self.asset)
        with p.checked_copy(self.root, obj) as fh: self.assertEqual(fh.read(), wav)
    def test_audio_wav_wrong_magic(self):
        wav = b'NOTA' + b'\x00\x00\x00\x00' + b'WAVE' + b'fixture'
        key = f'audio/{self.project}/{self.task}/1.wav'
        f = self.root/key; f.parent.mkdir(parents=True); f.write_bytes(wav)
        claim = dict(self.claim, objectKey=key, mediaType='audio/wav', sha256=hashlib.sha256(wav).hexdigest(), sizeBytes=len(wav))
        with self.assertRaises(p.Denied): p.checked_copy(self.root, claim)
    def test_mime_ext_mismatch(self):
        claim = dict(self.claim, mediaType='audio/wav')
        with self.assertRaises(p.Denied): p.verify(self.token(claim), SECRET, 'w1', self.asset)
    def test_mp4_valid_and_copy(self):
        mp4 = b'\x00\x00\x00\x18ftypmp42' + b'fixture'
        key = f'renders/{self.project}/{self.task}/1.mp4'
        f = self.root/key; f.parent.mkdir(parents=True); f.write_bytes(mp4)
        claim = dict(self.claim, objectKey=key, mediaType='video/mp4', sha256=hashlib.sha256(mp4).hexdigest(), sizeBytes=len(mp4))
        obj = p.verify(self.token(claim), SECRET, 'w1', self.asset)
        with p.checked_copy(self.root, obj) as fh: self.assertEqual(fh.read(), mp4)
    def test_mp4_wrong_magic(self):
        mp4 = b'\x00\x00\x00\x18ZZZZmp42' + b'fixture'
        key = f'renders/{self.project}/{self.task}/1.mp4'
        f = self.root/key; f.parent.mkdir(parents=True); f.write_bytes(mp4)
        claim = dict(self.claim, objectKey=key, mediaType='video/mp4', sha256=hashlib.sha256(mp4).hexdigest(), sizeBytes=len(mp4))
        with self.assertRaises(p.Denied): p.checked_copy(self.root, claim)
    def test_mp4_videos_prefix(self):
        mp4 = b'\x00\x00\x00\x18ftypmp42' + b'fixture'
        key = f'videos/{self.project}/{self.task}/1.mp4'
        f = self.root/key; f.parent.mkdir(parents=True); f.write_bytes(mp4)
        claim = dict(self.claim, objectKey=key, mediaType='video/mp4', sha256=hashlib.sha256(mp4).hexdigest(), sizeBytes=len(mp4))
        obj = p.verify(self.token(claim), SECRET, 'w1', self.asset)
        with p.checked_copy(self.root, obj) as fh: self.assertEqual(fh.read(), mp4)
    def test_http_download_mime_filename_and_one_use(self):
        origin = 'http://127.0.0.1:5173'
        server = p.Server(('127.0.0.1', 0), {'secret': SECRET, 'worker': 'w1', 'origins': {origin}, 'root': self.root, 'db': self.db})
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            for prefix, extension, mime, data in [('assets', 'png', 'image/png', self.data), ('audio', 'wav', 'audio/wav', b'RIFF\x00\x00\x00\x00WAVEfixture'), ('videos', 'mp4', 'video/mp4', b'\x00\x00\x00\x18ftypmp42fixture')]:
                with self.subTest(mime=mime):
                    key = f'{prefix}/{self.project}/{self.task}/1.{extension}'
                    file = self.root/key; file.parent.mkdir(parents=True, exist_ok=True); file.write_bytes(data)
                    claim = dict(self.claim, purpose='download', objectKey=key, mediaType=mime, sha256=hashlib.sha256(data).hexdigest(), sizeBytes=len(data), nonce=base64.urlsafe_b64encode(os.urandom(24)).decode())
                    req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/v1/assets/{self.asset}', headers={'Origin': origin, 'Authorization': 'Bearer '+self.token(claim)})
                    with urllib.request.urlopen(req) as response:
                        self.assertEqual(response.headers['Content-Type'], mime)
                        self.assertEqual(response.headers['Content-Disposition'], f'attachment; filename="asset.{extension}"')
                        self.assertEqual(response.read(), data)
                    with self.assertRaises(urllib.error.HTTPError) as rejected:
                        urllib.request.urlopen(req)
                    self.assertEqual(rejected.exception.code, 403)
        finally:
            server.shutdown(); server.server_close(); thread.join()
if __name__=='__main__': unittest.main()
