import hashlib
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('reference_generator', Path(__file__).resolve().parents[2] / 'workers/reference-worker/generator.py')
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
SEG = '013cb5b0-447d-4a81-b366-55046ba88d35'
CFG = {'ollama_url':'http://127.0.0.1:11434', 'allowed_models':['qwen3-4b:latest','reviewer'], 'review_model':'reviewer', 'timeout':1, 'max_input_chars':12000, 'num_ctx':16384}
POLICY = {'generator':{'name':'qwen3-4b:latest','digest':'a'*64},'reviewer':{'name':'reviewer','digest':'b'*64}}

def params():
    text = '甲😀乙'
    return {'model':'qwen3-4b:latest', 'snapshot':{'reviewPolicy':POLICY,'type':'REFERENCE_SUMMARY','projectId':'project','referenceId':'reference','segment':{'id':SEG,'index':0,'start':4,'end':7,'text':text,'sha256':hashlib.sha256(text.encode()).hexdigest()}}}
def fixture_evidence():
    return g._evidence([{'kind':'FACT','claim':'原文记载','speaker':'','sourceId':'r','quote':'故事'}],[{'sourceId':'r','start':0,'text':'故事'}])
class Response:
    def __init__(self, raw): self.raw=raw
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self, n): return json.dumps({'response':self.raw}, ensure_ascii=False).encode()
class TagsResponse(Response):
    def read(self,n):
        return json.dumps({'models':[{'name':v['name'],'digest':v['digest']} for v in POLICY.values()]}).encode()

