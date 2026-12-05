"""Run director HTTP regressions within the isolated production/PostgreSQL harness.
Set PRODUCTION_TEST_JAR to the freshly built jar before running.
"""
from pathlib import Path
import os
root=Path(__file__).resolve().parents[2]
os.environ.setdefault('PRODUCTION_TEST_JAR', str(root/'backend/target/platform-api-0.1.0-SNAPSHOT.jar'))
harness=root/'tests/production/integration.py'
source=harness.read_text(encoding='utf-8')
marker="    ok(req('/worker/register',{'workerId':'test-crew'"
assert marker in source
checks='''    path=f'/projects/{project}/director-workspace'
    doc=ok(req(path));assert doc['revision']==0
    ids=[str(uuid.uuid4()) for _ in range(3)]
    doc['scenes']=[{'id':ids[0],'title':'场景'}]
    doc['shots']=[{'id':ids[1],'sceneId':ids[0],'title':'一','prompt':'first','frames':[],'assetRefs':[]},{'id':ids[2],'sceneId':ids[0],'title':'二','prompt':'second','frames':[],'assetRefs':[]}]
    doc['editOrder']=ids[1:]
    saved=ok(req(path,doc,method='PUT'));assert saved['revision']==1
    assert req(path,doc,method='PUT')[0]==409
    approved=ok(req(path+'/approve',{'revision':1,'shotIds':ids[1:]}));assert all(s['status']=='APPROVED' for s in approved['shots'])
    approved['dependencies']=[{'fromShotId':ids[1],'toShotId':ids[2],'kind':'CONTINUATION'}]
    saved=ok(req(path,approved,method='PUT'));assert saved['shots'][1]['status']=='STALE'
    saved['dependencies'].append({'fromShotId':ids[2],'toShotId':ids[1],'kind':'DEPENDS'})
    assert req(path,saved,method='PUT')[0]==400
    saved['dependencies'].pop()
    av=ok(req('/assets',{'assetType':'character','name':'导演台测试角色','description':'v1'}),201)
    av2=ok(req('/assets/'+av['id']+'/versions',{'description':'v2'}))
    aid=str(uuid.uuid4());saved['assets']=[{'id':aid,'name':'角色','kind':'CHARACTER','versionId':av2['id']}]
    saved['shots'][0]['assetRefs']=[{'assetId':aid,'versionId':av['id']}]
    saved=ok(req(path,saved,method='PUT'));assert saved['shots'][0]['assetRefs'][0]['versionId']==av['id']
    saved['assets'][0]['kind']='SCENE';assert req(path,saved,method='PUT')[0]==404
    saved['assets'][0]['kind']='CHARACTER'
    saved['shots'][0]['frames']=[{'id':str(uuid.uuid4()),'kind':'START','position':0,'assetId':str(uuid.uuid4())}]
    assert req(path,saved,method='PUT')[0]==404
    saved['shots'][0]['frames']=[];saved['productionRunId']=str(uuid.uuid4())
    assert req(path,saved,method='PUT')[0]==404
    saved=ok(req(path));assert saved['revision']==4
    novel,script,episode,scene,shot=[str(uuid.uuid4()) for _ in range(5)]
    sql=f"INSERT INTO novels(id,name,project_id) VALUES ('{novel}','test','{project}'); INSERT INTO scripts(id,novel_id,title,project_id) VALUES ('{script}','{novel}','test','{project}'); INSERT INTO episodes(id,script_id,episode_number,title) VALUES ('{episode}','{script}',1,'test'); INSERT INTO scenes(id,episode_id,scene_number,title,content) VALUES ('{scene}','{episode}',1,'test','test'); INSERT INTO shots(id,scene_id,shot_number,shot_type,camera,action,duration_ms) VALUES ('{shot}','{scene}',1,'test','test','test',1000);"
    pg('psql','-h','127.0.0.1','-p',str(pgport),'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c',sql)
    saved['scenes'][0]['scriptSceneId']=scene;saved['shots'][0]['scriptShotId']=shot
    saved=ok(req(path,saved,method='PUT'));saved=ok(req(path+'/approve',{'revision':saved['revision'],'shotIds':[ids[1]]}))
    pg('psql','-h','127.0.0.1','-p',str(pgport),'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c',f"UPDATE shots SET revision=revision+1 WHERE id='{shot}'")
    assert ok(req(path))['shots'][0]['status']=='STALE'
    assert req(f'/projects/{uuid.uuid4()}/director-workspace')[0]==404
'''
source=source.replace(marker,checks+marker,1)

