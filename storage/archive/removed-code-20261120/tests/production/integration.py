"""Isolated real PostgreSQL + HTTP orchestration tests. Model reports are test doubles.
Run after building the isolated jar. Does not touch any existing database or server.
"""
import json, os, secrets, socket, subprocess, sys, time, urllib.request, urllib.error, uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests'))
from auth_client import managed_token
WORK=ROOT/'.temp/20261112-production-test';WORK.mkdir(exist_ok=True)
PG=ROOT/'.temp/20261111-control-plane-test/pgsql/bin'
JAVA=Path(r'C:\Program Files\Java\jdk-21.0.12.1\bin\java.exe')
JAR=Path(os.environ.get('PRODUCTION_TEST_JAR',str(ROOT/'backend/target/platform-api-0.1.0-SNAPSHOT.jar')))
def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
pgport,apiport=port(),port();data=WORK/('pg-'+uuid.uuid4().hex)
user,worker=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
env=dict(os.environ,PLATFORM_ADMIN_USERNAME='admin',PLATFORM_ADMIN_PASSWORD=user,WORKER_TOKEN=worker,POSTGRES_PASSWORD='',SERVER_PORT=str(apiport),SPRING_DATASOURCE_URL=f'jdbc:postgresql://127.0.0.1:{pgport}/postgres',SERVER_ERROR_INCLUDE_MESSAGE='always')
app=None
def pg(*args):subprocess.run([str(PG/(args[0]+'.exe')),*args[1:]],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
def req(path,body=None,w=False,method=None,key=None):
    headers={'Authorization':'Bearer '+(worker if w else user),'Content-Type':'application/json','Idempotency-Key':key or str(uuid.uuid4())}
    request=urllib.request.Request(f'http://127.0.0.1:{apiport}/api/v1'+path,headers=headers,data=None if body is None else json.dumps(body,ensure_ascii=False).encode(),method=method or ('GET' if body is None else 'POST'))
    try:
        with urllib.request.urlopen(request,timeout=15) as r:return r.status,json.loads(r.read() or b'null')
    except urllib.error.HTTPError as e:return e.code,e.read().decode()
def ok(response,code=200):
    assert response[0]==code,response;return response[1]
def wait_run(project,rid,state):
    for _ in range(45):
        run=ok(req(f'/projects/{project}/productions/{rid}'))
        if run['state']==state:return run
        time.sleep(.2)
    raise AssertionError(run)
def claim(kind):return ok(req('/worker/tasks/claim',{'workerId':'test-crew','types':[kind]},True))

def cannot_claim(worker_id,kind):
    assert req('/worker/tasks/claim',{'workerId':worker_id,'types':[kind]},True)[0]==204

def video_result(task,sha='a',size=123):
    params=task['parameters']
    return {'objectKey':f'videos/{task["projectId"]}/{task["id"]}/{task["attempt"]}.mp4','sha256':sha*64,'sizeBytes':size,'mediaType':'video/mp4','durationMs':round(params['frames']*1000/params['fps']),'width':params['width'],'height':params['height']}
def report(task,result=None,error=None):
    body={'workerId':'test-crew','attempt':task['attempt'],'leaseToken':task['leaseToken']}
    body.update({'error':error} if error else {'result':result})
    return req('/worker/tasks/'+task['id']+('/fail' if error else '/complete'),body,True)
def action(project,run,kind,**extra):return req(f'/projects/{project}/productions/{run["id"]}/actions',{'revision':run['revision'],'action':kind,**extra})
plan={'title':'雨夜重逢','summary':'阿青回家，终于与朋友重逢。','shots':[{'title':'旧门','narration':'雨夜，阿青推开旧门。','prompt':'A woman in a blue coat opens an old door.'},{'title':'重逢','narration':'灯光中，朋友仍在等她。','prompt':'A man waits under a warm lamp.'}]}
try:
    pg('initdb','-D',str(data),'-U','postgres','-A','trust','--no-locale','-E','UTF8');pg('pg_ctl','-D',str(data),'-l',str(WORK/'postgres.log'),'-o',f'-h 127.0.0.1 -p {pgport}','-w','start')
    log=open(WORK/'api.log','w',encoding='utf-8');app=subprocess.Popen([str(JAVA),'-jar',str(JAR)],env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(60):
        try:
            if req('/auth/status')[1].get('configured'):break
        except OSError:pass
        time.sleep(.5)
    else:raise RuntimeError('API startup failed')
    user=managed_token(f'http://127.0.0.1:{apiport}','admin',env['PLATFORM_ADMIN_PASSWORD'])
    project=ok(req('/projects',{'name':'制作编排测试'}),201)['id'];other=ok(req('/projects',{'name':'隔离测试'}),201)['id']
    ok(req('/worker/register',{'workerId':'test-crew','version':'test','types':['PRODUCTION_SCRIPT','VIDEO','PRODUCTION_AUDIO','PRODUCTION_RENDER']},True))
    ok(req(f'/projects/{project}/novel-workbench/mode',{'mode':'ORIGINAL'},method='PUT'))
    boundary='production-'+uuid.uuid4().hex
    payload=(f'--{boundary}\r\nContent-Disposition: form-data; name="encoding"\r\n\r\nUTF-8\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="novel.txt"\r\nContent-Type: text/plain\r\n\r\n雨夜阿青回家。\r\n--{boundary}--\r\n').encode('utf-8')
    upload=urllib.request.Request(f'http://127.0.0.1:{apiport}/api/v1/projects/{project}/novel-workbench/references',data=payload,headers={'Authorization':'Bearer '+user,'Content-Type':'multipart/form-data; boundary='+boundary})
    with urllib.request.urlopen(upload) as response: json.load(response)
    reference=ok(req(f'/projects/{project}/novel-workbench'))['reference']['id']
    body={'referenceId':reference,'start':0,'end':7,'shots':2,'style':'CINEMATIC','aspect':'PORTRAIT','narration':True,'brief':'','quality':'STANDARD'};key=str(uuid.uuid4())
    assert req(f'/projects/{project}/productions',dict(body,start=4294967296))[0]==400
    run=ok(req(f'/projects/{project}/productions',body,key=key));rid=run['id']
    assert ok(req(f'/projects/{project}/productions',body,key=key))['id']==rid
    assert req(f'/projects/{project}/productions',dict(body,shots=4),key=key)[0]==409
    assert req(f'/projects/{other}/productions/{rid}')[0]==404
    assert req(f'/projects/{uuid.uuid4()}/productions')[0]==404
    assert req(f'/projects/{project}/productions',body)[0]==409
    task=claim('PRODUCTION_SCRIPT');assert task['parameters']['sourceText']=='雨夜阿青回家。'
    assert report(task,{'plan':{},'model':task['parameters']['model']})[0]==400
    result={'plan':plan,'model':task['parameters']['model']};ok(report(task,result));ok(report(task,result))
    run=wait_run(project,rid,'REVIEW')
    assert run['stage']=='SCRIPT'
    assert action(other,run,'approve',plan=plan)[0]==404
    assert action(project,dict(run,revision=0),'approve',plan=plan)[0]==409
    assert action(project,run,'save',plan=dict(plan,shots=[]))[0]==400
    before_save=run
    plan['title']='雨夜重逢 · 已保存'
    run=ok(action(project,run,'save',plan=plan))
    assert run['revision']==before_save['revision']+1 and run['state']=='REVIEW' and len(run['steps'])==1
    assert ok(req(f'/projects/{project}/productions/{rid}'))['plan']['title']==plan['title']
    assert action(project,before_save,'approve',plan=plan)[0]==409
    run=ok(action(project,run,'approve',plan=plan));assert run['stage']=='MEDIA'
    assert run['mediaWorkerId']=='test-crew'
    for wid,kinds in [('other-crew',['VIDEO','PRODUCTION_AUDIO','PRODUCTION_RENDER']),('video-only',['VIDEO'])]:
        ok(req('/worker/register',{'workerId':wid,'version':'test','types':kinds},True))
        for kind in ('VIDEO','PRODUCTION_AUDIO'):cannot_claim(wid,kind)
    ids=[s['taskId'] for s in run['steps'] if s['current']];assert len(ids)==5
    expired=claim('VIDEO')
    pg('psql','-h','127.0.0.1','-p',str(pgport),'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c',f"UPDATE generation_tasks SET lease_expires_at=now()-interval '1 second',created_at=created_at-interval '1 minute' WHERE id='{expired['id']}'")
    cannot_claim('other-crew','VIDEO')
    failed=claim('VIDEO');assert failed['id']==expired['id'] and failed['attempt']==expired['attempt']+1
    assert report(expired,error='stale failure')[0]==409
    ok(report(failed,error='test inference failure'));run=wait_run(project,rid,'FAILED')
    assert req(f'/projects/{project}/productions',body)[0]==409
    assert action(project,run,'retry',quality='UNKNOWN')[0]==400
    run=ok(action(project,run,'retry',quality='DRAFT'));assert len(run['steps'])==6
    for kind in ('VIDEO','VIDEO','PRODUCTION_AUDIO','PRODUCTION_AUDIO'):
        t=claim(kind);audio=kind=='PRODUCTION_AUDIO'
        if t['parameters'].get('frames')==9: assert t['parameters']['width']==144
        r={'objectKey':f'audio/{project}/{t["id"]}/{t["attempt"]}.wav','sha256':'a'*64,'sizeBytes':123,'mediaType':'audio/wav','durationMs':2000,'voiceId':t['parameters']['voiceId'],'engine':'Windows SAPI.SpVoice'} if audio else video_result(t)
        assert report(t,dict(r,durationMs=120001))[0]==400
        if not audio:
            assert report(t,dict(r,width=r['width']+16))[0]==400
            assert report(t,dict(r,sizeBytes=123.5))[0]==400
        ok(report(t,r))
    run=wait_run(project,rid,'REVIEW');assert run['stage']=='MEDIA'
    old=[s['taskId'] for s in run['steps'] if s['current'] and s['slot']=='media:0:video'][0]
    run=ok(action(project,run,'regenerate',slot='media:0:video'));assert any(s['taskId']==old and not s['current'] for s in run['steps'])
    t=claim('VIDEO');ok(report(t,video_result(t,'b',222)))
    run=wait_run(project,rid,'REVIEW');run=ok(action(project,run,'approve'));assert run['stage']=='RENDER'
    cannot_claim('other-crew','PRODUCTION_RENDER')
    t=claim('PRODUCTION_RENDER');assert len(t['parameters']['clips'])==2
    assert t['parameters']['clips'][0]['video']['sha256']=='b'*64
    assert t['parameters']['clips'][0]['audio']['key'].startswith('audio/'+project)
    ok(report(t,{'objectKey':f'renders/{project}/{t["id"]}/1.mp4','sha256':'c'*64,'sizeBytes':333,'mediaType':'video/mp4','durationMs':4100,'width':720,'height':1280}))
    run=wait_run(project,rid,'SUCCEEDED');assert next(s for s in run['steps'] if s['slot']=='render')['assetId']
    second=ok(req(f'/projects/{project}/productions',body));second=ok(action(project,second,'cancel'));assert second['state']=='CANCELLED'
    assert req('/worker/tasks/claim',{'workerId':'test-crew','types':['PRODUCTION_SCRIPT']},True)[0]==204
    for wid in ('test-crew','other-crew'):
        ok(req('/worker/register',{'workerId':wid,'version':'test','types':['PRODUCTION_SCRIPT']},True))
    third=ok(req(f'/projects/{project}/productions',body));t=claim('PRODUCTION_SCRIPT');ok(report(t,{'plan':plan,'model':t['parameters']['model']}))
    third=wait_run(project,third['id'],'REVIEW');third=ok(action(project,third,'approve',plan=plan))
    assert third['mediaWorkerId'] is None
    cannot_claim('video-only','VIDEO')
    ok(req('/worker/register',{'workerId':'test-crew','version':'test','types':['PRODUCTION_SCRIPT','VIDEO','PRODUCTION_AUDIO','PRODUCTION_RENDER']},True))
    for _ in range(45):
        third=ok(req(f'/projects/{project}/productions/{third["id"]}'))
        if third['mediaWorkerId']=='test-crew':break
        time.sleep(.2)
    assert third['mediaWorkerId']=='test-crew'
    running=claim('VIDEO');third=ok(action(project,third,'cancel'))
    cannot_claim('test-crew','PRODUCTION_AUDIO')
    assert report(running,video_result(running))[0]==409
    ok(req('/worker/tasks/'+running['id']+'/cancelled',{'workerId':'test-crew','attempt':running['attempt'],'leaseToken':running['leaseToken']},True))
    assert ok(req(f'/projects/{project}/productions/{third["id"]}'))['state']=='CANCELLED'
    print('PASS: migrations, source snapshot, idempotency, project isolation, saved-script persistence, revision conflicts, worker placement/reconnect, lease recovery without moving assets, strict media validation, failure-only retry, regeneration/history, render handoff, queued/running cancellation')
finally:
    if app:
        app.terminate()
        try:app.wait(timeout=15)
        except subprocess.TimeoutExpired:app.kill();app.wait()
        log.close()
    if data.exists():pg('pg_ctl','-D',str(data),'-m','fast','-w','stop')
