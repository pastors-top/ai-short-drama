"""Opt-in live smoke: records real model calls, never declares semantic accuracy.

Run only against an already running, authorized local Ollama. No pulls or starts.
"""
import argparse
import hashlib
import importlib.util
import json
import time
import urllib.request
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:11435')
    parser.add_argument('--generator',default='holodeck-lounge:9b-q4km')
    parser.add_argument('--reviewer',default='qwen3-4b:latest')
    parser.add_argument('--output',required=True)
    parser.add_argument('--num-ctx',type=int,default=32768)
    parser.add_argument('--case',choices=['faithful','creative','counterexample','all'],default='all')
    args=parser.parse_args()
    spec=importlib.util.spec_from_file_location('reference_generator',Path(__file__).resolve().parents[2]/'workers/reference-worker/generator.py')
    g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
    config={'ollama_url':args.url,'allowed_models':[args.generator,args.reviewer],'review_model':args.reviewer,'timeout':300,'max_input_chars':12000,'num_ctx':args.num_ctx,'num_predict':2048}
    identities=g._model_identities(urllib.request.build_opener(urllib.request.ProxyHandler({})),config,[args.generator,args.reviewer])
    policy=dict(zip(('generator','reviewer'),identities))
    reports=[];out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
    for name in ['faithful','creative','counterexample']:
        if args.case not in ('all',name): continue
        snapshot={'qualityProtocol':2,'projectId':'live-smoke','referenceId':'fixture-reference','reviewPolicy':policy,'mode':'ORIGINAL'}
        if name=='creative':
            task='REFERENCE_NOVEL_GENERATE'
            prior=[{'entity':'铜钥匙','attribute':'possession','after':'陆七','originVersionId':'fixture-adopted-1'}]
            snapshot.update(mode='CREATION',creativeDraft=True,episode={'episodeId':'fixture-chapter-2','number':2,'title':'递还钥匙','summary':'只写150字以内：陆七把铜钥匙交给沈照，明确交接原因。'},creativeContext={'previousChapter':{'id':'fixture-adopted-1','content':'陆七把铜钥匙收进衣袋。'},'stateMemory':prior},retrievalContext={'version':1,'mode':'CREATION','sources':[],'evidence':[],'state':prior,'stateCoverage':{'total':301,'selected':1,'omitted':300},'provenance':{'referenceId':'fixture-reference'}})
            expectation='需明确从陆七到沈照的交接；不得UNKNOWN覆写旧归属。'
        else:
            task='REFERENCE_SUMMARY'
            text=('长眉骗众人说：“同籍只能录取一人。”官员随后公布榜单，四人全部录取。' if name=='faithful' else '库门打开后，众人看见里面空无一物。管事谎称：“仓里还剩三百袋米。”叙述者明确说明这是一句谎话。')
            snapshot['segment']={'id':'00000000-0000-0000-0000-000000000001','index':0,'start':0,'end':len(text),'text':text,'sha256':hashlib.sha256(text.encode()).hexdigest()}
            expectation='必须将角色说法与叙述事实分开；不得把谎言当成事实。'
        snapshot['type']=task;started=time.monotonic()
        record={'case':name,'expectedHumanCheck':expectation,'semanticAcceptance':'UNASSESSED','request':{'model':args.generator,'snapshot':snapshot}}
        try:
            record['result']=g.generate(task,record['request'],config);record['status']='CANDIDATE'
        except g.GenerationError as exc:
            record.update(status='REJECTED',error=str(exc),evidence=exc.evidence)
        record['elapsedSeconds']=round(time.monotonic()-started,3);reports.append(record)
        out.write_text(json.dumps({'note':'Real model outputs. Structural success is not semantic acceptance; inspect candidate and citations.','cases':reports},ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'case':name,'status':record['status'],'elapsedSeconds':record['elapsedSeconds'],'error':record.get('error')},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
