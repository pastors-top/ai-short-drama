"""Compile/run the Java gate against a Python worker fixture. No database or service."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from test_event_coverage import event_params, run_fixture


def main():
    root=Path(__file__).resolve().parents[2]
    parser=argparse.ArgumentParser()
    parser.add_argument('--java-home',default=os.environ.get('JAVA_HOME'))
    parser.add_argument('--classes',type=Path,default=root/'backend/target/classes')
    parser.add_argument('--output',type=Path,default=root/'.temp/reference-event-contract')
    args=parser.parse_args()
    if not args.java_home:parser.error('--java-home or JAVA_HOME required (JDK 21)')
    args.output.mkdir(parents=True,exist_ok=True)
    p=event_params();result,_=run_fixture(['{"content":"李丢丢在桌边坐下，表示要点菜。"}'],p=p)
    fixture=args.output/'worker-fixture.json'
    fixture.write_text(json.dumps({'params':p,'result':result},ensure_ascii=False,indent=2),encoding='utf-8')
    # Spring Boot 3.3.5's pinned Jackson runtime, already resolved by the backend build.
    repo=Path.home()/'.m2/repository/com/fasterxml/jackson/core'
    libs=[repo/name/'2.17.2'/(name+'-2.17.2.jar') for name in ('jackson-core','jackson-annotations','jackson-databind')]
    for lib in libs:
        if not lib.exists():raise RuntimeError('Run the backend Maven build first: '+str(lib))
    cp=os.pathsep.join(map(str,[args.classes,*libs]));jdk=Path(args.java_home)/'bin'
    suffix='.exe' if os.name=='nt' else ''
    subprocess.run([str(jdk/('javac'+suffix)),'-encoding','UTF-8','-cp',cp,'-d',str(args.output/'classes'),str(Path(__file__).with_name('ReferenceEventCoverageCheck.java'))],check=True)
    subprocess.run([str(jdk/('java'+suffix)),'-cp',str(args.output/'classes')+os.pathsep+cp,'com.pastors.novel.ReferenceEventCoverageCheck',str(fixture)],check=True)


if __name__=='__main__':main()
