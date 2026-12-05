import sys, os, pathlib, subprocess, time, socket, urllib.request, urllib.error, json, uuid, importlib.util
ROOT=pathlib.Path(__file__).resolve().parents[2]; TEST=ROOT/'.temp/20261111-m3-task-test'; BIN=ROOT/'.temp/20261111-control-plane-test/pgsql/bin'; JAVA=pathlib.Path(r'C:\Program Files\Java\jdk-21.0.12.1\bin\java.exe'); JAR=TEST/'backend/target/platform-api-0.1.0-SNAPSHOT.jar'
sys.path.insert(0,str(ROOT/'tests'))
from auth_client import managed_token
JAR=pathlib.Path(os.environ.get('PRODUCTION_TEST_JAR',str(JAR)))
user_token=''
def port():
 s=socket.socket();s.bind(('127.0.0.1',0));p=s.getsockname()[1];s.close();return p
pgport,apiport=port(),port(); data=TEST/('pgdata-'+uuid.uuid4().hex); env=os.environ.copy();env.update(PLATFORM_ADMIN_USERNAME='admin',PLATFORM_ADMIN_PASSWORD='test-password-12345678901234567890',WORKER_TOKEN='test-worker-token-12345678901234567890',POSTGRES_PASSWORD='unused',SERVER_PORT=str(apiport),SPRING_DATASOURCE_URL=f'jdbc:postgresql://127.0.0.1:{pgport}/postgres'); env['PATH']=str(BIN)+os.pathsep+env['PATH']
def run(args): return subprocess.run([str(BIN/(args[0]+'.exe'))]+args[1:],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
def req(path,data=None,worker=False,key=None):
 headers={'Content-Type':'application/json','Authorization':'Bearer '+(env['WORKER_TOKEN'] if worker else user_token),'Idempotency-Key':key or str(uuid.uuid4())}
 try:
  with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{apiport}/api/v1'+path,data=None if data is None else json.dumps(data,ensure_ascii=False).encode(),headers=headers,method='GET' if data is None else 'POST'),timeout=30) as r:return r.status,json.loads(r.read() or b'null')
 except urllib.error.HTTPError as e:return e.code,e.read().decode()
def expect(code,r):
 assert r[0]==code,r
 return r[1]
run(['initdb','-D',str(data),'-U','postgres','-A','trust','--no-locale','-E','UTF8']);run(['pg_ctl','-D',str(data),'-l',str(TEST/'postgres.log'),'-o',f'-h 127.0.0.1 -p {pgport}','-w','start']); app=None
try:
 log=open(TEST/'app.log','w',encoding='utf-8');app=subprocess.Popen([str(JAVA),'-jar',str(JAR)],env=env,stdout=log,stderr=subprocess.STDOUT)
 for _ in range(90):
  try:
   if req('/auth/status')[1].get('configured'):break
  except OSError:pass
  time.sleep(1)
 else:raise RuntimeError('application startup failed')
 user_token=managed_token(f'http://127.0.0.1:{apiport}','admin',env['PLATFORM_ADMIN_PASSWORD'])
 p=expect(201,req('/projects',{'name':'测试项目'}))['id']; p2=expect(201,req('/projects',{'name':'其他项目'}))['id'];novel=expect(201,req('/novels',{'project_id':p,'name':'雨夜'}))['id']; chapter=expect(200,req('/novels/'+novel+'/chapters?project_id='+p,{'title':'雨夜 "\\\n','content':'雨夜，阿青推开门。她终于回到了家。\n制表\t反斜杠\\ 和引号"'}))
 selection={'novelId':novel,'chapters':[{'chapterId':chapter['chapterId'],'version':1}]}; path=f'/projects/{p}/script-generation/tasks'; key=str(uuid.uuid4()); task=expect(201,req(path,selection,key=key));assert expect(200,req(path,selection,key=key))==task;assert req(f'/projects/{p2}/script-generation/tasks',selection)[0]==404
 wid='m3-e2e';expect(200,req('/worker/register',{'workerId':wid,'version':'test','types':['SCRIPT_GENERATION']},True));claim=expect(200,req('/worker/tasks/claim',{'workerId':wid,'types':['SCRIPT_GENERATION']},True)); assert claim['id']==task['taskId'];snap=claim['parameters']['snapshot']
 spec=importlib.util.spec_from_file_location('gen',ROOT/'workers/script-worker/generator.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g);g.validate_input(snap)
 lease={'workerId':wid,'attempt':claim['attempt'],'leaseToken':claim['leaseToken']};bad=dict(lease,result={'invalid':True});assert req('/worker/tasks/'+claim['id']+'/complete',bad,True)[0]==400
 assert req(f'/projects/{p}/script-generation/reviews/{claim["id"]}')[0]==404
 result=g.generate(snap,{'ollama_url':'http://127.0.0.1:11434','model':claim['parameters']['model'],'timeout':180});(TEST/'real-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');report=dict(lease,result=result);expect(200,req('/worker/tasks/'+claim['id']+'/complete',report,True));expect(200,req('/worker/tasks/'+claim['id']+'/complete',report,True));assert req(f'/projects/{p2}/script-generation/reviews/{claim["id"]}')[0]==404
 review=expect(200,req(f'/projects/{p}/script-generation/reviews/{claim["id"]}'));assert review['status']=='PENDING_REVIEW'; decision={'decision':'APPROVE','note':'人工审核通过'};review=expect(200,req(f'/projects/{p}/script-generation/reviews/{claim["id"]}/decision',decision));assert review['status']=='APPROVED' and review['script_id'];expect(200,req(f'/projects/{p}/script-generation/reviews/{claim["id"]}/decision',decision));assert req(f'/projects/{p}/script-generation/reviews/{claim["id"]}/decision',{'decision':'REJECT','note':''})[0]==409
 # Failure evidence remains inspectable and the same lease can replay without overwriting it.
 failed=expect(201,req(path,selection))['taskId']; c=expect(200,req('/worker/tasks/claim',{'workerId':wid,'types':['SCRIPT_GENERATION']},True)); assert c['id']==failed
 lease2={'workerId':wid,'attempt':c['attempt'],'leaseToken':c['leaseToken']}; fail=dict(lease2,error='invalid model JSON',result={'status':'failed','raw_response':'坏响应','prompt':'测试提示','model':'qwen3-4b'})
 expect(200,req('/worker/tasks/'+failed+'/fail',fail,True));expect(200,req('/worker/tasks/'+failed+'/fail',fail,True)); attempts=expect(200,req(f'/projects/{p}/script-generation/tasks/{failed}/attempts'));assert attempts[0]['evidence']['raw_response']=='坏响应';assert req(f'/projects/{p2}/script-generation/tasks/{failed}/attempts')[0]==404
 cancelled=expect(201,req(path,selection))['taskId'];expect(200,req('/slice/tasks/'+cancelled+'/cancel',{}));assert req('/slice/tasks/'+cancelled)[1]['state']=='CANCELLED'
 reject=expect(201,req(path,selection))['taskId'];c=expect(200,req('/worker/tasks/claim',{'workerId':wid,'types':['SCRIPT_GENERATION']},True));assert c['id']==reject; lease3={'workerId':wid,'attempt':c['attempt'],'leaseToken':c['leaseToken']};expect(200,req('/worker/tasks/'+reject+'/complete',dict(lease3,result=result),True));r=expect(200,req(f'/projects/{p}/script-generation/reviews/{reject}/decision',{'decision':'REJECT','note':'需要重写'}));assert r['status']=='REJECTED' and r['script_id'] is None
 print('PASS real Ollama + HTTP: snapshot digest with Chinese/escaping, idempotency, project isolation, invalid result rejection, lease replay, failure evidence, cancellation, approval and rejection')
finally:
 if app:
  app.terminate()
  try:app.wait(timeout=15)
  except subprocess.TimeoutExpired:app.kill();app.wait()
  log.close()
 run(['pg_ctl','-D',str(data),'-m','fast','-w','stop'])

