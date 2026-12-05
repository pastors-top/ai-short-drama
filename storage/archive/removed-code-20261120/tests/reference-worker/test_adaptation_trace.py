"""Provenance parity tests use simulated models; they do not measure fidelity."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch
from test_generator import g, CFG, POLICY, SEG, Opener, Response, fixture_evidence
from test_event_coverage import event_params, run_fixture


trace = g._adaptation_trace


def signed(p):
    p['snapshot'].update(qualityProtocol=2, adaptationTraceVersion=1)
    p['snapshotCanonical'] = g._json(p['snapshot'])
    p['snapshotSha256'] = hashlib.sha256(p['snapshotCanonical'].encode('utf-8')).hexdigest()
    return p


def summary_fixture(content='李丢丢在桌边坐下，表示要点菜。'):
    p = signed(event_params())
    result, opener = run_fixture([json.dumps({'content': content}, ensure_ascii=False)], p=p)
    return {'params': p, 'result': result}, opener


def object_fixture():
    snapshot = {'reviewPolicy': POLICY, 'type': 'REFERENCE_SETTINGS', 'projectId': 'p', 'referenceId': 'r',
                'mode': 'ORIGINAL', 'rootSummary': {'content': '故事', 'coverage': [SEG],
                'coverageHash': hashlib.sha256(SEG.encode()).hexdigest(), 'evidence': fixture_evidence()}}
    # Deliberately non-canonical input order and non-BMP extra field names.
    content = {'world': '世界。', 'premise': '前提。', 'characters': '人物。', 'conflict': '冲突。',
               '\U00010000': '另一段。', '\ue000': '还有一段。'}
    p = signed({'model': 'qwen3-4b:latest', 'snapshot': snapshot})
    with patch.object(g.urllib.request, 'build_opener', return_value=Opener([json.dumps({'content': content}, ensure_ascii=False)])):
        result = g.generate('REFERENCE_SETTINGS', p, CFG)
    return {'params': p, 'result': result}


def creative_fixture():
    content = '沈青点灯。\n沈青走入庭院。'
    snapshot = {'reviewPolicy': POLICY, 'type': 'REFERENCE_NOVEL_GENERATE', 'projectId': 'p', 'referenceId': 'r',
                'mode': 'CREATION', 'creativeDraft': True, 'sourceText': '来源仅为创作参考。',
                'episode': {'number': 1, 'episodeId': SEG, 'title': '夜行', 'summary': '离开屋内'},
                'creativeContext': {'stateMemory': [], 'adoptedHistory': []}}

    class CreativeOpener(Opener):
        def open(self, request, **kwargs):
            response = super().open(request, **kwargs)
            if not request.full_url.endswith('/api/tags') and '\n候选字段：' in json.loads(request.data)['prompt']:
                value = json.loads(response.raw)
                value['states'] = [
                    {'entity': '沈青', 'attribute': 'location', 'before': 'UNKNOWN', 'after': '屋内', 'unitId': 'content/0', 'causeUnitId': ''},
                    {'entity': '沈青', 'attribute': 'location', 'before': '屋内', 'after': '庭院', 'unitId': 'content/1', 'causeUnitId': 'content/1'}]
                return Response(json.dumps(value, ensure_ascii=False))
            return response

    p = signed({'model': 'qwen3-4b:latest', 'snapshot': snapshot})
    with patch.object(g.urllib.request, 'build_opener', return_value=CreativeOpener([json.dumps({'content': content}, ensure_ascii=False)])):
        result = g.generate('REFERENCE_NOVEL_GENERATE', p, CFG)
    return {'params': p, 'result': result}


def validate(fixture):
    result = fixture['result']
    trace.validate(fixture['params']['snapshot'], result['content'], result['metadata']['quality'], g._units(result['content']))


class AdaptationTraceTests(unittest.TestCase):
    def test_pinned_signed_result_has_compact_trace_without_model_calls(self):
        fixture, opener = summary_fixture(); validate(fixture)
        p = event_params()
        _, legacy_opener = run_fixture(['{"content":"李丢丢在桌边坐下，表示要点菜。"}'], p=p)
        self.assertEqual(opener.calls, legacy_opener.calls)
        q = fixture['result']['metadata']['quality']; t = q['adaptationTrace']
        self.assertEqual(t['scope'], 'reviewed-candidate-only')
        self.assertEqual(t['snapshotSha256'], fixture['params']['snapshotSha256'])
        self.assertEqual(t['sources'][0]['quoteSha256'], trace.text_digest(q['evidence'][0]['quote']))
        self.assertNotIn(q['evidence'][0]['quote'], json.dumps(t, ensure_ascii=False))
        self.assertNotIn(fixture['result']['content'], json.dumps(t, ensure_ascii=False))

    def test_missing_tampered_stale_and_extra_fields_are_rejected(self):
        good, _ = summary_fixture()
        mutations = [lambda f: f['result']['metadata']['quality'].pop('adaptationTrace'),
                     lambda f: f['result']['metadata']['quality']['adaptationTrace'].update(scope='full-book-facts'),
                     lambda f: f['result']['metadata']['quality']['adaptationTrace']['units'].pop(),
                     lambda f: f['result']['metadata']['quality']['adaptationTrace']['sources'][0].update(start=9),
                     lambda f: f['result']['metadata']['quality']['adaptationTrace'].update(extra=True),
                     lambda f: f['result'].update(content='过期候选。'),
                     lambda f: f['params']['snapshot']['segment'].update(text='被替换的原文。'),
                     lambda f: f['result']['metadata']['quality']['review']['claims'][0].update(speaker='伪造审核'),
                     lambda f: f['result']['metadata']['quality']['evidence'][0].update(claim='被替换的抽取提示'),
                     lambda f: f['result']['metadata']['quality'].update(repairContracts=[{'changed': True}])]
        for mutate in mutations:
            f = copy.deepcopy(good); mutate(f)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError): validate(f)

    def test_all_actual_dependencies_are_bound_not_only_selected_ids(self):
        good, _ = summary_fixture(); snapshot = good['params']['snapshot']
        for field in ('settings', 'outline', 'episode', 'novel', 'rootSummary', 'children', 'sourceGroups', 'creativeContext', 'futureDependency'):
            f = copy.deepcopy(good); f['params']['snapshot'][field] = {'id': 'unchanged', 'content': 'changed'}
            with self.subTest(field=field), self.assertRaises(ValueError): validate(f)
        self.assertEqual({v['path'] for v in good['result']['metadata']['quality']['adaptationTrace']['dependencies']}, set(snapshot))

    def test_object_units_are_stable_after_json_key_reordering(self):
        f = object_fixture(); validate(f)
        reordered = json.loads(g._json(f)); validate(reordered)
        self.assertEqual(list(g._units(f['result']['content'])), list(g._units(reordered['result']['content'])))

    def test_crlf_unicode_units_and_repair_preserve_unedited_text(self):
        content = '场景一：\r\n李丢丢😀坐下，表示要点菜。\r\n\r\n尾声。'
        f, _ = summary_fixture(content); validate(f)
        self.assertEqual(g._units(content)['content/0'], '场景一：')
        self.assertEqual(g._units(content)['content/1'], '李丢丢😀坐下，表示要点菜。')
        replacement = '李丢丢😀在桌边坐下，表示要点菜。'
        contract = g._algorithms.freeze_repair_contract(content, g._units(content), ['content/1'])
        edited = g._apply_edits(content, {'edits': [{'path': 'content/1', 'replacement': replacement}]}, contract)
        self.assertEqual(edited['content'], '场景一：\r\n'+replacement+'\r\n\r\n尾声。')

    def test_multiple_assertions_for_same_unit_keep_distinct_review_indexes(self):
        f, _ = summary_fixture(); q = f['result']['metadata']['quality']
        q['review']['claims'].append(copy.deepcopy(q['review']['claims'][0]))
        q['adaptationTrace'] = trace.build(f['params']['snapshot'], f['result']['content'], q, g._units(f['result']['content']))
        validate(f)
        self.assertEqual([a['reviewIndex'] for a in q['adaptationTrace']['assertions']], [0, 1])
        self.assertEqual(len({a['unitPath'] for a in q['adaptationTrace']['assertions']}), 1)

    def test_creative_candidate_is_not_original_fact_evidence_and_edges_are_reviewed(self):
        f = creative_fixture(); validate(f)
        t = f['result']['metadata']['quality']['adaptationTrace']
        self.assertEqual(t['basis'], 'creative-context'); self.assertEqual(t['sources'], [])
        self.assertTrue(all(not a['evidenceIds'] for a in t['assertions']))
        self.assertEqual(t['stateTransitions'], [{'reviewIndex': 0, 'unitPath': 'content/0', 'causalPath': ''},
                                                {'reviewIndex': 1, 'unitPath': 'content/1', 'causalPath': 'content/1'}])
        for key, value in (('causalPath', 'content/0'), ('unitPath', 'content/0'), ('reviewIndex', 0)):
            bad = copy.deepcopy(f); bad['result']['metadata']['quality']['adaptationTrace']['stateTransitions'][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): validate(bad)
        q = copy.deepcopy(f['result']['metadata']['quality'])
        q['review']['states'][0]['causeQuote'] = '沈青走入庭院。'
        with self.assertRaisesRegex(ValueError, 'after its state'):
            trace.build(f['params']['snapshot'], f['result']['content'], q, g._units(f['result']['content']))

    def test_failed_review_and_reused_proof_cannot_build_trace(self):
        good, _ = summary_fixture()
        for mutate in (lambda q: q['review']['checks'].update(facts='FAIL'),
                       lambda q: q['reviewProof'].update(contentSha256='a'*64),
                       lambda q: q['reviewProof']['reviewer'].update(digest='c'*64),
                       lambda q: q['review']['claims'][0].update(support='UNKNOWN')):
            f = copy.deepcopy(good); q = f['result']['metadata']['quality']; mutate(q)
            with self.assertRaises(ValueError): trace.build(f['params']['snapshot'], f['result']['content'], q, g._units(f['result']['content']))

    def test_legacy_and_whitespace_are_explicitly_outside_reviewed_trace(self):
        p = event_params(); result, _ = run_fixture(['{"content":"李丢丢在桌边坐下，表示要点菜。"}'], p=p)
        trace.validate(p['snapshot'], result['content'], result['metadata']['quality'], g._units(result['content']))
        result['metadata']['quality']['adaptationTrace'] = {}
        with self.assertRaises(ValueError): trace.validate(p['snapshot'], result['content'], result['metadata']['quality'], g._units(result['content']))
        p = signed(event_params(' \n\t'))
        result = g.generate('REFERENCE_SUMMARY', p, CFG)
        self.assertNotIn('adaptationTrace', result['metadata']['quality'])
        trace.validate(p['snapshot'], result['content'], result['metadata']['quality'], g._units(result['content']))
        for value in (None, True, 2, 1.0):
            p['snapshot']['adaptationTraceVersion'] = value
            with self.subTest(value=value), self.assertRaises(g.GenerationError): g.generate('REFERENCE_SUMMARY', p, CFG)

    def test_canonical_hash_has_explicit_number_and_unicode_contract(self):
        self.assertEqual(trace.digest({'x': 1}), trace.digest({'x': 1.0}))
        self.assertEqual(trace.digest({'x': 0}), trace.digest({'x': -0.0}))
        self.assertEqual(trace.canonical(1e23), '99999999999999991611392')
        self.assertEqual(trace.canonical({'\U00010000': 1, '\ue000': 2}), '{"\ue000":2,"\U00010000":1}')
        for value in (float('nan'), float('inf'), '\ud800'):
            with self.assertRaises((ValueError, UnicodeError)): trace.digest(value)

    def test_max_record_cardinalities_keep_representative_report_under_limit(self):
        f, _ = summary_fixture(); q = f['result']['metadata']['quality']
        content = ''.join('候选'+str(i)+'：'+'叙述动作'*12+'。' for i in range(150))
        units = g._units(content); evidence = []
        for i in range(64):
            quote = '来源'+str(i)+'：'+'原文'*55
            item = {'sourceId': 'reference', 'start': 0, 'end': len(quote), 'quote': quote,
                    'claim': '抽取提示'+str(i), 'kind': 'FACT', 'speaker': ''}
            item['id'] = hashlib.sha256(g._json(item).encode()).hexdigest()[:16]; evidence.append(item)
        claims = [{'path': path, 'kind': 'FACT', 'speaker': '', 'support': 'SUPPORTED',
                   'evidenceIds': [evidence[i % 64]['id']]} for i, path in enumerate(units)]
        states = [{'entity': '人物'+str(i), 'attribute': 'condition', 'before': 'UNKNOWN', 'after': '状态'+str(i),
                   'quote': unit, 'causeQuote': ''} for i, unit in enumerate(list(units.values())[:100])]
        q.update(evidence=evidence, review={'checks': dict.fromkeys(('facts', 'attribution', 'continuity', 'plan'), 'PASS'),
                 'findings': [], 'claims': claims, 'states': states}, stateMemory=copy.deepcopy(states),
                 contentSha256=hashlib.sha256(g._json(content).encode()).hexdigest())
        q['reviewHistory'] = [{'review': copy.deepcopy(q['review']), 'contentSha256': q['contentSha256']}]
        q['candidateHistory'] = [{'candidate': {'content': content}, 'contentSha256': q['contentSha256']}]
        q['reviewProof']['contentSha256'] = q['contentSha256']
        f['result']['content'] = content
        q['adaptationTrace'] = trace.build(f['params']['snapshot'], content, q, units)
        validate(f)
        size = lambda value: len(g._json(value).encode('utf-16-le')) // 2
        self.assertLess(size(q['adaptationTrace']), 55000)
        self.assertLess(size(f['result']), 195000)


if __name__ == '__main__': unittest.main()
