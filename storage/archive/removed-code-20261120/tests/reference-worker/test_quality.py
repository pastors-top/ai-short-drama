"""Protocol/provenance tests. Mock verdicts do not prove model semantic accuracy."""
import copy
import hashlib
import json
import unittest
import uuid
from unittest.mock import patch
from test_generator import g, CFG, SEG, Opener, Response, TagsResponse, POLICY, params, fixture_evidence

def review(content='摘要', ledger=None, creative=False):
    ledger=ledger or fixture_evidence()
    return {'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
            'claims':[{'path':p,'kind':'FICTION' if creative else 'FACT','speaker':'','support':'SUPPORTED','evidenceIds':[] if creative else [ledger[0]['id']]} for p in g._units(content)],'states':[]}

class QualityTests(unittest.TestCase):
    def test_forged_quote_cannot_be_fuzzily_repaired(self):
        item={'kind':'FACT','claim':'给了饼','speaker':'','sourceId':'r','quote':'师父说“给你”'}
        with self.assertRaisesRegex(g.GenerationError,'exact'):
            g._evidence([item],[{'sourceId':'r','start':0,'text':'师父说：“给你。”'}])

    def test_unit_evidence_restores_exact_unicode_and_newlines(self):
        text='😀师父说：“给你。”\r\n徒弟接了饼。'
        units=g._source_units([{'sourceId':'r','start':5,'text':text}])
        ledger=g._extract_evidence({'evidence':[{'sourceUnitId':'s0','kind':'STATEMENT','speaker':'师父','claim':'让徒弟拿饼'}]},units)
        self.assertEqual(ledger[0]['quote'],text[:text.index('徒')]);self.assertEqual(ledger[0]['start'],5)
        self.assertEqual(ledger[0]['end']-ledger[0]['start'],len(ledger[0]['quote']))
        self.assertEqual(g._evidence(ledger),ledger)

    def test_unknown_source_unit_is_rejected(self):
        with self.assertRaisesRegex(g.GenerationError,'unknown'):
            g._extract_evidence({'evidence':[{'sourceUnitId':'s99','kind':'FACT','speaker':'','claim':'虚构'}]},[])

    def test_statement_is_not_fact(self):
        ledger=g._evidence([{'kind':'STATEMENT','claim':'同籍只能录取一人','speaker':'长眉','sourceId':'r','quote':'长眉骗他们说只能录一人。'}],[{'sourceId':'r','start':0,'text':'长眉骗他们说只能录一人。'}])
        with self.assertRaisesRegex(g.GenerationError,'promoted'):
            g._validate_review(review(ledger=ledger),'摘要',ledger,False,[])
        allowed=review('长眉声称只能录一人',ledger=ledger);allowed['claims'][0].update(kind='STATEMENT',speaker='长眉')
        g._validate_review(allowed,'长眉声称只能录一人',ledger,False,[])
        allowed['claims'][0]['speaker']='徒弟'
        with self.assertRaisesRegex(g.GenerationError,'speaker'):g._validate_review(allowed,'摘要',ledger,False,[])

    def test_mixed_unit_can_have_separate_supported_claims(self):
        ledger=fixture_evidence();r=review('可能是故事',ledger=ledger)
        r['claims'].append(dict(r['claims'][0],kind='INFERENCE'))
        g._validate_review(r,'可能是故事',ledger,False,[])

    def test_every_unit_must_be_reviewed(self):
        r=review('第一段\n第二段');r['claims'].pop()
        with self.assertRaisesRegex(g.GenerationError,'omitted|account for generated text'):g._validate_review(r,'第一段\n第二段',fixture_evidence(),False,[])

    def test_presentation_does_not_exempt_story_facts(self):
        r=review('场景一：');r['claims'][0].update(kind='PRESENTATION',evidenceIds=[])
        g._validate_review(r,'场景一：',fixture_evidence(),False,[])
        with self.assertRaisesRegex(g.GenerationError,'structural'):g._validate_review(r,'仓中还有粮食',fixture_evidence(),False,[])

    def test_malformed_review_and_ids_rejected(self):
        for mutate in (lambda r:r['checks'].pop('plan'),lambda r:r.update(extra=True),lambda r:r['claims'][0].update(evidenceIds=[{}])):
            r=review();mutate(r)
            with self.assertRaises(g.GenerationError):g._validate_review(r,'摘要',fixture_evidence(),False,[])

    def test_creative_units_are_fiction_without_source_fact_requirement(self):
        content='沈照在盐港发现账簿。'
        raw={'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
             'claims':[{'path':'content/0','status':'PASS'}],
             'states':[{'entity':'沈照','attribute':'location','before':'UNKNOWN','after':'盐港','unitId':'content/0','causeUnitId':''}]}
        normalized=g._resolve_review(raw,content,True)
        self.assertEqual(normalized['claims'][0]['kind'],'FICTION')
        g._validate_review(normalized,content,[],True,[])

    def test_state_units_never_allow_invented_quotes(self):
        r=review();r['states']=[{'entity':'仓印','attribute':'possession','before':'UNKNOWN','after':'陆七','unitId':'content/99','causeUnitId':''}]
        with self.assertRaisesRegex(g.GenerationError,'unknown'):g._resolve_review(r,'摘要')

    def test_cross_chapter_state_chain_and_causal_passage(self):
        content='陆七仍持钥匙。沈照拿到钥匙。'
        r=review(content,creative=True);r['states']=[{'entity':'钥匙','attribute':'possession','before':'沈照','after':'沈照','quote':'沈照拿到钥匙。','causeQuote':''}]
        prior=[{'entity':'钥匙','attribute':'possession','after':'陆七','originVersionId':'v1'}]
        with self.assertRaisesRegex(g.GenerationError,'chain'):g._validate_review(r,content,[],True,prior)
        r['states'][0]['before']='陆七'
        with self.assertRaisesRegex(g.GenerationError,'causal'):g._validate_review(r,content,[],True,prior)
        r['states'][0]['causeQuote']='沈照拿到钥匙。'
        self.assertEqual(g._validate_review(r,content,[],True,prior)[0]['after'],'沈照')

    def test_semantic_rejection_repairs_once_with_specific_diagnostic(self):
        class Semantic(Opener):
            reviews=0
            def open(self,req,**kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                prompt=json.loads(req.data)['prompt']
                if '\n候选字段：' in prompt:
                    self.reviews+=1
                    if self.reviews==1:
                        self.calls+=1;self.prompts.append(prompt)
                        r=review();r['checks']['facts']='FAIL';r['findings']=['原文府库空无一物，不能写还有余粮']
                        return Response(json.dumps(r,ensure_ascii=False))
                return super().open(req,**kwargs)
        opener=Semantic(['{"content":"府库还有余粮"}','{"edits":[{"path":"content/0","replacement":"府库空无一物"}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaises(g.GenerationError) as caught: g.generate('REFERENCE_SUMMARY',params(),CFG)
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],'府库还有余粮')
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))
        self.assertIn('不能写还有余粮',caught.exception.evidence['error'])

    def test_semantic_failure_is_not_success_after_bound(self):
        class Reject(Opener):
            def open(self,req,**kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                if '\n候选字段：' in json.loads(req.data)['prompt']:
                    self.calls+=1;r=review();r['checks']['continuity']='FAIL';r['findings']=['仓印丢失却无故在手中']
                    return Response(json.dumps(r,ensure_ascii=False))
                return super().open(req,**kwargs)
        opener=Reject(['{"content":"错误正文"}','{"edits":[{"path":"content/0","replacement":"错误正文"}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'content quality rejected') as ctx:g.generate('REFERENCE_SUMMARY',params(),CFG)
        self.assertEqual(ctx.exception.evidence['status'],'failed')
        self.assertFalse(any(c['stage']=='repair' for c in ctx.exception.evidence['calls']))
        self.assertEqual(ctx.exception.evidence['diagnostics']['candidate']['content'],'错误正文')

    def test_default_reduce_eight_long_children_does_not_repeat_summaries(self):
        ids=[str(uuid.UUID(int=i+1)) for i in range(8)]
        children=[{'id':i,'content':'甲持有银子。'*100,'coverage':[i],'evidence':fixture_evidence()} for i in ids]
        snap={'reviewPolicy':POLICY,'type':'REFERENCE_REDUCE','projectId':'p','referenceId':'r','children':children,'coverageHash':hashlib.sha256(','.join(ids).encode()).hexdigest()}
        opener=Opener(['{"content":"归并概览"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):g.generate('REFERENCE_REDUCE',{'model':CFG['allowed_models'][0],'snapshot':snap},CFG)
        self.assertNotIn('甲持有银子。'*100,opener.prompts[0]);self.assertEqual(opener.calls,2)

    def test_long_source_batches_preserve_all_units_and_review_budget_refuses_truncation(self):
        text=('甲在门外。\n'*570)+'最后一行'
        p=params();p['snapshot']['segment'].update(text=text,start=0,end=len(text),sha256=hashlib.sha256(text.encode()).hexdigest())
        opener=Opener(['{"content":"甲在门外"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'review.*budget') as caught:g.generate('REFERENCE_SUMMARY',p,CFG)
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],'甲在门外')
        extraction=[x for x in opener.prompts if x.startswith('从编号原文')]
        self.assertGreater(len(extraction),1);self.assertLessEqual(len(extraction),4)
        reconstructed=''.join(u['text'] for p in extraction for u in json.loads(p.split('\n',1)[1]))
        self.assertEqual(reconstructed,text)
        for prompt in opener.prompts:self.assertLessEqual(len(prompt.encode())+2048+1024,16384)

    def test_legacy_evidence_and_original_independent_generation_rejected(self):
        with self.assertRaisesRegex(g.GenerationError,'legacy'):g._inherited_evidence({'rootSummary':{'content':'旧摘要'}})
        p={'model':CFG['allowed_models'][0],'snapshot':{'type':'REFERENCE_NOVEL_GENERATE','projectId':'p','referenceId':'r','mode':'ORIGINAL','episode':{}}}
        with self.assertRaisesRegex(g.GenerationError,'ORIGINAL'):g.generate('REFERENCE_NOVEL_GENERATE',p,CFG)

    def test_cancel_between_stages_stops_further_calls(self):
        opener=Opener([])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'cancelled'):g.generate('REFERENCE_SUMMARY',params(),CFG,lambda:opener.calls>=1)
        self.assertEqual(opener.calls,1)

    def test_review_schema_constrains_ids_and_speakers(self):
        schema=g._extraction_schema([{'unitId':'s0'}]);variants=schema['properties']['evidence']['items']['oneOf']
        self.assertEqual(variants[0]['properties']['speaker'],{'const':''})
        self.assertEqual(variants[1]['properties']['sourceUnitId']['enum'],['s0'])
        self.assertFalse(g._review_schema('正文',[],True)['additionalProperties'])

    def test_review_protocol_repair_does_not_rewrite_correct_story(self):
        class MalformedOnce(Opener):
            reviews=0
            def open(self,req,**kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                if '\n候选字段：' in json.loads(req.data)['prompt']:
                    self.reviews+=1
                    if self.reviews==1:
                        self.calls+=1;self.prompts.append(json.loads(req.data)['prompt'])
                        return Response('{"checks":{}}')
                return super().open(req,**kwargs)
        opener=MalformedOnce(['{"content":"原本正确的候选"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):result=g.generate('REFERENCE_SUMMARY',params(),CFG)
        self.assertEqual(result['content'],'原本正确的候选');self.assertEqual(result['metadata']['repairAttempts'],0)
        self.assertEqual(result['metadata']['reviewRepairAttempts'],1);self.assertEqual(opener.calls,4)

    def test_laundering_fact_as_unattributed_statement_or_unmarked_inference_fails(self):
        content='四名旅人已经参加考试，三人被拒绝录取。'
        ledger=g._evidence([{'kind':'STATEMENT','claim':'只能录一人','speaker':'骗子','sourceId':'r','quote':'骗子说只能录一人。'}],[{'sourceId':'r','start':0,'text':'骗子说只能录一人。'}])
        r=review(content,ledger=ledger);r['claims'][0].update(kind='STATEMENT',speaker='骗子')
        with self.assertRaisesRegex(g.GenerationError,'attribution'):g._validate_review(r,content,ledger,False,[])
        r['claims'][0].update(kind='INFERENCE',speaker='')
        with self.assertRaisesRegex(g.GenerationError,'uncertain'):g._validate_review(r,content,ledger,False,[])

    def test_unsupported_candidate_verdict_is_semantic_rejection(self):
        r=review();r['claims'][0]['support']='UNKNOWN'
        with self.assertRaises(g.SemanticError):g._validate_review(r,'摘要',fixture_evidence(),False,[])

    def test_optional_review_model_is_allowlisted_serial_and_released(self):
        class Models(Opener):
            models=[]
            def open(self,req,**kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                body=json.loads(req.data);self.models.append(body['model']);assert body['keep_alive']==0
                return super().open(req,**kwargs)
        opener=Models(['{"content":"摘要"}']);cfg=dict(CFG,allowed_models=CFG['allowed_models']+['reviewer'],review_model='reviewer')
        with patch.object(g.urllib.request,'build_opener',return_value=opener):result=g.generate('REFERENCE_SUMMARY',params(),cfg)
        self.assertEqual(opener.models,[CFG['allowed_models'][0],CFG['allowed_models'][0],'reviewer'])
        self.assertEqual(result['metadata']['quality']['reviewModel'],'reviewer')
        with self.assertRaisesRegex(g.GenerationError,'review model'):g.generate('REFERENCE_SUMMARY',params(),dict(CFG,review_model='outside'))

    def test_primary_passages_are_deduplicated_from_fallible_hints(self):
        ledger=fixture_evidence();other=dict(ledger[0],claim='另一种解释');other.pop('id');other['id']=hashlib.sha256(g._json(other).encode()).hexdigest()[:16]
        view=g._evidence_view(ledger+[other]);self.assertEqual(len(view['primaryPassages']),1);self.assertEqual(len(view['fallibleExtractionHints']),2)

if __name__=='__main__':unittest.main()
