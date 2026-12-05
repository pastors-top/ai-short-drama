"""Run isolated Java/JDBC protocol checks; never uses production credentials or model acceptance."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('--jdbc-url', default='jdbc:postgresql://127.0.0.1:15439/creation_contract')
parser.add_argument('--java-home', default=os.environ.get('JAVA_HOME'))
parser.add_argument('--classes', type=Path, default=root/'.temp/20261114-creation-pipeline/backend-build/classes')
parser.add_argument('--classpath-file', type=Path, default=root/'.temp/20261114-creation-pipeline/classpath.txt')
parser.add_argument('--output', type=Path, default=root/'.temp/20261114-creation-pipeline/service-check')
args = parser.parse_args()
if not args.java_home:
    parser.error('--java-home or JAVA_HOME required')
if not args.jdbc_url.startswith('jdbc:postgresql://127.0.0.1:15439/creation_contract'):
    parser.error('This check only targets the explicitly isolated creation_contract database')
args.output.mkdir(parents=True, exist_ok=True)
cp = str(args.classes) + os.pathsep + args.classpath_file.read_text(encoding='utf-8').strip()
jdk = Path(args.java_home)/'bin'
subprocess.run([str(jdk/'javac.exe'), '-encoding', 'UTF-8', '-cp', cp, '-d', str(args.output),
                str(Path(__file__).with_name('CreationPipelineServiceCheck.java'))], check=True)
result = subprocess.run([str(jdk/'java.exe'), '-Dfile.encoding=UTF-8', '-Dsun.stdout.encoding=UTF-8', '-Dsun.stderr.encoding=UTF-8', '-cp', str(args.output)+os.pathsep+cp,
                'com.pastors.novel.CreationPipelineServiceCheck', args.jdbc_url, str(root)],
                capture_output=True, encoding='utf-8', errors='replace')
(args.output/'service-check.log').write_text(result.stdout+result.stderr, encoding='utf-8')
print(result.stdout+result.stderr)
result.check_returncode()
