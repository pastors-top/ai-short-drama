"""Run ONLY against an isolated test API/database with a test worker token.
Set TEST_API_URL, TEST_USERNAME, TEST_PASSWORD, TEST_WORKER_TOKEN and TEST_EXCLUSIVE_QUEUE=1.
The API must own a dedicated test database: worker claim has no project filter.
Creates test projects; all model/reviewer outputs are labelled protocol doubles.
"""
import json
import os
import uuid
import requests
from quality_fixture import result_for, refresh_trace, reviewed_plan

if os.environ.get('TEST_EXCLUSIVE_QUEUE') != '1':
    raise RuntimeError('Use a dedicated isolated API/database and set TEST_EXCLUSIVE_QUEUE=1; worker claim is not project-scoped')

base = os.environ['TEST_API_URL'].rstrip('/') + '/api/v1'
worker_token = os.environ['TEST_WORKER_TOKEN']
s = requests.Session()
r = s.post(base + '/auth/login', json={'username': os.environ['TEST_USERNAME'], 'password': os.environ['TEST_PASSWORD']}, headers={'X-Studio-Login': '1'}, timeout=20)
r.raise_for_status()
s.headers['X-CSRF-Token'] = r.json()['csrfToken']

def call(method, path, **kwargs):
    response = s.request(method, base + path, timeout=30, **kwargs)
    response.raise_for_status()
    return response.json()

def key(): return {'Idempotency-Key': str(uuid.uuid4())}
def worker_headers(): return {'Authorization': 'Bearer ' + worker_token}
def run_worker(task_id, content):
    task = call('POST', '/worker/tasks/claim', json={'workerId': 'rw-regression', 'types': ['REFERENCE_NOVEL_GENERATE', 'REFERENCE_SCRIPT']}, headers=worker_headers())
    assert task['id'] == task_id
    result = result_for(task, content)
    # Missing protocol must not become SUCCEEDED merely because JSON is valid.
    invalid = json.loads(json.dumps(result)); invalid['metadata'].pop('quality')
    rejected = s.post(base + '/worker/tasks/' + task_id + '/complete', json={'workerId':'rw-regression','attempt':task['attempt'],'leaseToken':task['leaseToken'],'result':invalid}, headers=worker_headers())
    assert rejected.status_code == 400, rejected.text
    call('POST', '/worker/tasks/' + task_id + '/complete', json={'workerId': 'rw-regression', 'attempt': task['attempt'], 'leaseToken': task['leaseToken'], 'result': result}, headers=worker_headers())
    return task

project = call('POST', '/projects', json={'name': 'isolated reference workbench regression'}, headers=key())['id']
other = call('POST', '/projects', json={'name': 'isolated reference scope regression'}, headers=key())['id']
pre = f'/projects/{project}/novel-workbench'
call('PUT', pre + '/mode', json={'mode': 'ORIGINAL'})
source = '前置信息😀\n第一百五十五章 上\n甲😀乙\n第一百五十七章 下\n文字\n第三百三十七章至第三百六十七章 合\n结尾' + '长' * 5000
ref = call('POST', pre + '/references', files={'file': ('source.txt', source.encode('utf8'), 'text/plain')}, data={'encoding': 'UTF-8'})
rid = ref['id']
chapters = call('GET', pre + f'/references/{rid}/chapters')['items']
assert len(chapters) == 4 and chapters[0]['title'] == '标题前内容'
assert chapters[2]['warnings'] and chapters[3]['warnings']
part = call('GET', pre + f'/references/{rid}/chapters/1', params={'offset': 12, 'limit': 2})
expected = source[chapters[1]['start']:chapters[1]['end']]
assert part['text'] == expected[12:14]
assert s.get(base + f'/projects/{other}/novel-workbench/references/{rid}/chapters').status_code == 404
assert s.post(base + pre + f'/references/{rid}/analysis/range', json={'start': 0.5, 'end': 3}).status_code == 400
# Only the first fixed segment is analyzed; the selected range becomes usable
# while the full-reference root remains incomplete.
call('POST', '/worker/register', json={'workerId': 'rw-scope-regression', 'version': 'test', 'types': ['REFERENCE_SUMMARY', 'REFERENCE_REDUCE', 'REFERENCE_SETTINGS']}, headers=worker_headers())
call('POST', pre + f'/references/{rid}/analysis/range', json={'start': 0, 'end': 10})
def finish_claim(kind, content):
    task = call('POST', '/worker/tasks/claim', json={'workerId': 'rw-scope-regression', 'types': [kind]}, headers=worker_headers())
    result = result_for(task, content)
    if kind == 'REFERENCE_SUMMARY':
        # A forged quote with a recomputed identity still must fail against DB text.
        import hashlib
        from quality_fixture import g
        invalid = json.loads(json.dumps(result)); item=invalid['metadata']['quality']['evidence'][0]
        old=item.pop('id'); item['quote']='伪' * len(item['quote']); item['id']=hashlib.sha256(g._json(item).encode()).hexdigest()[:16]
        for claim in invalid['metadata']['quality']['review']['claims']: claim['evidenceIds']=[item['id']]
        refresh_trace(task,invalid)
        rejected=s.post(base + '/worker/tasks/' + task['id'] + '/complete', json={'workerId':'rw-scope-regression','attempt':task['attempt'],'leaseToken':task['leaseToken'],'result':invalid},headers=worker_headers())
        assert rejected.status_code==400,rejected.text
    call('POST', '/worker/tasks/' + task['id'] + '/complete', json={'workerId': 'rw-scope-regression', 'attempt': task['attempt'], 'leaseToken': task['leaseToken'], 'result': result}, headers=worker_headers())
    return task
