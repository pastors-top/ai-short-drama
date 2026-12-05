"""E1: a true late-chapter fact must be citable without weakening source rules."""
import hashlib
import json
import unittest
from unittest.mock import patch
from test_generator import g, CFG, POLICY, SEG, Opener, Response


def reading_params():
    lines=['少年在城中谋生。\n']+['城里第%d处有人经过。\n'%i for i in range(1,26)]
    lines+=['师父常常出现在少年的思绪中。\n','少年打算攒钱给师父买一间房。\n']
    text=''.join(lines)
    return {'model':CFG['allowed_models'][0], 'snapshot':{'type':'REFERENCE_SUMMARY','mode':'CREATION','projectId':'p','referenceId':'r',
        'reviewPolicy':POLICY,'qualityProtocol':2,'adaptationTraceVersion':1,
        'analysisPurpose':'CREATION_CORE','analysisGeneration':'creation-core-v1',
        'segment':{'id':SEG,'index':0,'start':90,'end':90+len(text),'text':text,'sha256':hashlib.sha256(text.encode()).hexdigest()}}}


class SupplementOpener(Opener):
    def __init__(self,values=None,kind='FACT',source='s27',repeat=False,repair=False,unknown=False):
        super().__init__(values or ['{"content":"少年想攒钱给师父买房。"}'])
        self.kind,self.source,self.repeat,self.repair,self.unknown=kind,source,repeat,repair,unknown
        self.final_reviews=0;self.requests=[]

    def open(self,request,**kwargs):
        if not request.data:return super().open(request,**kwargs)
        body=json.loads(request.data);self.requests.append(body);prompt=body['prompt']
        if prompt.startswith('从编号原文'):
            self.calls+=1;self.prompts.append(prompt)
            return Response(json.dumps({'evidence':[{'sourceUnitId':'s'+str(i),'kind':'FACT','claim':'城中见闻'+str(i),'speaker':''} for i in range(7)]+
                [{'sourceUnitId':'s26','kind':'INFERENCE','claim':'少年可能牵挂师父','speaker':''}]},ensure_ascii=False))
        if prompt.startswith('你是独立的候选命题原文回查员'):
            self.calls+=1;self.prompts.append(prompt)
            item={'sourceUnitId':self.source,'kind':self.kind,'claim':'少年打算攒钱给师父买房','speaker':'少年' if self.kind=='STATEMENT' else ''}
            return Response(json.dumps({'evidence':[item,item] if self.repeat else [item],'complete':True},ensure_ascii=False))
        if '\n候选字段：' in prompt:
            self.calls+=1;self.prompts.append(prompt);self.final_reviews+=1
            fields=json.loads(prompt.split('\n候选字段：',1)[1].split('\n只修复审核记录',1)[0])
            evidence=json.loads(prompt.split('这不是待审候选，不要复列证据命题）：',1)[1].split('\n章节约束与前文：',1)[0])['fallibleExtractionHints']
            item=next(e for e in evidence if e['claim']=='少年打算攒钱给师父买房')
            status='UNKNOWN' if self.unknown or (self.repair and self.final_reviews==1) else 'SUPPORTED'
            return Response(json.dumps({'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
                'claims':[{'path':path,'kind':'FACT','speaker':'','support':status,'evidenceIds':[item['id']]} for path in fields],
                'states':[]},ensure_ascii=False))
        return super().open(request,**kwargs)


def run_supplement(opener=None):
    p=reading_params();opener=opener or SupplementOpener()
    with patch.object(g.urllib.request,'build_opener',return_value=opener):
        result=g.generate('REFERENCE_SUMMARY',p,dict(CFG,num_ctx=65536,max_input_chars=24000))
    return {'params':p,'result':result},opener


