"""Run the independent Java replay gate against pinned Python worker results."""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess
from test_adaptation_trace import summary_fixture, object_fixture, creative_fixture, signed, trace
from test_event_coverage import event_params
from test_generator import g, CFG


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument('--java-home', default=os.environ.get('JAVA_HOME'))
    parser.add_argument('--classes', type=Path, default=root/'backend/target/classes')
    parser.add_argument('--output', type=Path, default=root/'.temp/reference-adaptation-trace-contract')
    args = parser.parse_args()
    if not args.java_home: parser.error('--java-home or JAVA_HOME required (JDK 21)')
    args.output.mkdir(parents=True, exist_ok=True)
    summary, _ = summary_fixture()
    crlf, _ = summary_fixture('场景一：\r\n李丢丢😀坐下，表示要点菜。\r\n\r\n尾声。')
    p = signed(event_params(' \n\t'))
    whitespace = {'params': p, 'result': g.generate('REFERENCE_SUMMARY', p, CFG)}
    multi = copy.deepcopy(summary); q = multi['result']['metadata']['quality']
    q['review']['claims'].append(copy.deepcopy(q['review']['claims'][0]))
    q['adaptationTrace'] = trace.build(multi['params']['snapshot'], multi['result']['content'], q, g._units(multi['result']['content']))
    values = [None, {'one': 1}, {'one': 1.0}, {'zero': -0.0}, {'n': 1e23}, {'n': 0.1}, {'n': 1e-300},
              {'n': 1.7976931348623157e308}, {'\U00010000': 1, '\ue000': 2, '中😀': '\u0001\u001f\b\f\n\r\t\\"'},
              [1, True, False, None, 2**80, '😀']]
    fixtures = {'summary': summary, 'object': object_fixture(), 'creative': creative_fixture(), 'crlf': crlf,
                'whitespace': whitespace, 'multi': multi,
                'canonicalVectors': [{'value': value, 'sha256': trace.digest(value)} for value in values]}
    fixture = args.output/'worker-fixtures.json'
    # Mimic transport/JSONB key reordering, not just in-memory Python insertion order.
    fixture.write_text(json.dumps(fixtures, ensure_ascii=False, sort_keys=True, indent=2), encoding='utf-8')
    repo = Path.home()/'.m2/repository/com/fasterxml/jackson/core'
    libs = [repo/name/'2.17.2'/(name+'-2.17.2.jar') for name in ('jackson-core', 'jackson-annotations', 'jackson-databind')]
    for lib in libs:
        if not lib.exists(): raise RuntimeError('Run the backend Maven build first: '+str(lib))
    cp = os.pathsep.join(map(str, [args.classes, *libs])); jdk = Path(args.java_home)/'bin'
    suffix = '.exe' if os.name == 'nt' else ''
    subprocess.run([str(jdk/('javac'+suffix)), '-encoding', 'UTF-8', '-cp', cp, '-d', str(args.output/'classes'),
                    str(Path(__file__).with_name('ReferenceAdaptationTraceCheck.java'))], check=True)
    subprocess.run([str(jdk/('java'+suffix)), '-cp', str(args.output/'classes')+os.pathsep+cp,
                    'com.pastors.novel.ReferenceAdaptationTraceCheck', str(fixture)], check=True)


if __name__ == '__main__': main()