finish_claim('REFERENCE_SUMMARY', '所选分段摘要')
progress = call('GET', pre + f'/references/{rid}/analysis/range', params={'start': 0, 'end': 10})
assert progress['succeeded'] == progress['total'] == 1 and not progress['rootReady']
finish_claim('REFERENCE_REDUCE', '所选范围汇总')
progress = call('GET', pre + f'/references/{rid}/analysis/range', params={'start': 0, 'end': 10})
first_segment_end = call('GET', pre + f'/references/{rid}/segments')['items'][0]['end']
assert progress['rootReady'] and progress['coveredEnd'] == first_segment_end
assert not call('GET', pre + f'/references/{rid}/analysis')['rootReady']
tid = call('POST', pre + '/tasks', headers=key(), json={'type': 'REFERENCE_SETTINGS', 'referenceId': rid, 'sourceRange': {'start': 0, 'end': 10}})['taskId']
scoped = finish_claim('REFERENCE_SETTINGS', {'premise':'故事','world':'世界','characters':'人物','conflict':'冲突'})
assert scoped['id'] == tid and scoped['parameters']['snapshot']['sourceRange']['coveredEnd'] == first_segment_end
call('POST', pre + '/reviews/' + tid + '/decision', json={'decision':'APPROVE', 'note':''})
call('PUT', pre + '/mode', json={'mode': 'CREATION'})
assert call('GET', pre)['reference']['id'] == rid
call('POST', '/worker/register', json={'workerId': 'rw-regression', 'version': 'test', 'types': ['REFERENCE_NOVEL_GENERATE', 'REFERENCE_SCRIPT']}, headers=worker_headers())
# Local excerpt plans cannot bypass complete original-book reading and new-story canon.
legacy = s.post(base + pre + '/creative/plan-tasks', headers=key(), json={'referenceId':rid,'start':0,'end':10,'direction':'原创旅人故事'})
assert legacy.status_code == 409, legacy.text
legacy = s.post(base + pre + '/creative/plans', json={'referenceId':rid,'chapters':[{'title':'旅人','brief':'抵达新城','start':0,'end':10}]})
assert legacy.status_code == 400, legacy.text
pipeline = call('GET', pre + '/creative/pipeline')
assert not pipeline['analysis']['rootReady'] and not pipeline['stages']['CORE_ELEMENTS']['ready']
# Full reading -> reviewed core -> new-story canon -> reviewed chapter plan precedes lineage.
lineage = reviewed_plan(call,s,base,pre,rid,[{'title':'一','brief':'抵达新城。'},{'title':'二','brief':'留在新城。'}],worker_headers)
a,b=[c['id'] for c in lineage['chapters']]
def create_chapter(chapter, text):
    tid=call('POST',pre+f'/creative/plans/{lineage["id"]}/chapters/{chapter}/generate',headers=key())['taskId']
    claimed=run_worker(tid,text)
    vid=call('POST',pre+'/reviews/'+tid+'/decision',json={'decision':'APPROVE','note':''})['versionId']
    call('POST',pre+f'/episodes/{chapter}/novel-versions/{vid}/adopt')
    return vid,claimed
