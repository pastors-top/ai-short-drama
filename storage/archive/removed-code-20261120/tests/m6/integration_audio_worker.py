import json, os, pathlib, subprocess, sys, time, urllib.request, uuid
BASE=os.environ['M6_TEST_BASE']; ROOT=pathlib.Path(os.environ['M6_TEST_STORAGE']); SNAP=pathlib.Path(os.environ['M6_TEST_SNAPSHOT']); PSQL=os.environ['M6_TEST_PSQL']; voice=os.environ['M6_VOICE']
project,novel,character,version=[str(uuid.uuid4()) for _ in range(4)]
sql=f"INSERT INTO projects(id,name) VALUES ('{project}','loop'); INSERT INTO novels(id,name,project_id) VALUES ('{novel}','loop','{project}'); INSERT INTO characters(id,novel_id,name) VALUES ('{character}','{novel}','loop'); INSERT INTO project_voice_versions(id,project_id,character_id,version,voice_id,settings) VALUES ('{version}','{project}','{character}',1,'{voice.replace(chr(39),chr(39)*2)}','{{}}');"
subprocess.run([PSQL,'-h','127.0.0.1','-p','55468','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c',sql],check=True,capture_output=True)
def call(method,path,data=None,key=None):
 h={'Authorization':'Bearer test-user-secret-local-12345678901234567890'}
 if data is not None: h['Content-Type']='application/json'
 if key: h['Idempotency-Key']=key
 with urllib.request.urlopen(urllib.request.Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=5) as r:return json.loads(r.read())
def submit(kind,parameters):return call('POST','/api/v1/slice/tasks',{'projectId':project,'type':kind,'parameters':parameters},str(uuid.uuid4()))
def wait(task):
 for _ in range(120):
  current=call('GET','/api/v1/slice/tasks/'+task['id'])
  if current['state'] in ('SUCCEEDED','FAILED','CANCELLED'): return current
  time.sleep(.25)
 raise AssertionError('worker task timeout')
env=dict(os.environ, CONTROL_URL=BASE, WORKER_TOKEN='test-worker-secret-local', WORKER_ID='m6-loop-'+str(uuid.uuid4()), STORAGE_ROOT=str(ROOT), WORKER_POLL_SECONDS='0.2', WORKER_TIMEOUT_SECONDS='60', M6_SAPI_VOICES=json.dumps([voice]))
worker=subprocess.Popen([sys.executable,str(SNAP/'workers/local-worker/worker.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
try:
 t=wait(submit('AUDIO_TTS',{'voiceVersionId':version,'text':'你好，欢迎来到中文语音测试。'})); assert t['state']=='SUCCEEDED',t
 aid=t['assetId']
 a=wait(submit('AUDIO_ASR',{'assetId':aid})); assert a['state']=='SUCCEEDED' and a['result']['segments'],a
 print(json.dumps({'tts':t['state'],'asr':a['state'],'segments':a['result']['segments']},ensure_ascii=True))
finally:
 worker.terminate()
 try: worker.wait(10)
 except subprocess.TimeoutExpired: worker.kill();worker.wait()