class SourceSupplementTests(unittest.TestCase):
    def test_correct_fact_outside_initial_eight_gets_exact_source_and_final_review(self):
        fixture,opener=run_supplement(SupplementOpener(repeat=True))
        p=fixture['params'];result=fixture['result'];q=result['metadata']['quality']
        self.assertEqual(len(q['evidence']),9)  # Not every original unit becomes FACT.
        added=next(e for e in q['evidence'] if e['claim']=='少年打算攒钱给师父买房')
        self.assertEqual(added['kind'],'FACT');self.assertEqual(added['quote'],'少年打算攒钱给师父买一间房。\n')
        start=added['start']-p['snapshot']['segment']['start']
        self.assertEqual(p['snapshot']['segment']['text'][start:start+len(added['quote'])],added['quote'])
        self.assertEqual(q['review']['claims'][0]['evidenceIds'],[added['id']])
        self.assertEqual(q['stateMemory'],[]);self.assertEqual(q['review']['states'],[])
        supplement=next(r for r in opener.requests if r['prompt'].startswith('你是独立的候选命题原文回查员'))
        self.assertEqual(supplement['model'],POLICY['reviewer']['name'])
        self.assertIn(p['snapshot']['segment']['sha256'],supplement['prompt'])
        for line in p['snapshot']['segment']['text'].splitlines(keepends=True):
            self.assertIn(json.dumps(line,ensure_ascii=False),supplement['prompt'])
        self.assertEqual(len(q['evidenceSupplements']['rounds'][0]['addedEvidenceIds']),1)
        g._adaptation_trace.validate(p['snapshot'],result['content'],q,g._units(result['content']))

    def test_inference_or_character_statement_cannot_be_laundered_into_fact(self):
        for kind in ('INFERENCE','STATEMENT'):
            with self.subTest(kind=kind),self.assertRaisesRegex(g.GenerationError,'promoted to fact') as caught:
                run_supplement(SupplementOpener(kind=kind))
            self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')
            self.assertNotIn('repair',[c['stage'] for c in caught.exception.evidence['calls']])

    def test_forged_source_id_and_incomplete_input_fail_without_story_rewrite(self):
        with self.assertRaisesRegex(g.GenerationError,'unknown original source unit') as caught:
            run_supplement(SupplementOpener(source='s999'))
        self.assertNotIn('repair',[c['stage'] for c in caught.exception.evidence['calls']])
        p=reading_params();units=g._source_units([{'sourceId':'r','start':90,'text':p['snapshot']['segment']['text']}])
        with self.assertRaisesRegex(ValueError,'source ending'):
            g._source_supplement.validate_units(p['snapshot'],units[:-1])
        units[-1]['text']='伪造的原句。'
        with self.assertRaises(ValueError):g._source_supplement.validate_units(p['snapshot'],units)

    def test_repaired_candidate_is_looked_up_and_reviewed_again(self):
        opener=SupplementOpener(['{"content":"少年已经给师父买房。"}',
            '{"edits":[{"path":"content/0","replacement":"少年想攒钱给师父买房。"}]}'],repair=True)
        fixture,_=run_supplement(opener);q=fixture['result']['metadata']['quality']
        rounds=q['evidenceSupplements']['rounds']
        self.assertEqual([r['attempt'] for r in rounds],[0,1])
        self.assertNotEqual(rounds[0]['contentSha256'],rounds[1]['contentSha256'])
        self.assertEqual(rounds[1]['contentSha256'],q['contentSha256'])
        self.assertEqual(rounds[1]['addedEvidenceIds'],[])
        self.assertEqual(len(q['evidence']),9)

    def test_unknown_support_still_rejects_after_bounded_repair(self):
        opener=SupplementOpener(['{"content":"少年已经给师父买房。"}',
            '{"edits":[{"path":"content/0","replacement":"少年已经给师父买房。"}]}'],unknown=True)
        with self.assertRaisesRegex(g.GenerationError,'one bounded repair'):run_supplement(opener)

    def test_record_limit_dedup_and_no_progress_are_explicit(self):
        p=reading_params();units=g._source_units([{'sourceId':'r','start':90,'text':p['snapshot']['segment']['text']}])
        record={'sourceUnitId':'s27','kind':'FACT','claim':'少年打算攒钱给师父买房','speaker':''}
        initial=[]
        for i in range(64):initial.extend(g._extract_evidence({'evidence':[dict(record,claim='记录'+str(i))]},units))
        with self.assertRaisesRegex(ValueError,'64 records'):
            g._source_supplement.merge({'evidence':[record],'complete':True},initial,units,p['snapshot'],8,g._extract_evidence)
        self.assertEqual(len(initial),64)
        existing=g._extract_evidence({'evidence':[record]},units)
        with self.assertRaisesRegex(ValueError,'no progress'):
            g._source_supplement.merge({'evidence':[record],'complete':False},existing,units,p['snapshot'],8,g._extract_evidence)
        with self.assertRaisesRegex(ValueError,'output budget'):g._source_supplement.output_limit(256)

    def test_reading_states_empty_rule_does_not_change_original_review(self):
        content='少年想攒钱给师父买房。'
        self.assertEqual(g._review_schema(content,[],False,reading=True)['properties']['states']['maxItems'],0)
        self.assertEqual(g._review_schema(content,[],False)['properties']['states']['maxItems'],8)
        schema=g._source_supplement.schema(g._extraction_schema([{'unitId':'s0'}]),8)
        self.assertEqual(schema['properties']['evidence']['maxItems'],8)
        self.assertEqual(schema['properties']['evidence']['minItems'],0)

    def test_complete_source_batches_fit_default_and_large_context_without_sampling(self):
        cases=[]
        for paragraphs in (30,100):
            line='甲走进大厅，乙仍留在门外。'*50
            cases.append(('\n'.join(line[:6000//paragraphs-1] for _ in range(paragraphs)),32768,12000))
        cases.append((('甲走进大厅，乙仍留在门外。\n'*400)[:6000],65536,24000))
        for text,num_ctx,budget in cases:
            p=reading_params();p['snapshot']['segment'].update(text=text,start=0,end=len(text),sha256=hashlib.sha256(text.encode()).hexdigest())
            units=g._source_units([{'sourceId':'r','start':0,'text':text}])
            def fits(batch):
                prompt=g._source_supplement.prompt(p['snapshot'],units,g._units('甲进入大厅，乙留在门外。'),[],8,batch)
                schema=g._source_supplement.schema(g._extraction_schema(batch),8)
                return len(prompt)<=budget+4500 and len(prompt.encode())+len(g._json(schema).encode())+2048+1024<=num_ctx
            batches=g._source_supplement.partition(units,fits)
            self.assertEqual([u['unitId'] for b in batches for u in b],[u['unitId'] for u in units])
            self.assertTrue(all(fits(b) for b in batches))

    def test_complete_true_in_early_batch_cannot_skip_late_source_fact(self):
        text='甲走进大厅，乙仍留在门外。\n'*399+'少年打算攒钱给师父买一间房。\n'
        p=reading_params();p['snapshot']['segment'].update(text=text,start=0,end=len(text),sha256=hashlib.sha256(text.encode()).hexdigest())
        class MultiBatch(Opener):
            def __init__(self):super().__init__(['{"content":"少年想攒钱给师父买房。"}']);self.supplement_batches=[]
            def open(self,request,**kwargs):
                if request.data:
                    prompt=json.loads(request.data)['prompt']
                    if prompt.startswith('你是独立的候选命题原文回查员'):
                        self.calls+=1;self.prompts.append(prompt)
                        batch=json.loads(prompt.split('本批可选原文单元（完整保留，按正文顺序）：',1)[1].split('\n本批已有证据',1)[0])
                        self.supplement_batches.append([u['unitId'] for u in batch])
                        found=[u for u in batch if '买一间房' in u['text']]
                        records=[{'sourceUnitId':u['unitId'],'kind':'FACT','claim':'少年打算攒钱给师父买房','speaker':''} for u in found]
                        return Response(json.dumps({'evidence':records,'complete':True},ensure_ascii=False))
                return super().open(request,**kwargs)
        opener=MultiBatch()
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_SUMMARY',p,dict(CFG,num_ctx=65536,max_input_chars=12000))
        q=result['metadata']['quality']
        self.assertGreater(len(opener.supplement_batches),1)
        self.assertEqual([i for b in opener.supplement_batches for i in b],['s'+str(i) for i in range(400)])
        self.assertTrue(any(e['claim']=='少年打算攒钱给师父买房' for e in q['evidence']))
        self.assertEqual(len(q['evidenceSupplements']['sourceBatches'][0]['batches']),len(opener.supplement_batches))

    def test_incomplete_round_replans_budget_after_evidence_growth(self):
        text='甲走进大厅，乙仍留在门外。\n'*400
        p=reading_params();p['snapshot']['segment'].update(text=text,start=0,end=len(text),sha256=hashlib.sha256(text.encode()).hexdigest())
        class Growing(Opener):
            def __init__(self):super().__init__(['{"content":"甲进入大厅。"}']);self.lookups=[]
            def open(self,request,**kwargs):
                if request.data:
                    body=json.loads(request.data);prompt=body['prompt']
                    if prompt.startswith('你是独立的候选命题原文回查员'):
                        self.calls+=1;self.prompts.append(prompt)
                        batch=json.loads(prompt.split('本批可选原文单元（完整保留，按正文顺序）：',1)[1].split('\n本批已有证据',1)[0])
                        self.lookups.append((body,[u['unitId'] for u in batch]))
                        first=len(self.lookups)==1
                        records=[{'sourceUnitId':u['unitId'],'kind':'FACT','claim':'甲进入大厅，乙留在门外。','speaker':''} for u in batch[:8]] if first else []
                        return Response(json.dumps({'evidence':records,'complete':not first},ensure_ascii=False))
                return super().open(request,**kwargs)
        opener=Growing()
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_SUMMARY',p,dict(CFG,num_ctx=65536,max_input_chars=12000))
        for body,_ in opener.lookups:
            self.assertLessEqual(len(body['prompt']),16500)
            self.assertLessEqual(len(body['prompt'].encode())+len(g._json(body['format']).encode())+2048+1024,65536)
        self.assertLessEqual(len(opener.lookups[1][1]),len(opener.lookups[0][1]))
        audit=result['metadata']['quality']['evidenceSupplements']
        self.assertFalse(audit['rounds'][0]['review']['complete'])
        self.assertEqual([u for b in audit['sourceBatches'][0]['batches'] for u in b['unitIds']],['s'+str(i) for i in range(400)])


if __name__=='__main__':unittest.main()