class Opener:
    def __init__(self, values): self.values=iter(values); self.calls=0; self.prompts=[]
    def open(self,*args,**kwargs):
        if args[0].full_url.endswith('/api/tags'): return TagsResponse('')
        self.calls += 1
        prompt=json.loads(args[0].data)['prompt'];self.prompts.append(prompt)
        if prompt.startswith('从编号原文'):
            units=json.loads(prompt.split('\n',1)[1])
            return Response(json.dumps({'evidence':[{'sourceUnitId':units[0]['unitId'],'kind':'FACT','claim':'原文记载','speaker':''}]},ensure_ascii=False))
        if prompt.startswith('你是独立的候选命题原文回查员'):
            return Response('{"evidence":[],"complete":true}')
        if '\n候选字段：' in prompt:
            fields=json.loads(prompt.split('\n候选字段：',1)[1].split('\n证据：',1)[0].split('\n只修复审核记录',1)[0])
            if '\n原文证据（' in prompt:
                evidence=json.loads(prompt.split('这不是待审候选，不要复列证据命题）：',1)[1].split('\n章节约束与前文：',1)[0])
            else:evidence=json.loads(prompt.split('\n证据：',1)[1].split('\n章节约束与前文：',1)[0])
            derived = isinstance(evidence,dict) and 'secondaryReviewedSummaries' in evidence
            if isinstance(evidence,dict):evidence=evidence['secondaryReviewedSummaries' if derived else 'fallibleExtractionHints']
            creative=not evidence
            claims=[{'path':p,'status':'PASS'} if creative else {'path':p,'kind':'INFERENCE' if derived else 'FACT','speaker':'','support':'SUPPORTED','evidenceIds':[evidence[0]['id']]} for p in fields]
            states=[{'entity':'主角','attribute':'location','before':'UNKNOWN','after':'场景','unitId':next(iter(fields)),'causeUnitId':''}] if creative and not next(iter(fields.values())).lstrip().startswith('[') else []
            return Response(json.dumps({'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],'claims':claims,'states':states},ensure_ascii=False))
        value=next(self.values)
        if isinstance(value, Exception): raise value
        return Response(value)
class Tests(unittest.TestCase):
    def test_summary_requests_exact_schema_without_changing_sampling(self):
        requests = []
        class Capture(Opener):
            def open(self, request, **kwargs):
                if not request.full_url.endswith('/api/tags'):
                    requests.append(json.loads(request.data))
                return super().open(request, **kwargs)
        with patch.object(g.urllib.request, 'build_opener', return_value=Capture(['{"content":"摘要"}'])):
            result = g.generate('REFERENCE_SUMMARY', params(), CFG)
        generated = next(r for r in requests if r['prompt'].startswith('你是中文小说及短剧助手'))
        self.assertEqual(generated['format'], {'type':'object', 'properties':{'content':{'type':'string','maxLength':1000}}, 'required':['content'], 'additionalProperties':False})
        self.assertNotIn('temperature', generated['options'])
        self.assertEqual(result['metadata']['quality']['version'], 2)
        self.assertEqual(requests[0]['options']['temperature'], 0)

    def test_summary_schema_does_not_replace_independent_review(self):
        class RejectReview(Opener):
            def open(self, request, **kwargs):
                if not request.full_url.endswith('/api/tags') and '\n候选字段：' in json.loads(request.data)['prompt']:
                    return Response('{"checks":{},"claims":[],"findings":[],"states":[]}')
                return super().open(request, **kwargs)
        with patch.object(g.urllib.request, 'build_opener', return_value=RejectReview(['{"content":"摘要"}'])):
            with self.assertRaises(g.GenerationError) as caught:
                g.generate('REFERENCE_SUMMARY', params(), CFG)
        self.assertEqual(caught.exception.evidence['reviewProof']['status'], 'REJECTED')

    def test_codepoint_digest_and_retry(self):
        opener=Opener(['not json', '{"content":"摘要"}'])
        with patch.object(g.urllib.request, 'build_opener', return_value=opener):
            result=g.generate('REFERENCE_SUMMARY',params(),CFG)
        self.assertEqual(result['content'],'摘要'); self.assertEqual(result['metadata']['repairAttempts'],1)
        self.assertEqual(opener.calls,4)
        p=params(); p['snapshot']['segment']['end']=8
        with self.assertRaises(g.GenerationError): g.generate('REFERENCE_SUMMARY',p,CFG)
        p=params(); p['snapshot']['segment']['sha256']='0'*64
        with self.assertRaises(g.GenerationError): g.generate('REFERENCE_SUMMARY',p,CFG)
    def test_bounded_bad_json_and_unreachable(self):
        for values in (['bad','bad'], [ConnectionRefusedError()]):
            with patch.object(g.urllib.request,'build_opener',return_value=Opener(values)):
                with self.assertRaises(g.GenerationError) as e: g.generate('REFERENCE_SUMMARY',params(),CFG)
                self.assertEqual(e.exception.evidence['status'],'failed')
    def test_cancel_and_model_allowlist(self):
        with self.assertRaisesRegex(g.GenerationError,'cancelled'): g.generate('REFERENCE_SUMMARY',params(),CFG,lambda:True)
        p=params(); p['model']='other'
        with self.assertRaisesRegex(g.GenerationError,'allowlist'): g.generate('REFERENCE_SUMMARY',p,CFG)
        with self.assertRaisesRegex(g.GenerationError,'loopback'): g.generate('REFERENCE_SUMMARY',params(),dict(CFG,ollama_url='http://example.com'))
    def test_coverage_and_outline_ids(self):
        coverage=[SEG]; digest=hashlib.sha256(SEG.encode()).hexdigest()
        snap={'reviewPolicy':POLICY,'type':'REFERENCE_OUTLINE','projectId':'p','referenceId':'r','rootSummary':{'content':'故事','coverage':coverage,'coverageHash':digest,'evidence':fixture_evidence()},'sourceGroups':[{'id':'group-1','content':'摘要','coverage':coverage}]}
        p={'model':'qwen3-4b:latest','snapshot':snap}
        g._validate_input('REFERENCE_OUTLINE',p,CFG)
        out={'content':{'episodes':[{'episodeId':SEG,'number':1,'title':'一','summary':'内容','sourceGroupIds':['group-1']}]}}
        g._validate_output('REFERENCE_OUTLINE',out,snap)
        out['content']['episodes'][0]['sourceGroupIds']=['other']
        with self.assertRaises(g.GenerationError): g._validate_output('REFERENCE_OUTLINE',out,snap)
        snap['rootSummary']['coverageHash']='0'*64
        with self.assertRaises(g.GenerationError): g._validate_input('REFERENCE_OUTLINE',p,CFG)
    def test_context_options_and_chinese_budget(self):
        p=params(); text='文'*2000
        p['snapshot']['segment'].update(text=text, start=0, end=len(text), sha256=hashlib.sha256(text.encode()).hexdigest())
        class Capture(Opener):
            def open(self, req, **kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                body=json.loads(req.data)
                is_generation = body['prompt'].startswith('你是中文小说及短剧助手')
                assert body['options']==dict({'num_ctx':16384,'num_predict':2048},**({'temperature':0} if isinstance(body['format'],dict) and not is_generation else {}))
                assert body['truncate'] is False and body['shift'] is False
                return super().open(req,**kwargs)
        with patch.object(g.urllib.request,'build_opener',return_value=Capture(['{"content":"摘要"}'])):
            result=g.generate('REFERENCE_SUMMARY',p,CFG)
        self.assertLessEqual(result['metadata']['promptBytes'] + 2048 + 1024,16384)
        with patch.object(g.urllib.request,'build_opener',return_value=Opener([])):
            with self.assertRaisesRegex(g.GenerationError,'context budget'):
                g.generate('REFERENCE_SUMMARY',p,dict(CFG,num_ctx=8192))
    def test_whitespace_segment_is_deterministic_and_covered(self):
        p=params(); text='  \n'
        p['snapshot']['segment'].update(text=text, start=0, end=len(text), sha256=hashlib.sha256(text.encode()).hexdigest())
        with patch.object(g.urllib.request,'build_opener',side_effect=AssertionError('must not call model')):
            result=g.generate('REFERENCE_SUMMARY',p,CFG)
        self.assertEqual(result['metadata']['method'], 'deterministic-whitespace')
        self.assertEqual(result['content'], '该片段仅含空白字符')
    def test_summary_limit_uses_java_utf16_units(self):
        g._validate_output('REFERENCE_SUMMARY', {'content':'😀'*500}, {})
        with self.assertRaisesRegex(g.GenerationError,'1000 UTF-16'):
            g._validate_output('REFERENCE_SUMMARY', {'content':'😀'*501}, {})
    def test_settings_rejects_missing_required_field(self):
        with self.assertRaisesRegex(g.GenerationError, 'settings.characters'):
            g._validate_output('REFERENCE_SETTINGS', {'content':{'premise':'前提','world':'世界','conflict':'冲突'}}, {})
    def test_reduce_coverage_integrity(self):
        coverage=[SEG]; digest=hashlib.sha256(SEG.encode()).hexdigest()
        snap={'reviewPolicy':POLICY,'type':'REFERENCE_REDUCE','projectId':'p','referenceId':'r','children':[{'id':'summary-1','content':'摘要','coverage':coverage,'evidence':fixture_evidence()}], 'coverageHash':digest}
        p={'model':'qwen3-4b:latest','snapshot':snap}
        opener=Opener(['{"content":"归并"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            self.assertEqual(g.generate('REFERENCE_REDUCE',p,CFG)['content'],'归并')
        snap['children'].append({'id':'summary-2','content':'重复','coverage':coverage})
        with self.assertRaisesRegex(g.GenerationError,'unique'): g.generate('REFERENCE_REDUCE',p,CFG)
    def test_large_coverage_proof_is_not_model_prompt(self):
        import uuid
        coverage=[str(uuid.UUID(int=i+1)) for i in range(700)]
        digest=hashlib.sha256(','.join(coverage).encode()).hexdigest()
        snap={'reviewPolicy':POLICY,'type':'REFERENCE_SETTINGS','projectId':'p','referenceId':'r','rootSummary':{'content':'故事','coverage':coverage,'coverageHash':digest,'evidence':fixture_evidence()},'sourceGroups':[{'id':'group-1','content':'摘要','coverage':coverage}]}
        p={'model':'qwen3-4b:latest','snapshot':snap}
        with patch.object(g.urllib.request,'build_opener',return_value=Opener(['{"content":{"premise":"前提","world":"世界","characters":"人物","conflict":"冲突"}}'])):
            self.assertEqual(g.generate('REFERENCE_SETTINGS',p,CFG)['content']['world'],'世界')
    def test_creative_chapter_and_plan_prompts_and_validation(self):
        snap={'reviewPolicy':POLICY,'type':'REFERENCE_NOVEL_GENERATE','projectId':'p','referenceId':'r','creativeDraft':True,'episode':{'episodeId':SEG,'title':'新章','summary':'新故事'},'sourceText':'参考'}
        p={'model':'qwen3-4b:latest','snapshot':snap}
        class Capture(Opener):
            def open(self, req, **kwargs):
                if req.full_url.endswith('/api/tags'): return TagsResponse('')
                self.prompt=json.loads(req.data)['prompt']
                return super().open(req, **kwargs)
        c=Capture(['{"content":"原创章节"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=c): g.generate('REFERENCE_NOVEL_GENERATE',p,CFG)
        self.assertIn('创作独立人物与情节','\n'.join(c.prompts))
        snap.pop('creativeDraft');snap['creativePlanDraft']=True
        result=json.dumps({'content':json.dumps([{'title':'新章','brief':'新故事'}],ensure_ascii=False)},ensure_ascii=False)
        c=Capture([result])
        with patch.object(g.urllib.request,'build_opener',return_value=c): g.generate('REFERENCE_NOVEL_GENERATE',p,CFG)
        self.assertIn('规划独立新小说章节','\n'.join(c.prompts))
        with self.assertRaises(g.GenerationError): g._validate_output('REFERENCE_NOVEL_GENERATE',{'content':'不是JSON'},snap)
    def test_budget_refuses_truncation(self):
        p=params(); p['snapshot']['extra']='x'*12001
        with patch.object(g.urllib.request,'build_opener',return_value=Opener([])):
            with self.assertRaisesRegex(g.GenerationError,'budget'): g.generate('REFERENCE_SUMMARY',p,CFG)

class ScriptStateReviewOnlyContract(unittest.TestCase):
    def test_adopted_content_is_returned_unchanged_with_bound_proof(self):
        original = '第一场\n甲把钥匙交给乙。\n'
        snapshot = {'type':'REFERENCE_SCRIPT', 'projectId':'project', 'referenceId':'reference',
                    'mode':'ORIGINAL', 'qualityProtocol':2, 'reviewPolicy':POLICY,
                    'scriptStateProtocol':1, 'scriptStateReviewOnly':True,
                    'scriptVersionId':'version-1', 'scriptReviewContent':original,
                    'scriptContinuity':{'stateMemory':[]}}
        opener = Opener(['{"states":[]}'])
        with patch.object(g.urllib.request, 'build_opener', return_value=opener):
            result = g.generate('REFERENCE_SCRIPT', {'model':'qwen3-4b:latest', 'snapshot':snapshot, 'snapshotCanonical':'bound'}, CFG)
        self.assertEqual(result['content'], original)
        self.assertEqual(opener.calls, 1)
        self.assertEqual(result['metadata']['calls'][0]['stage'], 'review-script-state')
        review = result['metadata']['quality']['scriptStateReview']
        self.assertEqual(review['scriptVersionId'], 'version-1')
        self.assertEqual(review['contentSha256'], hashlib.sha256(g._json(original).encode('utf-8')).hexdigest())
        self.assertEqual(result['metadata']['quality']['reviewProof']['contentSha256'], review['contentSha256'])
        for field in ('scriptVersionId', 'scriptReviewContent'):
            invalid = dict(snapshot); invalid.pop(field)
            with self.assertRaises(g.GenerationError):
                g._validate_input('REFERENCE_SCRIPT', {'model':'qwen3-4b:latest', 'snapshot':invalid}, CFG)

if __name__=='__main__': unittest.main()
