"""Dedicated-database HTTP acceptance; TEST_EXCLUSIVE_QUEUE=1 is required.

Runs integration.py first, including full reviewed creation prerequisites.
All model/reviewer results are protocol doubles, not semantic acceptance.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import time
import uuid

from quality_fixture import g, result_for, refresh_trace, reviewed_plan

existing = runpy.run_path(str(Path(__file__).with_name('integration.py')))
call, session, base = (existing[key] for key in ('call', 's', 'base'))
key, worker_headers = (existing[name] for name in ('key', 'worker_headers'))
report = {'checks': [], 'modelEvidence': 'deterministic protocol doubles only'}


def checked(name, **details):
    report['checks'].append({'name': name, 'passed': True, **details})
    print('PASS ' + name, flush=True)


project = call('POST', '/projects', json={'name': 'long novel retrieval acceptance'}, headers=key())['id']
other = call('POST', '/projects', json={'name': 'long novel scope isolation'}, headers=key())['id']
pre = f'/projects/{project}/novel-workbench'
call('PUT', pre + '/mode', json={'mode': 'ORIGINAL'})
text = '序言😀\n第一章 交接\n甲把蓝钥匙交给乙。乙始终持有钥匙。\n第二章 真相\n长眉说只录取一人。长眉随后承认是在骗人。\n第三章 结尾\n尾部唯一词😀。'
ref = call('POST', pre + '/references', files={'file': ('unicode.txt', text.encode(), 'text/plain')}, data={'encoding': 'UTF-8'})
rid = ref['id']
query = '蓝钥匙'
hits = call('GET', pre + f'/references/{rid}/search', params={'query': query, 'size': 1})
assert hits['total'] == 1 and text[hits['items'][0]['start']:hits['items'][0]['end']] == query
assert hits['items'][0]['chapterIndex'] == 1
assert session.get(base + f'/projects/{other}/novel-workbench/references/{rid}/search', params={'query': query}).status_code == 404
assert session.get(base + pre + f'/references/{rid}/search', params={'query': ''}).status_code == 400
assert session.get(base + pre + f'/references/{rid}/search', params={'query': query, 'start': 0, 'end': 1}).json()['total'] == 0
checked('unicode source offsets, chapter mapping and project isolation')

call('POST', '/worker/register', json={'workerId': 'long-novel-acceptance', 'version': 'test-double', 'types': ['REFERENCE_SUMMARY', 'REFERENCE_REDUCE', 'REFERENCE_SETTINGS', 'REFERENCE_NOVEL_GENERATE']}, headers=worker_headers())


def claim(kind):
    return call('POST', '/worker/tasks/claim', json={'workerId': 'long-novel-acceptance', 'types': [kind]}, headers=worker_headers())


def complete(task, result, expected=200):
    response = session.post(base + '/worker/tasks/' + task['id'] + '/complete', json={
        'workerId': 'long-novel-acceptance', 'attempt': task['attempt'], 'leaseToken': task['leaseToken'], 'result': result}, headers=worker_headers(), timeout=30)
    assert response.status_code == expected, (expected, response.status_code, response.text[:1000])


call('POST', pre + f'/references/{rid}/analysis/range', json={'start': 0, 'end': len(text)})
task = claim('REFERENCE_SUMMARY')
result = result_for(task, '甲把钥匙交给乙；长眉承认骗人。')
for change in ('missing', 'alias', 'content-binding'):
    invalid = copy.deepcopy(result)
    proof = invalid['metadata']['quality']['reviewProof']
    if change == 'missing':
        invalid['metadata']['quality'].pop('reviewProof')
    elif change == 'alias':
        proof['reviewer'] = dict(proof['generator'], name='generator-alias:latest')
    else:
        proof['contentSha256'] = '0' * 64
    complete(task, invalid, 400)
complete(task, result)
facts = call('GET', pre + f'/references/{rid}/evidence')
assert facts['total'] >= 1
for item in facts['items']:
    assert text[item['start']:item['end']] == item['quote'] and item['taskId'] == task['id']
assert session.get(base + f'/projects/{other}/novel-workbench/references/{rid}/evidence').status_code == 404
checked('pinned independent review identity and content binding; persistent exact evidence')

progress = call('GET', pre + f'/references/{rid}/analysis/range', params={'start': 0, 'end': len(text)})
reduction = claim('REFERENCE_REDUCE')
complete(reduction, result_for(reduction, '范围摘要'))
call('GET', pre + f'/references/{rid}/analysis/range', params={'start': 0, 'end': len(text)})
tid = call('POST', pre + '/tasks', headers=key(), json={'type': 'REFERENCE_SETTINGS', 'referenceId': rid, 'sourceRange': {'start': 0, 'end': len(text)}, 'retrievalQuery': '尾部唯一词'})['taskId']
task = claim('REFERENCE_SETTINGS')
assert task['id'] == tid
retrieval = task['parameters']['snapshot']['retrievalContext']
assert retrieval['sources'] and all(text[s['start']:s['end']] == s['text'] for s in retrieval['sources'])
complete(task, result_for(task, {'premise': '故事', 'world': '世界', 'characters': '人物', 'conflict': '冲突'}))
checked('task snapshots carry exact immutable retrieved text')

# A script mapping can contain separated passages; every selected range must
# reach the snapshot, including a distant correction or reversal.
current = call('GET', pre)
settings = call('POST', pre + '/settings/versions', json={'expectedVersionId': current['settings']['id'] if current['settings'] else None, 'content': {'premise': '故事', 'world': '世界', 'characters': '人物', 'conflict': '冲突'}})
eid = str(uuid.uuid4())
selected_ranges = [{'referenceId': rid, 'start': 0, 'end': 10}, {'referenceId': rid, 'start': len(text)-15, 'end': len(text)}]
current = call('GET', pre)
outline = call('POST', pre + '/outlines/versions', json={'expectedVersionId': current['outline']['id'] if current['outline'] else None, 'content': {'episodes': [{'episodeId': eid, 'number': 1, 'title': '分散原文', 'summary': '包含结尾反转', 'ranges': selected_ranges}]}})
novel_id = call('GET', pre)['episodes'][0]['adoptedNovelVersionId']
call('POST', '/worker/register', json={'workerId': 'long-novel-multirange', 'version': 'test-double', 'types': ['REFERENCE_SCRIPT']}, headers=worker_headers())
tid = call('POST', pre + '/tasks', headers=key(), json={'type': 'REFERENCE_SCRIPT', 'referenceId': rid, 'settingsVersionId': settings['id'], 'outlineVersionId': outline['id'], 'episodeId': eid, 'novelVersionId': novel_id})['taskId']
multi = call('POST', '/worker/tasks/claim', json={'workerId': 'long-novel-multirange', 'types': ['REFERENCE_SCRIPT']}, headers=worker_headers())
assert multi['id'] == tid
sources = multi['parameters']['snapshot']['retrievalContext']['sources']
for selected in selected_ranges:
    assert any(s['start'] == selected['start'] and s['end'] == selected['end'] and s['text'] == text[s['start']:s['end']] for s in sources)
response = session.post(base + '/worker/tasks/' + multi['id'] + '/complete', json={
    'workerId': 'long-novel-multirange', 'attempt': multi['attempt'], 'leaseToken': multi['leaseToken'],
    'result': result_for(multi, '场景一：原文片段。')}, headers=worker_headers(), timeout=30)
response.raise_for_status()
checked('all separated adopted source ranges reach script review context')

# Exercise the actual database scheduler, worker fixture inheritance and
# completion gate with far more than 64 distinct leaf evidence records.
large = '第一章 诸城\n' + ''.join(f'人物{n:04}住在第{n:04}座城里。\n' for n in range(2000))
overview_ref = call('POST', pre + '/references', files={'file': ('many-facts.txt', large.encode(), 'text/plain')}, data={'encoding': 'UTF-8'})['id']
progress = call('POST', pre + f'/references/{overview_ref}/analysis')
leaf_count = progress['total']; leaf_evidence = 0
for _ in range(leaf_count):
    leaf = claim('REFERENCE_SUMMARY')
    assert leaf['parameters']['snapshot']['referenceId'] == overview_ref
    content = '所选分段概览。'
    result = result_for(leaf, content)
    units = g._source_units(g._sources(leaf['parameters']['snapshot']))[:5]
    evidence = g._extract_evidence({'evidence': [{'sourceUnitId': u['unitId'], 'kind': 'FACT', 'claim': '测试原文事实', 'speaker': ''} for u in units]}, units)
    result['metadata']['quality']['evidence'] = evidence
    for assertion in result['metadata']['quality']['review']['claims']:
        assertion['evidenceIds'] = [evidence[0]['id']]
    leaf_evidence += len(evidence)
    refresh_trace(leaf,result)
    complete(leaf, result)
assert leaf_evidence > 64
reduction_count = 0
for _ in range(15):
    progress = call('GET', pre + f'/references/{overview_ref}/analysis')
    if progress['rootReady']:
        break
    while True:
        response = session.post(base + '/worker/tasks/claim', json={'workerId': 'long-novel-acceptance', 'types': ['REFERENCE_REDUCE']}, headers=worker_headers(), timeout=30)
        if response.status_code == 204:
            break
        response.raise_for_status(); reduction = response.json()
        result = result_for(reduction, '这些分段涉及诸多人物和城市；这是有界概览。')
        assert len(result['metadata']['quality']['evidence']) <= 24
        complete(reduction, result)
        reduction_count += 1
else:
    raise AssertionError('Long-book overview never became ready')
assert progress['rootReady'] and reduction_count > 1
persisted = call('GET', pre + f'/references/{overview_ref}/evidence', params={'size': 100})
assert persisted['total'] == leaf_evidence
checked('over-64 leaf evidence reaches bounded root overview without losing stored facts', leaves=leaf_count, leafEvidence=leaf_evidence, reductions=reduction_count)

call('PUT', pre + '/mode', json={'mode': 'CREATION'})
legacy=session.post(base+pre+'/creative/plans',json={'referenceId':rid,'chapters':[{'title':'旧计划','brief':'局部续写','start':0,'end':10}]})
assert legacy.status_code == 400,legacy.text
legacy=session.post(base+pre+'/creative/plan-tasks',headers=key(),json={'referenceId':rid,'start':0,'end':10,'direction':'局部续写'})
assert legacy.status_code == 409,legacy.text
plan = reviewed_plan(call,session,base,pre,rid,[
    {'title':'第一章','brief':'人物000至人物099在各自城中。'},
    {'title':'第二章','brief':'人物100至人物199在各自城中。'},
    {'title':'第三章','brief':'人物200在城200。'},
    {'title':'第四章','brief':'人物150继续旅行。'},
],worker_headers)
checked('legacy excerpt entry points rejected; complete reviewed creation stages precede chapter history')



def chapter_task(index):
    chapter = plan['chapters'][index]['id']
    tid = call('POST', pre + f'/creative/plans/{plan["id"]}/chapters/{chapter}/generate', headers=key())['taskId']
    task = claim('REFERENCE_NOVEL_GENERATE')
    assert task['id'] == tid
    return chapter, task


def state_result(task, states):
    content = '\n'.join(s['quote'] for s in states)
    return result_for(task, content, states_override=states)


def adopt(chapter, task, result):
    complete(task, result)
    version = call('POST', pre + '/reviews/' + task['id'] + '/decision', json={'decision': 'APPROVE', 'note': 'protocol fixture'})['versionId']
    call('POST', pre + f'/episodes/{chapter}/novel-versions/{version}/adopt')
    return version


for index, numbers in enumerate((range(100), range(100, 200), range(200, 201))):
    chapter, task = chapter_task(index)
    states = [{'entity': f'人物{n:03}', 'attribute': 'location', 'before': 'UNKNOWN', 'after': f'城{n}', 'quote': f'人物{n:03}位于城{n}。', 'causeQuote': ''} for n in numbers]
    adopt(chapter, task, state_result(task, states))
history = call('GET', pre + f'/creative/plans/{plan["id"]}/states', params={'size': 100})
assert history['total'] == 201 and len(history['items']) == 100
chapter, task = chapter_task(3)
context = task['parameters']['snapshot']['creativeContext']
assert context['stateCoverage']['total'] == 201
assert any(s['entity'] == '人物150' and s['after'] == '城150' and s['originVersionId'] for s in context['stateMemory'])
unloaded = next(n for n in range(201) if not any(s['entity'] == f'人物{n:03}' for s in context['stateMemory']))
forged = [{'entity': f'人物{unloaded:03}', 'attribute': 'location', 'before': 'UNKNOWN', 'after': '新城', 'quote': f'人物{unloaded:03}迁往新城。', 'causeQuote': ''}]
complete(task, state_result(task, forged), 409)
states = [{'entity': '人物150', 'attribute': 'location', 'before': '城150', 'after': '新城', 'quote': '人物150离开城150，迁往新城。', 'causeQuote': '人物150离开城150，迁往新城。'}]
adopt(chapter, task, state_result(task, states))
assert session.get(base + f'/projects/{other}/novel-workbench/creative/plans/{plan["id"]}/states').status_code == 404
checked('201 states retained, old entity recalled, unloaded UNKNOWN overwrite rejected')

chapter, ordered_task = chapter_task(3)
honest_states = [
    {'entity': '人物150', 'attribute': 'location', 'before': '城150', 'after': '南城', 'quote': '人物150从城150走到南城。', 'causeQuote': '人物150从城150走到南城。'},
    {'entity': '人物150', 'attribute': 'location', 'before': '南城', 'after': '北城', 'quote': '人物150从南城走到北城。', 'causeQuote': '人物150从南城走到北城。'},
]
honest_result = state_result(ordered_task, honest_states)
out_of_order = copy.deepcopy(honest_result)
bad_states = out_of_order['metadata']['quality']['review']['states']
for index in range(2):
    bad_states[index]['quote'] = honest_states[1-index]['quote']
    bad_states[index]['causeQuote'] = honest_states[1-index]['causeQuote']
memory = out_of_order['metadata']['quality']['stateMemory']
for index, state in enumerate(memory):
    if state['entity'] == '人物150' and state['attribute'] == 'location':
        memory[index] = bad_states[-1]
complete(ordered_task, out_of_order, 400)
complete(ordered_task, honest_result)
checked('backward state citations rejected even when before/after strings form a chain')

source_path = os.environ.get('TEST_LONG_NOVEL')
if source_path:
    raw = Path(source_path).read_bytes()
    try:
        novel = raw.decode('utf-8'); encoding = 'UTF-8'
    except UnicodeDecodeError:
        novel = raw.decode('gb18030'); encoding = 'GB18030'
    call('PUT', pre + '/mode', json={'mode': 'ORIGINAL'})
    response = session.post(base + pre + '/references', files={'file': ('不让江山.txt', raw, 'text/plain')}, data={'encoding': encoding}, timeout=180)
    response.raise_for_status(); long_ref = response.json()['id']
    chapters = call('GET', pre + f'/references/{long_ref}/chapters')
    assert chapters['total'] > 100
    last_line = next(line.strip() for line in reversed(novel.splitlines()) if len(line.strip()) >= 12)
    tail_query = last_line[-12:]
    started = time.monotonic()
    tail = call('GET', pre + f'/references/{long_ref}/search', params={'query': tail_query})
    assert tail['total'] > 0 and all(novel[h['start']:h['end']] == h['quote'] for h in tail['items'])
    tail_seconds = time.monotonic() - started
    started = time.monotonic()
    first = call('GET', pre + f'/references/{long_ref}/search', params={'query': '的', 'size': 20})
    second = call('GET', pre + f'/references/{long_ref}/search', params={'query': '的', 'page': 1, 'size': 20})
    elapsed = time.monotonic() - started
    assert first['total'] == second['total'] > 40 and first['items'][-1]['start'] < second['items'][0]['start']
    assert elapsed < 15, f'High-frequency search took {elapsed:.2f}s'
    checked('full user novel tail search, chapter mapping and frequent-character pagination', bytes=len(raw), codePoints=len(novel), chapters=chapters['total'], frequentMatches=first['total'], twoSearchSeconds=round(elapsed, 3), tailSearchSeconds=round(tail_seconds, 3), referenceId=long_ref)

out = os.environ.get('TEST_LONG_NOVEL_REPORT')
if out:
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('LONG_NOVEL_ISOLATED_ACCEPTANCE_PASSED', flush=True)
