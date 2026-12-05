"""Deterministic trust-boundary tests; these do not measure model accuracy."""
import copy
import hashlib
import json
import threading
import uuid
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from test_generator import g, CFG, POLICY, Opener, Response, params
from test_quality import review


class IndependentReviewTests(unittest.TestCase):
    def test_missing_reviewer_and_legacy_policy_fail_closed(self):
        for cfg, p, message in ((dict(CFG,review_model=''),params(),'explicitly'),
                                (CFG,params(),'pinned reviewPolicy')):
            if message.startswith('pinned'): p['snapshot'].pop('reviewPolicy')
            with self.assertRaisesRegex(g.GenerationError,message) as caught:
                g.generate('REFERENCE_SUMMARY',p,cfg)
            self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')

    def test_alias_same_digest_is_rejected_over_real_http(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'models':[{'name':'qwen3-4b:latest','digest':'a'*64},{'name':'reviewer','digest':'a'*64}]}).encode())
            def do_POST(self): raise AssertionError('same-weight aliases must never generate')
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with self.assertRaisesRegex(g.GenerationError,'different model digests') as caught:
                g.generate('REFERENCE_SUMMARY',params(),dict(CFG,ollama_url=f'http://127.0.0.1:{server.server_port}'))
            self.assertEqual(caught.exception.evidence['calls'],[])
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_identity_change_after_generation_retains_failure(self):
        class Drift(Opener):
            tags=0
            def open(self,request,**kwargs):
                if request.full_url.endswith('/api/tags'):
                    self.tags+=1
                    if self.tags>=5:
                        class Changed(Response):
                            def read(self,n):
                                return json.dumps({'models':[dict(v,digest='c'*64) if v['name']=='reviewer' else v for v in POLICY.values()]}).encode()
                        return Changed('')
                return super().open(request,**kwargs)
        opener=Drift(['{"content":"摘要"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'identity drift') as caught:
                g.generate('REFERENCE_SUMMARY',params(),CFG)
        self.assertEqual(opener.calls,2)
        self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')

    def test_retrieved_old_source_and_state_reach_generation_and_review(self):
        p=params();s=p['snapshot'];s['mode']='ADAPT'
        text='旧章记载，仓库已空。'
        s['segment'].update(start=900,end=900+len(text),text=text,sha256=hashlib.sha256(text.encode()).hexdigest())
        s['retrievalContext']={'version':1,'mode':'ADAPT','query':'仓库','sources':[{'sourceId':'reference','start':900,'end':900+len(text),'text':text}],
            'evidence':[],'state':[{'entity':'仓库','attribute':'condition','after':'空','originVersionId':'old-v1'}],
            'provenance':{'referenceId':'reference','textSha256':'d'*64},'stateCoverage':{'total':201,'selected':1,'omitted':200}}
        opener=Opener(['{"content":"仓库已空"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_SUMMARY',p,CFG)
        self.assertTrue(all(text in prompt for prompt in opener.prompts))
        self.assertIn('old-v1',opener.prompts[-1])
        self.assertEqual(result['metadata']['quality']['stateCoverage']['total'],201)
        self.assertEqual(result['metadata']['quality']['evidence'][0]['start'],900)

    def test_retrieval_mode_and_reference_isolation(self):
        for mode,ref in [('CREATIVE','reference'),('ADAPT','other-reference')]:
            p=params();p['snapshot']['mode']='ADAPT'
            p['snapshot']['retrievalContext']={'version':1,'mode':mode,'sources':[],'provenance':{'referenceId':ref}}
            with patch.object(g.urllib.request,'build_opener',return_value=Opener([])):
                with self.assertRaisesRegex(g.GenerationError,'mismatch'):
                    g.generate('REFERENCE_SUMMARY',p,CFG)

    def test_201_loaded_states_have_no_silent_cutoff_and_unknown_fails(self):
        prior=[{'entity':f'物品{i}','attribute':'possession','after':'甲','originVersionId':'v1'} for i in range(201)]
        content='物品200还在甲手中。';r=review(content,creative=True)
        r['states']=[{'entity':'物品200','attribute':'possession','before':'甲','after':'甲','quote':content,'causeQuote':''}]
        self.assertEqual(len(g._validate_review(r,content,[],True,prior)),201)
        r['states'][0]['before']='UNKNOWN'
        with self.assertRaisesRegex(g.GenerationError,'chain mismatch'):g._validate_review(r,content,[],True,prior)

    def test_statement_cannot_update_objective_possession(self):
        content='骗子声称钥匙在他手中。'
        ledger=g._evidence([{'kind':'STATEMENT','claim':'钥匙在手','speaker':'骗子','sourceId':'r','quote':content}], [{'sourceId':'r','start':0,'text':content}])
        r=review(content,ledger);r['claims'][0].update(kind='STATEMENT',speaker='骗子')
        r['states']=[{'entity':'钥匙','attribute':'possession','before':'UNKNOWN','after':'骗子','quote':content,'causeQuote':''}]
        with self.assertRaisesRegex(g.GenerationError,'objective state'):g._validate_review(r,content,ledger,False,[])

    def test_speaker_elsewhere_cannot_launder_unattributed_fact(self):
        source='张三说：“宝珠已交给李四。”'
        ledger=g._evidence([{'kind':'STATEMENT','claim':'宝珠交给李四','speaker':'张三','sourceId':'r','quote':source}],[{'sourceId':'r','start':0,'text':source}])
        for content in ('张三走进屋。宝珠已交给李四。','张三走进屋，李四说宝珠已交给李四。'):
            r=review(content,ledger)
            for claim in r['claims']:claim.update(kind='STATEMENT',speaker='张三')
            with self.assertRaisesRegex(g.GenerationError,'speaker attribution'):g._validate_review(r,content,ledger,False,[])
        content='张三低声说宝珠已交给李四。';r=review(content,ledger);r['claims'][0].update(kind='STATEMENT',speaker='张三')
        g._validate_review(r,content,ledger,False,[])

    def test_live_creative_counterexample_cannot_reverse_state_chronology(self):
        # Captured real dual-model output, 2026-11-13 live-semantic-final.json.
        content='陆七将铜钥匙递到沈照掌心，指尖微凉。沈照没接，只抬眼扫了他一下。陆七道：“王掌柜死了，钥匙归他。我若不交，便成了同谋。”沈照指尖一勾，钥匙落入掌心，他低声道：“你不怕我拿了就消失？”陆七笑了笑：“正该如此。”沈照转身，背影沉进巷口。陆七站在原地，听着那脚步声渐渐远去，风一吹，袖口铜扣轻响。'
        raw={'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
            'claims':[{'path':path,'status':'PASS'} for path in g._units(content)],'states':[
                {'entity':'铜钥匙','attribute':'possession','before':'陆七','after':'沈照','unitId':'content/2','causeUnitId':'content/2'},
                {'entity':'铜钥匙','attribute':'knowledge','before':'陆七','after':'沈照','unitId':'content/4','causeUnitId':'content/4'},
                {'entity':'铜钥匙','attribute':'possession','before':'沈照','after':'陆七','unitId':'content/0','causeUnitId':'content/0'}]}
        with self.assertRaisesRegex(g.GenerationError,'chronology.*stateIndex=2'):g._resolve_review(raw,content,True)
        raw['states']=raw['states'][:1]
        normalized=g._resolve_review(raw,content,True)
        prior=[{'entity':'铜钥匙','attribute':'possession','after':'陆七','originVersionId':'v1'}]
        with self.assertRaisesRegex(g.GenerationError,'physical state cannot use dialogue'):g._validate_review(normalized,content,[],True,prior)
        for plain in ('陆七声称钥匙归沈照。','陆七说钥匙已交给沈照。'):
            record=review(plain,creative=True)
            record['states']=[{'entity':'铜钥匙','attribute':'possession','before':'陆七','after':'沈照','quote':plain,'causeQuote':plain}]
            with self.assertRaisesRegex(g.GenerationError,'physical state cannot use dialogue'):g._validate_review(record,plain,[],True,prior)

    def test_state_cause_cannot_come_after_result_and_quotes_are_unambiguous(self):
        content='甲把钥匙交给乙。乙收好钥匙。'
        raw={'states':[{'entity':'钥匙','attribute':'possession','before':'甲','after':'乙','unitId':'content/0','causeUnitId':'content/1'}]}
        with self.assertRaisesRegex(g.GenerationError,'cause follows'):g._resolve_review(raw,content)
        repeated='甲握着钥匙。甲握着钥匙。';r=review(repeated,creative=True)
        r['states']=[{'entity':'钥匙','attribute':'possession','before':'甲','after':'甲','quote':'甲握着钥匙。','causeQuote':''}]
        with self.assertRaisesRegex(g.GenerationError,'exactly one'):g._validate_review(r,repeated,[],True,[])

    def test_repeated_bad_state_review_preserves_candidate_and_never_passes(self):
        content='甲把钥匙交给乙。乙又把钥匙还给甲。'
        class BadState(Opener):
            def open(self,request,**kwargs):
                if request.data and '\n候选字段：' in json.loads(request.data)['prompt']:
                    self.calls+=1;prompt=json.loads(request.data)['prompt'];self.prompts.append(prompt)
                    value={'checks':dict.fromkeys(('facts','attribution','continuity','plan'),'PASS'),'findings':[],
                        'claims':[{'path':path,'status':'PASS'} for path in g._units(content)],'states':[
                            {'entity':'钥匙','attribute':'possession','before':'UNKNOWN','after':'甲','unitId':'content/1','causeUnitId':''},
                            {'entity':'钥匙','attribute':'possession','before':'甲','after':'乙','unitId':'content/0','causeUnitId':'content/0'}]}
                    return Response(json.dumps(value,ensure_ascii=False))
                return super().open(request,**kwargs)
        p=params();p['snapshot'].update(type='REFERENCE_NOVEL_GENERATE',creativeDraft=True,episode={'number':1,'title':'交接','summary':'交接钥匙'})
        opener=BadState([json.dumps({'content':content},ensure_ascii=False)])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'chronology') as caught:g.generate('REFERENCE_NOVEL_GENERATE',p,CFG)
        self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],content)
        self.assertEqual([c['stage'] for c in caught.exception.evidence['calls']],['generate','review','review-format-repair'])
        self.assertIn('stateIndex=1',opener.prompts[-1])

    def test_review_record_error_identifies_specific_claim_and_evidence_kind(self):
        content='库内空无一物。';source='管事声称库里有米。'
        ledger=g._evidence([{'kind':'STATEMENT','claim':'有米','speaker':'管事','sourceId':'r','quote':source}],[{'sourceId':'r','start':0,'text':source}])
        r=review(content,ledger)
        with self.assertRaisesRegex(g.GenerationError,'reviewRecord=') as caught:g._validate_review(r,content,ledger,False,[])
        self.assertIn('"path":"content/0"',str(caught.exception));self.assertIn('"kind":"STATEMENT"',str(caught.exception))

    def test_hierarchical_overview_of_512_leaf_facts_is_bounded_and_explicit(self):
        leaves=[]
        for i in range(512):
            source=f'第{i}个地点记载了第{i}件独特事件。'
            evidence=g._evidence([{'kind':'FACT','claim':f'独特事件{i}','speaker':'','sourceId':'r','quote':source}], [{'sourceId':'r','start':i*100,'text':source}])
            leaves.append({'id':str(uuid.UUID(int=i+1)),'content':source,'coverage':[str(uuid.UUID(int=i+1))],'evidence':evidence,'evidenceOmitted':0})
        original_ids={item['evidence'][0]['id'] for item in leaves}
        nodes=leaves
        while len(nodes)>1:
            next_nodes=[]
            for i in range(0,len(nodes),8):
                children=nodes[i:i+8];coverage=[cid for child in children for cid in child['coverage']]
                snapshot={'type':'REFERENCE_REDUCE','projectId':'p','referenceId':'r','qualityProtocol':2,'reviewPolicy':POLICY,'children':children,'coverageHash':hashlib.sha256(','.join(coverage).encode()).hexdigest()}
                opener=Opener(['{"content":"有来源的归并概览"}'])
                with patch.object(g.urllib.request,'build_opener',return_value=opener):
                    result=g.generate('REFERENCE_REDUCE',{'model':CFG['allowed_models'][0],'snapshot':snapshot},CFG)
                quality=result['metadata']['quality'];self.assertLessEqual(len(quality['evidence']),24)
                self.assertEqual(quality['evidenceSelection']['scope'],'overview-not-exhaustive')
                self.assertTrue(all(item['id'] in original_ids for item in quality['evidence']))
                self.assertTrue(all(call['promptBytes']+call['schemaBytes']+2048+1024<=16384 for call in result['metadata']['calls']))
                next_nodes.append({'id':str(uuid.uuid4()),'coverage':coverage,'content':result['content'],'evidence':quality['evidence'],'evidenceOmitted':quality['evidenceOmitted'],'evidenceSelection':quality['evidenceSelection']})
            nodes=next_nodes
        root=nodes[0]
        self.assertEqual(len(root['coverage']),512)
        self.assertEqual(len(root['evidence'])+root['evidenceOmitted'],512)
        self.assertGreater(root['evidenceOmitted'],0)
        self.assertEqual(len(original_ids),512)  # all leaf records remain available outside the overview

    def test_backend_and_worker_overview_omissions_are_counted_once(self):
        source='原文事实。';ledger=g._evidence([{'kind':'FACT','claim':'事实','speaker':'','sourceId':'r','quote':source}],[{'sourceId':'r','start':0,'text':source}])
        cid=str(uuid.UUID(int=1));snapshot={'type':'REFERENCE_REDUCE','projectId':'p','referenceId':'r','reviewPolicy':POLICY,'children':[{'id':cid,'coverage':[cid],'content':'概览','evidence':ledger,'evidenceOmitted':40}],
            'coverageHash':hashlib.sha256(cid.encode()).hexdigest(),'evidenceSelection':{'available':10,'selected':1,'omitted':9,'inheritedOmitted':40}}
        with patch.object(g.urllib.request,'build_opener',return_value=Opener(['{"content":"概览"}'])):
            result=g.generate('REFERENCE_REDUCE',{'model':CFG['allowed_models'][0],'snapshot':snapshot},CFG)
        self.assertEqual(result['metadata']['quality']['evidenceOmitted'],49)

    def test_no_evidence_selection_truncation(self):
        records=[{'id':str(i),'quote':'长'*500} for i in range(100)]
        selected,omitted=g._select_evidence([records])
        self.assertEqual(selected,records);self.assertEqual(omitted,0)

    def test_localized_edit_preserves_all_untouched_bytes(self):
        content='第一句。\n\n  第二句。\r\n第三句。'
        result=g._apply_edits(content,{'edits':[{'path':'content/1','replacement':'改正第二句。'}]})
        self.assertEqual(result['content'],'第一句。\n\n改正第二句。\r\n第三句。')
        with self.assertRaisesRegex(g.GenerationError,'invalid localized'):
            g._apply_edits(content,{'edits':[{'path':'content/90','replacement':'越界'}]})

    def test_duplicate_units_are_located_and_repair_reaudited(self):
        repeated='这一段描述一把钥匙从甲手中传到乙手中，乙仔细检查钥匙并决定把钥匙锁进身旁的木盒'
        content=repeated+'。'+repeated+'。'
        opener=Opener([json.dumps({'content':content},ensure_ascii=False),'{"edits":[{"path":"content/1","replacement":""}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            result=g.generate('REFERENCE_SUMMARY',params(),CFG)
        quality=result['metadata']['quality']
        self.assertEqual(result['content'],repeated+'。')
        self.assertEqual(quality['reviewProof']['contentSha256'],hashlib.sha256(g._json(result['content']).encode()).hexdigest())
        self.assertEqual(len(quality['candidateHistory']),2)
        self.assertEqual(result['metadata']['calls'][-1]['stage'],'review-repair')
        self.assertEqual(g._duplicates(content)[0]['path'],'content/1')

    def test_budget_failure_never_returns_review_success(self):
        p=params();p['snapshot']['extra']='不可截断的事实'*5000
        with patch.object(g.urllib.request,'build_opener',return_value=Opener([])):
            with self.assertRaisesRegex(g.GenerationError,'budget') as caught:g.generate('REFERENCE_SUMMARY',p,CFG)
        self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')

if __name__=='__main__':unittest.main()