a1,_=create_chapter(a,'一位旅人来到新城。')
b1,btask=create_chapter(b,'旅人仍在新城。')
assert btask['parameters']['snapshot']['creativeContext']['previousChapter']['versionId']==a1
assert btask['parameters']['snapshot']['creativeContext']['stateMemory'][0]['originVersionId']==a1
a2,_=create_chapter(a,'旅人再次来到新城。')
assert s.post(base+pre+f'/episodes/{b}/novel-versions/{b1}/adopt').status_code==409
assert s.post(base+pre+f'/creative/plans/{lineage["id"]}/publish').status_code==409
b2,_=create_chapter(b,'旅人仍在新城。')
assert b2 != b1
publication = call('POST', pre + f'/creative/plans/{lineage["id"]}/publish')
assert publication['publicationVerified'] is True
newref = publication['id']
assert newref != rid and call('GET', pre)['reference']['id'] == newref
call('PUT', pre + '/mode', json={'mode': 'ORIGINAL'})
assert call('GET', pre)['reference']['id'] == rid
current = call('GET', pre)
settings = call('POST', pre + '/settings/versions', json={'expectedVersionId': current['settings']['id'] if current['settings'] else None, 'content': {'premise': '故事', 'world': '世界', 'characters': '人物', 'conflict': '冲突'}})
eid = str(uuid.uuid4())
current = call('GET', pre)
outline = call('POST', pre + '/outlines/versions', json={'expectedVersionId': current['outline']['id'] if current['outline'] else None, 'content': {'episodes': [{'episodeId': eid, 'number': 1, 'title': '第一集', 'summary': '故事梗概', 'ranges': [{'referenceId': rid, 'start': 0, 'end': 10}]}]}})
state = call('GET', pre)
novel_id = state['episodes'][0]['adoptedNovelVersionId']
assert s.post(base+pre+'/tasks',headers=key(),json={'type':'REFERENCE_NOVEL_GENERATE','referenceId':rid}).status_code==400
tid = call('POST', pre + '/tasks', headers=key(), json={'type': 'REFERENCE_SCRIPT', 'referenceId': rid, 'settingsVersionId': settings['id'], 'outlineVersionId': outline['id'], 'episodeId': eid, 'novelVersionId': novel_id})['taskId']
run_worker(tid, '场景一：旅人抵达。')
script_id = call('POST', pre + '/reviews/' + tid + '/decision', json={'decision': 'APPROVE', 'note': ''})['versionId']
call('POST', pre + f'/episodes/{eid}/script-versions/{script_id}/adopt')
manual = call('POST', pre + f'/episodes/{eid}/script-versions', json={'content': '人工修订剧本。', 'expectedVersionId': script_id})
assert manual['sourceType'] == 'MANUAL' and not manual['adopted'] and manual['content'] == '人工修订剧本。'
assert s.post(base + pre + f'/episodes/{eid}/script-versions', json={'content': '过期编辑', 'expectedVersionId': None}).status_code == 409
payload = {'scenes': [{'title': '城门', 'content': '旅人抵达。', 'shots': [{'action': '旅人走近城门', 'durationMs': 3000}]}], 'acceptStale': False}
url = pre + f'/episodes/{eid}/script-versions/{script_id}/handoff'
first = call('POST', url, json=payload)
assert call('POST', url, json=payload)['scriptId'] == first['scriptId']
payload['scenes'][0]['title'] = '不同场景'
assert s.post(base + url, json=payload).status_code == 409
assert s.post(base + f'/projects/{other}/novel-workbench/episodes/{eid}/script-versions/{script_id}/handoff', json=payload).status_code == 404
export = call('GET', f'/projects/{project}/script-authoring/scripts/{first["scriptId"]}/export')
assert export['episodes'][0]['scenes'][0]['shots'][0]['action'] == '旅人走近城门'
print('Reference workbench isolated regression passed; worker results were deterministic test doubles.')
