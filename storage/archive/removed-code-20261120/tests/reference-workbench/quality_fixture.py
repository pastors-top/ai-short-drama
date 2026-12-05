"""Deterministic protocol fixtures ONLY; these do not establish semantic quality."""
import hashlib
import importlib.util
import json
import uuid
from pathlib import Path

spec = importlib.util.spec_from_file_location('quality_fixture_generator', Path(__file__).resolve().parents[2] / 'workers/reference-worker/generator.py')
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

def result_for(task, content, states_override=None):
    params=task['parameters']; snap=params['snapshot']
    creative=snap.get('creativeDraft') or snap.get('creativePlanDraft') or snap.get('creativeStageDraft')
    derived=g._creation.derived_analysis(snap)
    secondary=g._creation.derived_sources(snap) if derived else []
    ledger=[]; omitted=0
    if not creative and not derived:
        if snap.get('qualitySources') or snap.get('segment'):
            units=g._source_units(g._sources(snap))
            ledger=g._extract_evidence({'evidence':[{'sourceUnitId':units[0]['unitId'],'kind':'FACT','claim':'确定性协议测试证据','speaker':''}]},units)
        else:
            ledger,omitted=g._inherited_evidence(snap)
    claims=[{'path':path,'kind':'INFERENCE' if derived else 'FICTION' if creative else 'FACT','speaker':'','support':'SUPPORTED','evidenceIds':[secondary[0]['id']] if derived else [] if creative else [ledger[0]['id']]} for path in g._units(content)]
    states=[]
    if snap.get('creativeDraft'):
        prior=snap.get('creativeContext',{}).get('stateMemory',[])
        before=next((s['after'] for s in prior if s['entity']=='旅人' and s['attribute']=='location'),'UNKNOWN')
        states=[{'entity':'旅人','attribute':'location','before':before,'after':'新城','quote':content,'causeQuote':content if before not in ('UNKNOWN','新城') else ''}]
    if states_override is not None:
        states = states_override
    review={'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],'claims':claims,'states':states}
    memory=g._validate_review(review,content,secondary if derived else ledger,bool(creative),snap.get('creativeContext',{}).get('stateMemory',[]),bool(snap.get('creativeDraft')),derived=derived)
    quality={'version':2,'policy':'DERIVED_ANALYSIS' if derived else 'CREATIVE' if creative else 'FAITHFUL','evidence':ledger,'evidenceOmitted':omitted,'scope':'deterministic-test-only','review':review,'stateMemory':memory,'contentSha256':hashlib.sha256(g._json(content).encode()).hexdigest()}
    if derived:
        quality['derivedSources']=secondary
    if snap.get('analysisPurpose') == 'CREATION_CORE' and snap['type'] == 'REFERENCE_SUMMARY':
        segment=snap['segment']
        quality['readingCoverage']={'version':1,'scope':'read-all-input-not-exhaustive-facts','sourceSha256':segment['sha256'],'start':segment['start'],'end':segment['end']}
    if snap.get('creationStage') == 'CHAPTER_DRAFT':
        quality['creationReview']={'version':1,'contentSha256':quality['contentSha256'],'checks':dict.fromkeys(('canon','plan','continuity'),'PASS'),'findings':[]}
    if g._needs_event_coverage(snap):
        windows=g._coverage_windows(g._sources(snap),snap)
        checks=[]; records=[]
        for window in windows:
            if window['targetBlank']:
                window['events']=[]
            else:
                target=next(unit for unit in window['units'] if unit['inTarget'])
                window['events']=g._event_checklist({'events':[{'obligation':'协议双桩核对本段原文内容','sourceUnitIds':[target['unitId']]}]},window)
                window['events'].append(g._closing_event(window,len(window['events'])))
            for event in window['events']:
                checks.append({'eventId':event['id'],'status':'COVERED','paths':list(g._units(content))[:1],'reason':'Deterministic protocol fixture; no semantic judgment'})
            records.append(g._coverage_record(window))
        quality['eventCoverage']={'version':1,'status':'PASSED','scope':'selected-source-windows','contentSha256':quality['contentSha256'],'windows':records,'checks':checks}
    policy = snap.get('reviewPolicy')
    if policy:
        # A deterministic protocol double, never evidence of actual model calls.
        quality['reviewProof'] = {
            'version': 1, 'status': 'PASSED',
            'attestation': 'worker-observed-local-ollama',
            'distinctDigests': True,
            'generator': policy['generator'], 'reviewer': policy['reviewer'],
            'snapshotSha256': params['snapshotSha256'],
            'contentSha256': quality['contentSha256'],
        }
    result={'content':content,'model':params['model'],'promptVersion':g.PROMPT_VERSION,'metadata':{'snapshotSha256':params['snapshotSha256'],'quality':quality}}
    return refresh_trace(task,result)


def refresh_trace(task,result):
    """Rebind intentional protocol fixture edits; never represents a real model review."""
    quality=result['metadata']['quality'];quality.pop('adaptationTrace',None)
    if task['parameters']['snapshot'].get('adaptationTraceVersion') == 1:
        quality['adaptationTrace']=g._adaptation_trace.build(task['parameters']['snapshot'],result['content'],quality,g._units(result['content']))
    return result


def reviewed_plan(call,session,base,pre,reference_id,chapters,headers):
    """Exercise full reading/core/blueprint/plan HTTP gates with labelled protocol doubles."""
    worker='creation-pipeline-fixture-'+uuid.uuid4().hex[:12]
    kinds=['REFERENCE_SUMMARY','REFERENCE_REDUCE','REFERENCE_CORE_ELEMENTS','REFERENCE_STORY_BLUEPRINT','REFERENCE_CHAPTER_PLAN']
    call('POST','/worker/register',json={'workerId':worker,'version':'protocol-double-only','types':kinds},headers=headers())
    project=pre.split('/')[2]
    def claim(kind,expected=None):
        response=session.post(base+'/worker/tasks/claim',json={'workerId':worker,'types':[kind]},headers=headers(),timeout=30)
        if response.status_code==204:return None
        response.raise_for_status();task=response.json()
        assert task['projectId']==project and task['parameters']['snapshot']['referenceId']==reference_id, 'Exclusive test queue contains an unrelated task'
        if expected:assert task['id']==expected
        return task
    def complete(task,content):
        call('POST','/worker/tasks/'+task['id']+'/complete',json={'workerId':worker,'attempt':task['attempt'],'leaseToken':task['leaseToken'],'result':result_for(task,content)},headers=headers())
    progress=call('POST',pre+f'/references/{reference_id}/analysis')
    for _ in range(progress['total']+20):
        if progress['rootReady']:break
        changed=False
        for kind in ('REFERENCE_SUMMARY','REFERENCE_REDUCE'):
            while (task:=claim(kind)) is not None:
                complete(task,'这是完整输入对应的协议测试摘要，不构成模型语义验收。');changed=True
        progress=call('GET',pre+f'/references/{reference_id}/analysis')
        assert changed or progress['rootReady'],progress
    assert progress['rootReady']
    assert call('GET',pre+'/creative/pipeline')['analysisVersion'] is not None
    values={
        'CORE_ELEMENTS':dict.fromkeys(('summary','themes','characters','world','conflicts','structure'),'已审摘要的二级分析，非原文事实证明。'),
        'STORY_BLUEPRINT':dict.fromkeys(('title','premise','world','characters','conflict','masterOutline','ending','immutableRules'),'独立新世界中的明确创作设定。'),
        'CHAPTER_PLAN':{'chapters':[{'title':c['title'],'brief':c['brief']} for c in chapters]},
    }
    version=None
    for stage,content in values.items():
        body={'referenceId':reference_id,'stage':stage}
        if stage=='STORY_BLUEPRINT':body['direction']='构建独立的新故事，遵守已审设定及连续状态。'
        task_id=call('POST',pre+'/creative/stage-tasks',headers={'Idempotency-Key':str(uuid.uuid4())},json=body)['taskId']
        task=claim('REFERENCE_'+stage,task_id);assert task is not None
        complete(task,content)
        version=call('POST',pre+'/reviews/'+task_id+'/decision',json={'decision':'APPROVE','note':'Protocol fixture only'})['versionId']
    return call('POST',pre+'/creative/plans',json={'referenceId':reference_id,'chapterPlanVersionId':version})
