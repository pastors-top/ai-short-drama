"""Trust-boundary regressions; simulated verdicts are not semantic accuracy evidence."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch
from test_generator import g, CFG, POLICY, Opener, Response, params


def event_params(text='李丢丢转身走开。\n他在桌边坐下，说：“点菜吧。”'):
    p=params(); p['snapshot'].update(eventCoverageVersion=1, mode='ORIGINAL', qualityProtocol=2)
    p['snapshot']['segment'].update(start=0,end=len(text),text=text,sha256=hashlib.sha256(text.encode()).hexdigest())
    return p


class EventOpener(Opener):
    def __init__(self, values, verdict=None):
        super().__init__(values); self.verdict=verdict; self.requests=[]
    def open(self,request,**kwargs):
        if request.full_url.endswith('/api/tags'): return super().open(request,**kwargs)
        body=json.loads(request.data); self.requests.append(body); prompt=body['prompt']
        if prompt.startswith('你是原文关键事件检查员'):
            self.calls+=1; self.prompts.append(prompt)
            units=json.JSONDecoder().raw_decode(prompt.split('\n编号原文：',1)[1])[0]
            value={'events':[{'obligation':'保留最终坐下点菜的选择','sourceUnitIds':[units['targetUnits'][-1]['unitId']]}]}
            return Response(json.dumps(value,ensure_ascii=False))
        if prompt.startswith('你是独立的遗漏与反转检查员'):
            self.calls+=1; self.prompts.append(prompt)
            events=json.loads(prompt.split('\n待核实事件：',1)[1].split('\n待核对正文单元：',1)[0])
            units=json.JSONDecoder().raw_decode(prompt.split('\n待核对正文单元：',1)[1])[0]
            status=self.verdict or ('COVERED' if any('点菜' in x for x in units.values()) else 'MISSING')
            return Response(json.dumps({'checks':[{'eventId':e['id'],'status':status,'paths':list(units) if status=='COVERED' else [],'reason':'必须保留最终选择'} for e in events]},ensure_ascii=False))
        return super().open(request,**kwargs)


def run_fixture(values, verdict=None, p=None):
    opener=EventOpener(values,verdict)
    with patch.object(g.urllib.request,'build_opener',return_value=opener):
        return g.generate('REFERENCE_SUMMARY',p or event_params(),CFG),opener


class EventCoverageTests(unittest.TestCase):
    def test_missing_ending_gets_local_repair_and_new_coverage(self):
        opener=EventOpener(['{"content":"李丢丢走开了。"}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'source event coverage failed') as caught:
                g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],'李丢丢走开了。')
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))
        checklist=next(r for r in opener.requests if r['prompt'].startswith('你是原文关键事件检查员'))
        self.assertEqual(checklist['model'],'reviewer')
        self.assertNotIn('候选字段',checklist['prompt'])
        self.assertEqual(opener.requests[-1]['model'],'reviewer')

    def test_repeated_omission_never_becomes_success(self):
        opener=EventOpener(['{"content":"李丢丢走开了。"}','{"edits":[{"path":"content/0","replacement":"李丢丢转身离去。"}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'source event coverage failed') as caught:
                g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        self.assertEqual(caught.exception.evidence['reviewProof']['status'],'REJECTED')
        self.assertEqual(len(caught.exception.evidence['candidates']),1)
        self.assertEqual(len(caught.exception.evidence['eventCoverage']['history']),1)
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))

    def test_uncertain_source_checklist_does_not_force_story_rewrite(self):
        opener=EventOpener(['{"content":"李丢丢在桌边坐下，表示要点菜。"}'],'UNCERTAIN')
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaisesRegex(g.GenerationError,'manual review') as caught:
                g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))

    def test_review_cannot_omit_duplicate_or_invent_events_or_paths(self):
        events=[{'id':'w0e0','obligation':'结尾'},{'id':'w0e1','obligation':'结果'}]
        valid={'checks':[{'eventId':e['id'],'status':'COVERED','paths':['content/0'],'reason':''} for e in events]}
        g._validate_event_verdict(valid,events,'正文')
        for mutate in (lambda v:v['checks'].pop(), lambda v:v['checks'][1].update(eventId='w0e0'),
                       lambda v:v['checks'][0].update(eventId='fake'), lambda v:v['checks'][0].update(paths=['content/9']),
                       lambda v:v['checks'][0].update(paths=[])):
            value=copy.deepcopy(valid);mutate(value)
            with self.assertRaises(g.GenerationError):g._validate_event_verdict(value,events,'正文')

    def test_windows_cover_every_codepoint_and_keep_boundary_reversal(self):
        text='😀'+('铺垫。\n'*260)+'李丢丢转身走开。\n他在桌边坐下，说：“点菜吧。”'
        p=event_params(text); sources=g._sources(p['snapshot']); windows=g._coverage_windows(sources,p['snapshot'])
        self.assertGreater(len(windows),1)
        self.assertEqual(''.join(text[w['start']:w['end']] for w in windows),text)
        for w in windows:
            self.assertEqual(w['contextBefore']+''.join(u['text'] for u in w['units'])+w['contextAfter'],text[w['contextStart']:w['contextEnd']])
        self.assertIn('点菜吧',''.join(u['text'] for u in windows[-1]['units']))

    def test_summary_context_keeps_target_ownership_and_unicode_offsets(self):
        p=event_params('😀他转身走开。'); s=p['snapshot']['segment']; prefix='前段。\n'; tail='\n他在桌边坐下，说：“点菜吧。”'
        s.update(start=len(prefix),end=len(prefix)+len(s['text']))
        s['context']={'sourceId':'reference','start':0,'end':len(prefix+s['text']+tail),'text':prefix+s['text']+tail}
        windows=g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])
        self.assertEqual(windows[0]['start'],s['start']);self.assertEqual(windows[-1]['end'],s['end'])
        self.assertIn('点菜吧',windows[0]['contextAfter'])
        self.assertNotIn('点菜吧',''.join(u['text'] for u in windows[0]['units']))
        s['context']['text']=s['context']['text'].replace('😀','甲')
        with self.assertRaisesRegex(g.GenerationError,'immutable target'):g._sources(p['snapshot'])

    def test_neighbour_scenes_are_labelled_not_selectable_as_target_evidence(self):
        p=event_params();s=p['snapshot']['segment'];before='别章人物正在打架。\n';after='\n后来另一人在练武。'
        s.update(start=len(before),end=len(before)+len(s['text']))
        s['context']={'sourceId':'reference','start':0,'end':len(before+s['text']+after),'text':before+s['text']+after}
        result,opener=run_fixture(['{"content":"李丢丢在桌边坐下，表示要点菜。"}'],p=p)
        extraction=next(r['prompt'] for r in opener.requests if r['prompt'].startswith('从编号原文'))
        selectable=json.loads(extraction.split('\n',1)[1])
        self.assertNotIn('正在打架',''.join(u['text'] for u in selectable))
        self.assertIn('正在打架',extraction)
        planner=next(r['prompt'] for r in opener.requests if r['prompt'].startswith('你是原文关键事件检查员'))
        self.assertNotIn('正在打架',planner)
        self.assertNotIn('另一人在练武',planner)
        generated=next(r['prompt'] for r in opener.requests if r['prompt'].startswith('你是中文小说及短剧助手'))
        self.assertNotIn('保留最终坐下点菜的选择',generated)
        source=json.loads(generated.split('\n固定输入：',1)[1].split('\n原文证据：',1)[0])['primarySources']
        self.assertEqual([x['role'] for x in source],['target'])
        self.assertEqual(source[0]['text'],s['text'])
        self.assertNotIn('正在打架',generated);self.assertNotIn('另一人在练武',generated)
        forward_review=next(r['prompt'] for r in opener.requests if r['prompt'].startswith('你是独立复核步骤'))
        self.assertIn('正在打架',forward_review);self.assertIn('另一人在练武',forward_review)

    def test_mid_paragraph_boundary_cannot_leak_neighbour_into_evidence(self):
        p=event_params('李丢丢坐下点菜。');s=p['snapshot']['segment'];before='邻段人物在打架。';after='邻段人物去练武。'
        s.update(start=len(before),end=len(before)+len(s['text']))
        s['context']={'sourceId':'reference','start':0,'end':len(before+s['text']+after),'text':before+s['text']+after}
        result,opener=run_fixture(['{"content":"李丢丢坐下点菜。"}'],p=p)
        for record in result['metadata']['quality']['evidence']:
            self.assertGreaterEqual(record['start'],s['start']);self.assertLessEqual(record['end'],s['end'])
        writer=next(r['prompt'] for r in opener.requests if r['prompt'].startswith('你是中文小说及短剧助手'))
        self.assertNotIn('邻段人物',writer)

    def test_unverified_extraction_claim_never_enters_writer_or_repair(self):
        class PoisonedExtraction(EventOpener):
            def open(self,request,**kwargs):
                if request.data and json.loads(request.data)['prompt'].startswith('从编号原文'):
                    body=json.loads(request.data); self.requests.append(body)
                    units=json.loads(body['prompt'].split('\n',1)[1])
                    return Response(json.dumps({'evidence':[{'sourceUnitId':units[0]['unitId'],'kind':'FACT','speaker':'','claim':'虚构三屉小笼包赚一百制钱'}]}))
                return super().open(request,**kwargs)
        opener=PoisonedExtraction(['{"content":"李丢丢走开了。"}','{"edits":[{"path":"content/0","replacement":"李丢丢坐下点菜。"}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaises(g.GenerationError) as caught:
                g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        writers=[r['prompt'] for r in opener.requests if r['prompt'].startswith('你是中文小说及短剧助手') or '本次只修复具体句段' in r['prompt']]
        self.assertEqual(len(writers),1)
        for prompt in writers:
            self.assertNotIn('虚构三屉',prompt);self.assertNotIn('fallibleExtractionHints',prompt)
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],'李丢丢走开了。')

    def test_checklist_needs_exact_target_anchor_not_only_neighbours(self):
        p=event_params('甲走开。');s=p['snapshot']['segment']
        s['context']={'sourceId':'reference','start':0,'end':9,'text':'甲走开。\n乙回来。'}
        w=g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])[0]
        w['units'].append({'unitId':'s1','sourceId':'reference','start':5,'text':'乙回来。','inTarget':False})
        with self.assertRaisesRegex(g.GenerationError,'without target'):
            g._event_checklist({'events':[{'obligation':'乙回来','sourceUnitIds':['s1']}]},w)
        with self.assertRaisesRegex(g.GenerationError,'anchors'):
            g._event_checklist({'events':[{'obligation':'甲走开','sourceUnitIds':['invented']}]},w)

    def test_extraction_context_does_not_change_selectable_unit_or_offset(self):
        units=g._source_units([{'sourceId':'r','start':7,'text':'甲转身走开。\n他在桌边坐下。\n“点菜吧。”\n他说。'}])
        view=g._extraction_view([{'unitId':units[1]['unitId'],'text':units[1]['text']}],units)
        self.assertIn('点菜吧',json.dumps(view,ensure_ascii=False))
        self.assertEqual([x['unitId'] for x in view],['s1'])
        ledger=g._extract_evidence({'evidence':[{'sourceUnitId':'s1','kind':'FACT','speaker':'','claim':'坐下'}]},[units[1]])
        self.assertEqual(ledger[0]['quote'],'他在桌边坐下。\n')

    def test_persisted_legacy_task_must_be_recreated(self):
        p=params();p['snapshotCanonical']=g._json(p['snapshot'])
        with self.assertRaisesRegex(g.GenerationError,'event coverage v1'):g._validate_input('REFERENCE_SUMMARY',p,CFG)

    def test_event_budget_never_silently_drops_tail(self):
        p=event_params('文'*8001)
        with self.assertRaisesRegex(g.GenerationError,'eight windows'):g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])

    def test_blank_window_is_not_forced_to_invent_an_event(self):
        p=event_params('😀开场。\n'+' '*2500+'\n结尾。')
        windows=g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])
        self.assertTrue(any(w['targetBlank'] for w in windows))
        for w in windows:
            self.assertEqual(w['targetBlank'],not p['snapshot']['segment']['text'][w['start']:w['end']].strip())

    def test_creation_does_not_require_reference_events(self):
        self.assertFalse(g._needs_event_coverage({'type':'REFERENCE_SCRIPT','mode':'CREATION'}))
        self.assertFalse(g._needs_event_coverage({'type':'REFERENCE_NOVEL_GENERATE','mode':'CREATION','creativeDraft':True}))

    def test_retrieval_samples_cannot_pass_as_whole_selected_scene(self):
        p=event_params();snap=p['snapshot'];snap.update(type='REFERENCE_SCRIPT',episode={},novel={'content':'正文'})
        complete={'sourceId':'reference','start':0,'text':'开始。结局。'}
        snap['qualitySources']=[complete]
        snap['retrievalContext']={'version':1,'provenance':{'referenceId':'reference','omittedCodePoints':3},'sources':[dict(complete,end=6)]}
        with self.assertRaisesRegex(g.GenerationError,'complete selected'):g._sources(snap)
        snap['retrievalContext']['provenance']['omittedCodePoints']=0
        snap['retrievalContext']['sources']=[{'sourceId':'reference','start':0,'end':3,'text':'开始。'}]
        with self.assertRaisesRegex(g.GenerationError,'complete selected ranges'):g._sources(snap)

    def test_literal_checklist_placeholder_is_not_an_event(self):
        p=event_params();w=g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])[0]
        with self.assertRaisesRegex(g.GenerationError,'placeholder'):
            g._event_checklist({'events':[{'obligation':'必须保留的事件关系','sourceUnitIds':['s0']}]},w)
        schema=g._event_checklist_schema(w)
        self.assertEqual(schema['properties']['events']['items']['properties']['sourceUnitIds']['items']['enum'],
                         [u['unitId'] for u in w['units'] if u['inTarget']])

    def test_invalid_negative_record_repairs_review_not_correct_candidate(self):
        class LabelOnly(EventOpener):
            invalid=True
            def open(self,request,**kwargs):
                if request.data and json.loads(request.data)['prompt'].startswith('你是独立的遗漏与反转检查员') and self.invalid:
                    self.invalid=False
                    return Response(json.dumps({'checks':[{'eventId':'w0e0','status':'MISSING','paths':['content/0'],'reason':'MISSING'}]}))
                return super().open(request,**kwargs)
        candidate='李丢丢在桌边坐下，表示要点菜。'
        with patch.object(g.urllib.request,'build_opener',return_value=LabelOnly([json.dumps({'content':candidate})])):
            result=g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        self.assertEqual(result['content'],candidate)
        self.assertEqual(result['metadata']['repairAttempts'],0)
        self.assertEqual(result['metadata']['reviewRepairAttempts'],1)
        self.assertTrue(result['metadata']['quality']['eventCoverage']['history'][1]['formatRepair'])

    def test_checklist_protocol_repair_is_bounded_and_precedes_generation(self):
        class DuplicateAnchor(EventOpener):
            invalid=True
            def open(self,request,**kwargs):
                if request.data and json.loads(request.data)['prompt'].startswith('你是原文关键事件检查员') and self.invalid:
                    self.invalid=False
                    return Response(json.dumps({'events':[{'obligation':'李丢丢最终坐下点菜','sourceUnitIds':['s1','s1']}]}))
                return super().open(request,**kwargs)
        with patch.object(g.urllib.request,'build_opener',return_value=DuplicateAnchor(['{"content":"李丢丢坐下点菜。"}'])):
            result=g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        history=result['metadata']['quality']['eventCoverage']['sourceReviews']
        self.assertEqual(len(history),2);self.assertTrue(history[1]['formatRepair'])
        stages=[c['stage'] for c in result['metadata']['calls']]
        self.assertLess(stages.index('review-source-events-format-repair'),stages.index('generate'))

    def test_ending_is_mandatory_even_when_model_selects_only_opening(self):
        class OpeningOnly(EventOpener):
            def open(self,request,**kwargs):
                if request.data and json.loads(request.data)['prompt'].startswith('你是原文关键事件检查员'):
                    return Response(json.dumps({'events':[{'obligation':'李丢丢转身走开','sourceUnitIds':['s0']}]}))
                return super().open(request,**kwargs)
        with patch.object(g.urllib.request,'build_opener',return_value=OpeningOnly(['{"content":"李丢丢最终坐下点菜。"}'])):
            result=g.generate('REFERENCE_SUMMARY',event_params(),CFG)
        coverage=result['metadata']['quality']['eventCoverage'];events=coverage['windows'][0]['events']
        self.assertNotIn('点菜',events[0]['anchors'][0]['quote'])
        self.assertEqual(events[-1]['origin'],'window-ending')
        self.assertIn('点菜吧',events[-1]['anchors'][0]['quote'])
        self.assertEqual({c['eventId'] for c in coverage['checks']},{e['id'] for e in events})
        omitted={'checks':coverage['checks'][:-1]}
        with self.assertRaisesRegex(g.GenerationError,'omitted source events'):
            g._validate_event_verdict(omitted,events,result['content'])

    def test_ending_quote_retains_exact_unicode_and_blank_lines(self):
        text='😀开始。\n'+('文'*800)+'\n\n选择：“点菜吧。”\n'
        p=event_params(text);w=g._coverage_windows(g._sources(p['snapshot']),p['snapshot'])[0]
        anchor=g._closing_event(w,0)['anchors'][0]
        self.assertEqual(anchor['end'],len(text))
        self.assertEqual(anchor['quote'],text[anchor['start']:anchor['end']])
        self.assertIn('\n\n选择',anchor['quote'])

    def test_all_failed_windows_are_collected_before_single_content_repair(self):
        p=event_params('甲等待。'*150+'\n'+'乙行动。'*150+'\n点菜吧。')
        opener=EventOpener(['{"content":"遗漏内容。"}','{"edits":[{"path":"content/0","replacement":"最后点菜。"}]}'])
        with patch.object(g.urllib.request,'build_opener',return_value=opener):
            with self.assertRaises(g.GenerationError) as caught:
                g.generate('REFERENCE_SUMMARY',p,dict(CFG,num_ctx=32768))
        coverage=caught.exception.evidence['eventCoverage']
        first=[r['windowId'] for r in coverage['history'] if r['attempt']==0]
        self.assertEqual(first,[w['id'] for w in coverage['windows']])
        self.assertGreater(len(first),1)
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'],'遗漏内容。')


if __name__=='__main__':unittest.main()
