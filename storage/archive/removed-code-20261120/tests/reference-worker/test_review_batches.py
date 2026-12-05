"""Long candidate coverage and text-integrity regressions from real failures."""
import json
import unittest
from unittest.mock import patch
from test_generator import g, CFG, POLICY, Opener, Response


class ReviewBatchTests(unittest.TestCase):
    def test_script_history_reaches_writer_and_review_without_promoting_dialogue(self):
        snapshot = {'type':'REFERENCE_SCRIPT','projectId':'p','referenceId':'r','reviewPolicy':POLICY,
            'episode':{'title':'本集'}, 'novel':{'content':'人物依次记录动作。'}, 'sourceText':'人物依次记录动作。',
            'scriptContinuity':{'previousScripts':[{'episodeId':'e1','number':1,'versionId':'v1','content':'甲说钥匙丢了。'}],
                                'earlierVersions':[{'episodeId':'e0','number':0,'versionId':'v0'}]}}
        opener = Opener(['{"content":"人物依次记录动作。"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            g.generate('REFERENCE_SCRIPT', {'model':CFG['allowed_models'][0],'snapshot':snapshot}, dict(CFG,num_ctx=65536,max_input_chars=24000))
        writer = next(p for p in opener.prompts if p.startswith('你是中文小说及短剧助手'))
        reviewer = next(p for p in opener.prompts if '候选字段：' in p)
        for prompt in (writer, reviewer):
            self.assertIn('甲说钥匙丢了', prompt)
            self.assertIn('不是已阅读正文', prompt)
            self.assertIn('不得升级为客观物理事实', prompt)

    def test_unchanged_creative_state_is_inherited(self):
        content = '甲静静等待。'
        state = {'entity':'钥匙','attribute':'possession','after':'乙'}
        review = {'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
                  'claims':[{'path':'content/0','kind':'FICTION','speaker':'','evidenceIds':[],'support':'SUPPORTED'}],'states':[]}
        self.assertEqual(g._validate_review(review, content, [], True, [state]), [state])

    def test_254_unit_script_is_reviewed_completely_without_raising_output_limit(self):
        content = ''.join('人物逐一记录第%d个动作。' % i for i in range(254))
        s = {'type':'REFERENCE_SCRIPT', 'projectId':'p', 'referenceId':'r', 'reviewPolicy':POLICY,
             'episode':{'title':'长剧本'}, 'novel':{'content':'人物依次记录动作。'}, 'sourceText':'人物依次记录动作。'}
        opener = Opener([json.dumps({'content':content}, ensure_ascii=False)])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result = g.generate('REFERENCE_SCRIPT',{'model':CFG['allowed_models'][0],'snapshot':s},dict(CFG,num_ctx=65536,max_input_chars=24000))
        q = result['metadata']['quality']; units = g._units(content)
        self.assertEqual(len(units),254)
        self.assertEqual([c['path'] for c in q['review']['claims']], list(units))
        self.assertGreater(len(q['reviewBatches']['batches']),1)
        self.assertEqual([p for b in q['reviewBatches']['batches'] for p in b['paths']],list(units))
        self.assertTrue(all(b['estimatedOutputTokens'] <= 2048 for b in q['reviewBatches']['batches']))
        self.assertTrue(all(c['reservedOutputTokens'] == 2048 for c in result['metadata']['calls']))

    def test_missing_late_batch_unit_never_passes(self):
        units = {'content/'+str(i):'第%d项。'%i for i in range(254)}
        batches = g._review_batches.partition(units,False,2048,lambda b:True)
        self.assertEqual([p for b in batches for p in b],list(units))
        bad = {'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'), 'findings':[],
               'claims':[], 'states':[]}
        with self.assertRaisesRegex(g.GenerationError,'account'):
            g._validate_review(bad,'末句。',[],True,[],False,{'content/253':'末句。'})

    def test_units_are_not_silently_truncated_when_one_context_cannot_fit(self):
        with self.assertRaisesRegex(ValueError,'budget'):
            g._review_batches.partition({'content/0':'文'},False,2048,lambda b:False)
        with self.assertRaisesRegex(ValueError,'output budget'):
            g._review_batches.partition({'content/0':'文'},False,128,lambda b:True)

    def test_repair_preserves_dialogue_boundaries_and_rejects_json_debris(self):
        content='甲说：“钥匙在乙手里。”乙摇头。'
        first=next(iter(g._units(content)))
        with self.assertRaisesRegex(g.GenerationError,'quotation boundaries'):
            g._apply_edits(content,{'edits':[{'path':first,'replacement':'钥匙在乙手里。'}]})
        for broken in ('甲说：“钥匙在乙手里。', '甲说：钥匙在乙手里。”', '甲开门。"replacement":"乙走进来"'):
            self.assertTrue(g._review_batches.surface_problems({'content':broken}))
        self.assertFalse(g._review_batches.surface_problems({'content':content}))

    def test_rejected_creative_unit_keeps_precise_repair_scope(self):
        content='甲把钥匙交给乙。乙无缘无故把钥匙握在手中。'
        value={'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':['物品交接不符计划'],
               'claims':[{'path':'content/0','status':'PASS'},{'path':'content/1','status':'FAIL'}],'states':[]}
        with self.assertRaises(g.SemanticError) as caught:g._resolve_review(value,content,True)
        self.assertEqual(g._repair_scope(caught.exception,content),(['content/1'],'review-targeted'))

    def test_state_memory_chains_across_batches_in_body_order(self):
        content=''.join('沈青走到第%d间房。'%i for i in range(30))
        class StateOpener(Opener):
            def open(self,request,**kwargs):
                response=super().open(request,**kwargs)
                if request.data and '\n候选字段：' in json.loads(request.data)['prompt']:
                    prompt=json.loads(request.data)['prompt']
                    fields=json.loads(prompt.split('\n候选字段：',1)[1].split('\n证据：',1)[0])
                    context=json.loads(prompt.split('\n章节约束与前文：',1)[1])
                    prior=context.get('creativeContext',{}).get('stateMemory',[])
                    value=json.loads(response.raw); last=next(reversed(fields))
                    value['states']=[{'entity':'沈青','attribute':'location','before':prior[0]['after'] if prior else 'UNKNOWN',
                        'after':'房间'+last.rsplit('/',1)[1], 'unitId':last, 'causeUnitId':last if prior else ''}]
                    return Response(json.dumps(value,ensure_ascii=False))
                return response
        snapshot={'type':'REFERENCE_NOVEL_GENERATE','projectId':'p','referenceId':'r','reviewPolicy':POLICY,
                  'creativeDraft':True,'episode':{'number':1,'title':'行走','summary':'一路向前'},'creativeContext':{'stateMemory':[]}}
        opener=StateOpener([json.dumps({'content':content},ensure_ascii=False)])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_NOVEL_GENERATE',{'model':CFG['allowed_models'][0],'snapshot':snapshot},dict(CFG,num_ctx=65536,max_input_chars=24000))
        q=result['metadata']['quality']
        self.assertEqual(q['stateMemory'][0]['after'],'房间29')
        self.assertEqual(len(q['review']['states']),2)
        self.assertEqual(q['review']['states'][1]['before'],q['review']['states'][0]['after'])


if __name__ == '__main__': unittest.main()
