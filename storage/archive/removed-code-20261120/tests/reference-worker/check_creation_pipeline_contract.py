"""Replay Python creation/long-review fixtures through actual Java validators.

No server/database/model starts. Simulated model judgments test protocol parity,
dependency corruption, and coverage, not literary or source-fidelity quality.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import patch
from test_generator import g, CFG, POLICY, Opener, params
from test_creation_pipeline import CORE, BLUEPRINT, PLAN, CreationOpener, stage_params
from test_adaptation_trace import signed
from test_source_supplement import run_supplement


def fixtures():
    result = {}
    config = dict(CFG, num_ctx=65536, max_input_chars=24000)
    for stage, content in (('CORE_ELEMENTS', CORE), ('STORY_BLUEPRINT', BLUEPRINT), ('CHAPTER_PLAN', PLAN),
                           ('CHAPTER_DRAFT', '沈青把铜钥匙交给陆宁。陆宁收好铜钥匙。')):
        p = signed(stage_params(stage))
        opener = CreationOpener([json.dumps({'content':content}, ensure_ascii=False)])
        with patch.object(g.urllib.request, 'build_opener', return_value=opener):
            candidate = g.generate(p['snapshot']['type'], p, config)
        result[stage] = {'params':p, 'result':candidate}
    p = stage_params('CORE_ELEMENTS'); s = p['snapshot']
    root = s.pop('rootSummary')
    for key in ('creationPipelineVersion', 'creationStage', 'analysisVersion'): s.pop(key)
    s.update(type='REFERENCE_REDUCE', children=[root], coverageHash=root['coverageHash'])
    p = signed(p)
    with patch.object(g.urllib.request, 'build_opener', return_value=Opener(['{"content":"二手归并分析保持原有说法与不确定性。"}'])):
        result['DERIVED_REDUCE'] = {'params':p, 'result':g.generate('REFERENCE_REDUCE', p, config)}
    p = params(); p['snapshot'].update(mode='CREATION', analysisPurpose='CREATION_CORE', analysisGeneration='creation-core-v1')
    p = signed(p)
    with patch.object(g.urllib.request, 'build_opener', return_value=Opener(['{"content":"FACT：原文记载。"}'])):
        result['READING'] = {'params':p, 'result':g.generate('REFERENCE_SUMMARY',p,config)}
    supplemented,_ = run_supplement()
    supplemented['params'] = signed(supplemented['params'])
    result['SUPPLEMENTED_READING'] = supplemented
    content = ''.join('人物逐一记录第%d个动作。' % i for i in range(254))
    p = signed({'model':CFG['allowed_models'][0], 'snapshot':{
        'type':'REFERENCE_SCRIPT','projectId':'p','referenceId':'r','reviewPolicy':POLICY,
        'episode':{'title':'长剧本'},'novel':{'content':'人物依次记录动作。'},'sourceText':'人物依次记录动作。'}})
    with patch.object(g.urllib.request,'build_opener',return_value=Opener([json.dumps({'content':content},ensure_ascii=False)])):
        result['LONG_SCRIPT'] = {'params':p, 'result':g.generate('REFERENCE_SCRIPT',p,config)}
    return result


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument('--java-home', default=os.environ.get('JAVA_HOME'))
    parser.add_argument('--classes', type=Path, default=root/'backend/target/classes')
    parser.add_argument('--dependency-classpath', type=Path, help='Maven dependency:build-classpath output (includes Spring for the analysis contract)')
    parser.add_argument('--output', type=Path, default=root/'.temp/20261114-creation-pipeline/worker-java-contract')
    args = parser.parse_args()
    if not args.java_home: parser.error('--java-home or JAVA_HOME required (JDK 21)')
    args.output.mkdir(parents=True, exist_ok=True)
    fixture = args.output/'worker-fixtures.json'
    fixture.write_text(json.dumps(fixtures(), ensure_ascii=False, sort_keys=True, indent=2), encoding='utf-8')
    repo = Path.home()/'.m2/repository/com/fasterxml/jackson/core'
    libs = [repo/name/'2.17.2'/(name+'-2.17.2.jar') for name in ('jackson-core','jackson-annotations','jackson-databind')]
    for lib in libs:
        if not lib.exists(): raise RuntimeError('Run backend Maven build first: '+str(lib))
    dependencies = args.dependency_classpath.read_text(encoding='utf-8').strip() if args.dependency_classpath else os.pathsep.join(map(str, libs))
    cp = str(args.classes) + os.pathsep + dependencies; jdk = Path(args.java_home)/'bin'
    suffix = '.exe' if os.name == 'nt' else ''
    subprocess.run([str(jdk/('javac'+suffix)), '-encoding', 'UTF-8', '-cp', cp, '-d', str(args.output/'classes'),
                    str(Path(__file__).with_name('ReferenceCreationPipelineCheck.java'))], check=True)
    subprocess.run([str(jdk/('java'+suffix)), '-cp', str(args.output/'classes')+os.pathsep+cp,
                    'com.pastors.novel.ReferenceCreationPipelineCheck', str(fixture)], check=True)


if __name__ == '__main__': main()
