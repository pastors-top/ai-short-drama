"""Creation protocol tests use simulated verdicts, not content-quality acceptance."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch
from test_generator import g, CFG, POLICY, SEG, Opener, Response, fixture_evidence, params


CORE = dict(summary='参考全书总结。', themes='可能是责任主题。', characters='参考人物关系。',
            world='参考世界规则。', conflicts='参考冲突。', structure='可能采用成长结构。')
BLUEPRINT = dict(title='潮汐信使', premise='新人守住港口。', world='传递消息需要一夜。',
                 characters='沈青想保护弟弟，陆宁是她的同伴。', conflict='封港危机。',
                 masterOutline='发现证据后共同公开真相。', ending='港口恢复通航。', immutableRules='人物不能瞬间移动。')
PLAN = {'chapters': [{'title':'交接', 'brief':'沈青把铜钥匙交给陆宁，陆宁保管钥匙。'},
                     {'title':'开门', 'brief':'陆宁用铜钥匙打开仓门。'}]}


def stage_params(stage):
    task_type = {'CORE_ELEMENTS':'REFERENCE_CORE_ELEMENTS', 'STORY_BLUEPRINT':'REFERENCE_STORY_BLUEPRINT',
                 'CHAPTER_PLAN':'REFERENCE_CHAPTER_PLAN', 'CHAPTER_DRAFT':'REFERENCE_NOVEL_GENERATE'}[stage]
    coverage_hash = hashlib.sha256(SEG.encode()).hexdigest()
    snap = {'type':task_type, 'mode':'CREATION', 'projectId':'p', 'referenceId':'r', 'reviewPolicy':POLICY,
            'qualityProtocol':2, 'creationPipelineVersion':1, 'creationStage':stage,
            'analysisVersion':{'id':'analysis-v1', 'referenceId':'r', 'textSha256':'1'*64,
                'manifestSha256':'2'*64, 'rootTaskId':'root-task', 'coverageHash':coverage_hash, 'totalSegments':1},
            'rootSummary':{'id':'root-task', 'content':'原著局部不应成为新章正文的任务。', 'coverage':[SEG],
                'coverageHash':coverage_hash, 'evidence':fixture_evidence()}}
    if stage != 'CORE_ELEMENTS':
        snap['coreElements'] = {'id':'core-v1', 'content':copy.deepcopy(CORE), 'analysisVersionId':'analysis-v1'}
        snap['direction'] = '新港口故事。'
        snap['creativeStageDraft'] = True
    else:
        snap.update(analysisPurpose='CREATION_CORE', analysisGeneration='creation-core-v1')
    if stage in ('CHAPTER_PLAN', 'CHAPTER_DRAFT'):
        snap['storyBlueprint'] = {'id':'blueprint-v1', 'content':copy.deepcopy(BLUEPRINT),
            'analysisVersionId':'analysis-v1', 'coreElementsVersionId':'core-v1'}
    if stage == 'CHAPTER_DRAFT':
        snap.pop('creativeStageDraft')
        snap['creativeDraft'] = True
        snap['chapterPlan'] = {'id':'plan-v1', 'content':copy.deepcopy(PLAN), 'analysisVersionId':'analysis-v1',
            'coreElementsVersionId':'core-v1', 'storyBlueprintVersionId':'blueprint-v1'}
        snap['episode'] = {'episodeId':SEG, 'number':1, 'title':PLAN['chapters'][0]['title'], 'summary':PLAN['chapters'][0]['brief']}
        snap['creativeContext'] = {'stateMemory':[], 'adoptedHistory':[]}
    return {'model':CFG['allowed_models'][0], 'snapshot':snap}


class CreationOpener(Opener):
    def __init__(self, values, whole_pass=True):
        super().__init__(values)
        self.whole_pass = whole_pass

    def open(self, request, **kwargs):
        if request.data:
            prompt = json.loads(request.data)['prompt']
            if prompt.startswith('你是独立全章计划与状态复核员'):
                self.calls += 1; self.prompts.append(prompt)
                return Response(json.dumps({'checks':{'canon':'PASS','plan':'PASS' if self.whole_pass else 'FAIL','continuity':'PASS'},
                    'findings':[] if self.whole_pass else ['计划要求交接，但正文未发生。']}, ensure_ascii=False))
        return super().open(request, **kwargs)


class CreationPipelineTests(unittest.TestCase):
    def test_manual_chapter_is_reviewed_without_writer_or_rewrite(self):
        p = stage_params('CHAPTER_DRAFT')
        content = '沈青把铜钥匙交给陆宁。陆宁收好铜钥匙。'
        p['snapshot'].update(manualCandidateVersionId='manual-v1', manualCandidateContent=content)
        opener = CreationOpener([])
        with patch.object(g.urllib.request, 'build_opener', return_value=opener):
            result = g.generate(p['snapshot']['type'], p, dict(CFG, num_ctx=65536, max_input_chars=24000))
        self.assertEqual(result['content'], content)
        self.assertTrue(all(c['stage'] not in ('generate', 'repair') for c in result['metadata']['calls']))
        self.assertTrue(any('时态分层' in prompt for prompt in opener.prompts))
        opener = CreationOpener([], whole_pass=False)
        with patch.object(g.urllib.request, 'build_opener', return_value=opener):
            with self.assertRaises(g.GenerationError) as caught:
                g.generate(p['snapshot']['type'], p, dict(CFG, num_ctx=65536, max_input_chars=24000))
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'], content)
        self.assertFalse(any(x.startswith('你是中文小说及短剧助手') for x in opener.prompts))

    def test_manual_candidate_requires_both_fields(self):
        p = stage_params('CHAPTER_DRAFT')
        p['snapshot']['manualCandidateVersionId'] = 'v1'
        with self.assertRaises(g.GenerationError):
            g._validate_input(p['snapshot']['type'], p, CFG)

    def test_every_stage_binds_complete_analysis_and_dependencies(self):
        for stage in ('CORE_ELEMENTS','STORY_BLUEPRINT','CHAPTER_PLAN','CHAPTER_DRAFT'):
            p = stage_params(stage)
            g._validate_input(p['snapshot']['type'], p, CFG)
            for mutate in (lambda s:s.pop('analysisVersion'), lambda s:s['analysisVersion'].update(totalSegments=2),
                           lambda s:s['analysisVersion'].update(manifestSha256='invalid'),
                           lambda s:s['rootSummary'].update(id='stale-root')):
                bad = copy.deepcopy(p); mutate(bad['snapshot'])
                with self.subTest(stage=stage), self.assertRaises(g.GenerationError):
                    g._validate_input(bad['snapshot']['type'], bad, CFG)
        for field, key in (('coreElements','analysisVersionId'), ('storyBlueprint','coreElementsVersionId'),
                           ('chapterPlan','storyBlueprintVersionId')):
            p = stage_params('CHAPTER_DRAFT'); p['snapshot'][field][key] = 'old-version'
            with self.assertRaisesRegex(g.GenerationError, 'different'):
                g._validate_input(p['snapshot']['type'], p, CFG)

    def test_new_chapter_cannot_use_excerpt_or_different_plan(self):
        for change in ('source', 'chapter'):
            p = stage_params('CHAPTER_DRAFT')
            if change == 'source': p['snapshot']['sourceText'] = '原著片段'
            else: p['snapshot']['episode']['summary'] = '不一致的章计划'
            with self.assertRaises(g.GenerationError): g._validate_input(p['snapshot']['type'], p, CFG)

    def test_blueprint_and_plan_output_contracts_are_concrete(self):
        for task_type, content in (('REFERENCE_CORE_ELEMENTS',CORE),('REFERENCE_STORY_BLUEPRINT',BLUEPRINT),('REFERENCE_CHAPTER_PLAN',PLAN)):
            g._validate_output(task_type, {'content':content}, {})
        for missing in ('ending','immutableRules','masterOutline'):
            value = dict(BLUEPRINT); value.pop(missing)
            with self.assertRaises(g.GenerationError): g._validate_output('REFERENCE_STORY_BLUEPRINT', {'content':value}, {})
        self.assertEqual(list(g._fields(PLAN)), ['chapters/0/title','chapters/0/brief','chapters/1/title','chapters/1/brief'])
        changed = g._apply_edits(PLAN, {'edits':[{'path':'chapters/1/brief/0','replacement':'陆宁稳步走向仓门。'}]})
        self.assertEqual(changed['content']['chapters'][1]['brief'], '陆宁稳步走向仓门。')

    def test_blueprint_and_plan_are_fiction_but_core_is_reference_analysis(self):
        for stage, content in (('CORE_ELEMENTS',CORE),('STORY_BLUEPRINT',BLUEPRINT),('CHAPTER_PLAN',PLAN)):
            p = stage_params(stage); opener = CreationOpener([json.dumps({'content':content}, ensure_ascii=False)])
            with patch.object(g.urllib.request,'build_opener',return_value=opener):
                result = g.generate(p['snapshot']['type'], p, dict(CFG, num_ctx=65536, max_input_chars=24000))
            q = result['metadata']['quality']
            self.assertEqual(q['policy'], 'DERIVED_ANALYSIS' if stage == 'CORE_ELEMENTS' else 'CREATIVE')
            if stage != 'CORE_ELEMENTS':
                self.assertEqual(q['evidence'], [])
                self.assertTrue(all(c['kind'] == 'FICTION' and not c['evidenceIds'] for c in q['review']['claims']))

    def test_chapter_prompt_uses_new_canon_and_complete_independent_review(self):
        p = stage_params('CHAPTER_DRAFT')
        opener = CreationOpener(['{"content":"沈青把铜钥匙交给陆宁。陆宁收好铜钥匙。"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result = g.generate(p['snapshot']['type'], p, dict(CFG, num_ctx=65536, max_input_chars=24000))
        writer = next(x for x in opener.prompts if x.startswith('你是中文小说及短剧助手'))
        self.assertNotIn('原著局部不应', writer)
        self.assertNotIn('参考全书总结', writer)
        self.assertIn('immutableRules', writer)
        self.assertIn('chapterPlan', writer)
        self.assertEqual(result['metadata']['quality']['creationReview']['checks'], {'canon':'PASS','plan':'PASS','continuity':'PASS'})

    def test_per_sentence_pass_does_not_override_failed_whole_chapter_plan(self):
        p=stage_params('CHAPTER_DRAFT')
        opener=CreationOpener(['{"content":"沈青看见陆宁。陆宁收好铜钥匙。"}',
            '{"edits":[{"path":"content/1","replacement":"陆宁又把铜钥匙收好。"}]}'], whole_pass=False)
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'whole-chapter creation review rejected') as caught:
                g.generate(p['snapshot']['type'],p,dict(CFG,num_ctx=65536,max_input_chars=24000))
        evidence=caught.exception.evidence
        self.assertEqual(evidence['reviewProof']['status'],'REJECTED')
        self.assertEqual(len(evidence['creationReviews']),1)
        self.assertFalse(any(c['stage'] == 'repair' for c in evidence['calls']))
        self.assertTrue(all(r['review']['checks']['plan']=='FAIL' for r in evidence['creationReviews']))

    def test_creation_reading_checks_claims_without_exhaustive_event_checklist(self):
        p = params(); p['snapshot'].update(mode='CREATION', analysisPurpose='CREATION_CORE', analysisGeneration='creation-core-v1', eventCoverageVersion=1)
        opener = Opener(['{"content":"FACT：原文记载。"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result = g.generate('REFERENCE_SUMMARY', p, CFG)
        q = result['metadata']['quality']
        self.assertEqual(q['readingCoverage'], {'version':1,'scope':'read-all-input-not-exhaustive-facts',
            'sourceSha256':p['snapshot']['segment']['sha256'],'start':4,'end':7})
        self.assertNotIn('eventCoverage', q)
        self.assertEqual(q['reviewProof']['status'], 'PASSED')
        self.assertTrue(any(c['stage'] == 'review' for c in result['metadata']['calls']))

    def test_creation_reduce_preserves_every_reviewed_child_analysis(self):
        p = stage_params('CORE_ELEMENTS'); s=p['snapshot']
        for key in ('creationPipelineVersion','creationStage','analysisVersion','rootSummary'): s.pop(key)
        s.update(type='REFERENCE_REDUCE', analysisPurpose='CREATION_CORE', analysisGeneration='creation-core-v1',
                 children=[{'id':'child','content':'已审的独特末章结局必须进入归并。','coverage':[SEG],'evidence':fixture_evidence()}],
                 coverageHash=hashlib.sha256(SEG.encode()).hexdigest())
        opener=Opener(['{"content":"归并分析。"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener): g.generate('REFERENCE_REDUCE',p,CFG)
        writer=next(x for x in opener.prompts if x.startswith('你是中文小说及短剧助手'))
        self.assertIn('已审的独特末章结局必须进入归并',writer)

    def test_derived_analysis_retains_secondary_provenance_without_claiming_raw_facts(self):
        p=stage_params('CORE_ELEMENTS'); p['snapshot']['adaptationTraceVersion']=1
        opener=Opener([json.dumps({'content':CORE},ensure_ascii=False)])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_CORE_ELEMENTS',p,dict(CFG,num_ctx=65536,max_input_chars=24000))
        q=result['metadata']['quality']
        self.assertEqual(q['evidence'],[])
        self.assertEqual(q['stateMemory'],[])
        self.assertEqual(q['derivedSources'][0]['id'],'derived:root-task')
        self.assertEqual(q['derivedSources'][0]['content'],p['snapshot']['rootSummary']['content'])
        self.assertEqual(q['adaptationTrace']['basis'],'derived-analysis')
        self.assertEqual(q['adaptationTrace']['sources'],[])
        self.assertTrue(all(c['kind']=='INFERENCE' and c['evidenceIds']==['derived:root-task'] for c in q['review']['claims']))
        g._adaptation_trace.validate(p['snapshot'],result['content'],q,g._units(result['content']))
        q['derivedSources'][0]['content']='伪造的上游摘要'
        with self.assertRaises(ValueError):g._adaptation_trace.validate(p['snapshot'],result['content'],q,g._units(result['content']))


if __name__ == '__main__': unittest.main()