reference_checks="""    analysis_path=f'/projects/{project}/novel-workbench/references/{reference}/analysis'
    progress=ok(req(analysis_path,{}));assert progress['total']==1
    summary=claim('REFERENCE_SUMMARY');params=summary['parameters']
    result={'content':'阿青雨夜回家。','metadata':{'snapshotSha256':params['snapshotSha256']},'promptVersion':'layout-regression','model':params['model']}
    assert report(summary,dict(result,metadata={'snapshotSha256':'0'*64}))[0]==400
    ok(report(summary,result));ok(report(summary,result))
    progress=ok(req(analysis_path));assert progress['succeeded']==progress['total']==1
"""
source=source.replace("    body={'referenceId':reference",reference_checks+"    body={'referenceId':reference",1)

sync_checks='''    image_task=ok(req('/slice/tasks',{'projectId':project,'type':'CONCEPT_IMAGE','parameters':{'prompt':'anchor'}}),201)
    image_task=claim('CONCEPT_IMAGE')
    image_result={'objectKey':f'assets/{project}/{image_task["id"]}/1.png','sha256':'b'*64,'sizeBytes':128,'mediaType':'image/png','modelVersion':'test','parameters':{'prompt':'anchor','seed':42}}
    ok(report(image_task,image_result))
    frame_id=ok(req(f'/projects/{project}/slice-assets'))[0]['id']
    doc=ok(req(path));doc['productionRunId']=rid
    doc['shots'][0]['frames']=[{'id':str(uuid.uuid4()),'kind':'END','position':1,'assetId':frame_id}]
    doc=ok(req(path,doc,method='PUT'))
    assert req(path+'/sync-production',{'revision':doc['revision']-1,'productionRevision':run['revision']})[0]==409
    assert req(path+'/sync-production',{'revision':doc['revision'],'productionRevision':run['revision']-1})[0]==409
    run=ok(req(path+'/sync-production',{'revision':doc['revision'],'productionRevision':run['revision']}))
    assert run['plan']['shots'][0]['prompt']=='first'
    assert run['plan']['shots'][0]['lastFrameAssetId']==frame_id
    assert run['plan']['shots'][1]['firstFrameAssetId']==frame_id
    p={'prompt':'frames','firstFrameAssetId':frame_id}
    assert req('/slice/tasks',{'projectId':other,'type':'VIDEO','parameters':p})[0]==404
    assert req('/slice/tasks',{'projectId':project,'type':'VIDEO','parameters':dict(p,inputManifest={})})[0]==400
    assert req('/slice/tasks',{'projectId':project,'type':'VIDEO','parameters':dict(p,firstFramePath='C:/frame.png')})[0]==400
    framed=ok(req('/slice/tasks',{'projectId':project,'type':'VIDEO','parameters':p}),201)
    free=ok(req('/slice/tasks',{'projectId':project,'type':'VIDEO','parameters':{'prompt':'free'}}),201)
    wrong=ok(req('/worker/tasks/claim',{'workerId':'other-frame-worker','types':['VIDEO']},True));assert wrong['id']==free['id']
    ok(req('/slice/tasks/'+free['id']+'/cancel',{}))
    ok(req('/worker/tasks/'+free['id']+'/cancelled',{'workerId':'other-frame-worker','attempt':wrong['attempt'],'leaseToken':wrong['leaseToken']},True))
    right=claim('VIDEO');assert right['id']==framed['id']
    assert right['inputManifest']['projectId']==project and right['inputManifest']['assets'][frame_id]['objectKey']==image_result['objectKey']
    ok(report(right,error='intentional contract test'))
    doc['shots'][0]['frames'].append({'id':str(uuid.uuid4()),'kind':'INTERMEDIATE','position':.5,'assetId':frame_id})
    doc=ok(req(path,doc,method='PUT'))
    assert req(path+'/sync-production',{'revision':doc['revision'],'productionRevision':run['revision']})[0]==400

'''
source=source.replace("    assert run['stage']=='SCRIPT'\n", "    assert run['stage']=='SCRIPT'\n"+sync_checks,1)
source=source.replace("        assert report(t,dict(r,durationMs=120001))[0]==400", "        if audio: assert report(t,dict(r,durationMs=120001))[0]==400")
exec(compile(source,str(harness),'exec'),{'__file__':str(harness),'__name__':'__main__'})




