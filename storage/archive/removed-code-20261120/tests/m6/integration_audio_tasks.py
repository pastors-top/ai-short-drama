import importlib.util, json, os, pathlib, subprocess, sys, urllib.error, urllib.request, uuid

BASE = os.environ['M6_TEST_BASE'].rstrip('/')
ROOT = pathlib.Path(os.environ['M6_TEST_STORAGE']).resolve(strict=True)
SNAPSHOT = pathlib.Path(os.environ['M6_TEST_SNAPSHOT']).resolve(strict=True)
PSQL = os.environ['M6_TEST_PSQL']
USER_TOKEN = 'test-user-secret-local-12345678901234567890'
WORKER_TOKEN = 'test-worker-secret-local'
VOICE = os.environ['M6_VOICE']

def req(method, path, data=None, worker=False, key=None, expected=200):
    headers={'Authorization':'Bearer '+(WORKER_TOKEN if worker else USER_TOKEN)}
    if data is not None: headers['Content-Type']='application/json'
    if key: headers['Idempotency-Key']=key
    request=urllib.request.Request(BASE+path, data=None if data is None else json.dumps(data).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(request,timeout=20) as r: status=r.status; raw=r.read()
    except urllib.error.HTTPError as e: status=e.code; raw=e.read()
    if status != expected: raise AssertionError(f'{path}: {status} != {expected}: {raw[:400]}')
    return json.loads(raw) if raw else None

project, other, novel, character, voice = [str(uuid.uuid4()) for _ in range(5)]
sql=f"""INSERT INTO projects(id,name) VALUES ('{project}','test'),('{other}','other');
INSERT INTO novels(id,name,project_id) VALUES ('{novel}','test','{project}');
INSERT INTO characters(id,novel_id,name) VALUES ('{character}','{novel}','test');
INSERT INTO project_voice_versions(id,project_id,character_id,version,voice_id,settings) VALUES ('{voice}','{project}','{character}',1,'{VOICE.replace(chr(39),chr(39)*2)}','{{}}');"""
subprocess.run([PSQL,'-h','127.0.0.1','-p','55468','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c',sql],check=True,capture_output=True)
spec=importlib.util.spec_from_file_location('worker',SNAPSHOT/'workers/local-worker/worker.py'); worker=importlib.util.module_from_spec(spec); spec.loader.exec_module(worker)
config={'storage_root':str(ROOT),'sapi_powershell':os.environ['M6_POWERSHELL'],'sapi_voices':[VOICE],'sapi_recognizer':os.environ['M6_RECOGNIZER'],'ffmpeg':os.environ['M6_FFMPEG'],'timeout':60}
worker_id='m6-integration-'+str(uuid.uuid4())
req('POST','/api/v1/worker/register',{'workerId':worker_id,'version':'test','types':['AUDIO_TTS','AUDIO_ASR']},True)
body={'projectId':project,'type':'AUDIO_TTS','parameters':{'voiceVersionId':voice,'text':'你好，欢迎来到中文语音测试。'}}
key=str(uuid.uuid4()); task=req('POST','/api/v1/slice/tasks',body,key=key,expected=201)
assert req('POST','/api/v1/slice/tasks',body,key=key)['id']==task['id']
req('POST','/api/v1/slice/tasks',{'projectId':other,'type':'AUDIO_TTS','parameters':body['parameters']},key=str(uuid.uuid4()),expected=404)
claimed=req('POST','/api/v1/worker/tasks/claim',{'workerId':worker_id,'types':['AUDIO_TTS']},True)
assert claimed['id']==task['id']
result=worker.audio_task(claimed,config)
report={'workerId':worker_id,'attempt':claimed['attempt'],'leaseToken':claimed['leaseToken'],'result':result}
req('POST',f"/api/v1/worker/tasks/{task['id']}/complete",{**report,'workerId':'wrong'},True,expected=409)
assert req('POST',f"/api/v1/worker/tasks/{task['id']}/complete",report,True)['state']=='SUCCEEDED'
assert req('POST',f"/api/v1/worker/tasks/{task['id']}/complete",report,True)['state']=='SUCCEEDED'
req('POST',f"/api/v1/worker/tasks/{task['id']}/complete",{**report,'result':{**result,'sha256':'0'*64}},True,expected=409)
asset=str(uuid.UUID(req('GET',f"/api/v1/slice/tasks/{task['id']}")['assetId']))
req('POST','/api/v1/slice/tasks',{'projectId':other,'type':'AUDIO_ASR','parameters':{'assetId':asset}},key=str(uuid.uuid4()),expected=404)
asr_task=req('POST','/api/v1/slice/tasks',{'projectId':project,'type':'AUDIO_ASR','parameters':{'assetId':asset}},key=str(uuid.uuid4()),expected=201)
asr_claim=req('POST','/api/v1/worker/tasks/claim',{'workerId':worker_id,'types':['AUDIO_ASR']},True)
assert asr_claim['id']==asr_task['id']
file=ROOT/result['objectKey']; original=file.read_bytes(); file.write_bytes(original+b'bad')
try:
    try: worker.audio_task(asr_claim,config); raise AssertionError('tampered file accepted')
    except Exception as exc:
        assert type(exc).__name__ == 'AudioError' and 'digest mismatch' in str(exc)
finally: file.write_bytes(original)
asr_result=worker.audio_task(asr_claim,config)
assert asr_result['segments'] and asr_result['inputSha256']==result['sha256']
asr_report={'workerId':worker_id,'attempt':asr_claim['attempt'],'leaseToken':asr_claim['leaseToken'],'result':asr_result}
assert req('POST',f"/api/v1/worker/tasks/{asr_task['id']}/complete",asr_report,True)['state']=='SUCCEEDED'
cancel_task=req('POST','/api/v1/slice/tasks',body,key=str(uuid.uuid4()),expected=201)
cancel_claim=req('POST','/api/v1/worker/tasks/claim',{'workerId':worker_id,'types':['AUDIO_TTS']},True)
assert cancel_claim['id']==cancel_task['id']
assert req('POST',f"/api/v1/slice/tasks/{cancel_task['id']}/cancel",{})['state']=='CANCEL_REQUESTED'
cancel_report={'workerId':worker_id,'attempt':cancel_claim['attempt'],'leaseToken':cancel_claim['leaseToken']}
req('POST',f"/api/v1/worker/tasks/{cancel_task['id']}/complete",{**cancel_report,'result':result},True,expected=409)
assert req('POST',f"/api/v1/worker/tasks/{cancel_task['id']}/cancelled",cancel_report,True)['state']=='CANCELLED'
try:
    worker.audio_task({**cancel_claim,'id':str(uuid.uuid4())},{**config,'timeout':0.001})
    raise AssertionError('timeout returned success')
except Exception as exc:
    assert type(exc).__name__=='AudioError' and 'TimeoutExpired' in str(exc)
try:
    worker.audio_task({**cancel_claim,'id':str(uuid.uuid4())},{**config,'sapi_voices':[]})
    raise AssertionError('unapproved voice returned success')
except Exception as exc:
    assert type(exc).__name__=='AudioError' and 'not configured' in str(exc)
print(json.dumps({'ttsTask':task['id'],'audioAsset':asset,'audio':result,'asrTask':asr_task['id'],'asr':asr_result},ensure_ascii=True))

