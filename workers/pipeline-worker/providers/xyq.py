"""小云雀 (Pippit) adapter over the native pippit-tool-cli executable.

The .cmd wrapper mangles non-ASCII arguments, so only the native exe is accepted."""
import json
import os
import subprocess
from decimal import Decimal, InvalidOperation
from pathlib import Path

from providers.base import ImageProvider, PollResult, ProviderError


class XyqProvider(ImageProvider):
    name = 'xyq'

    def __init__(self, settings):
        cli = Path(os.path.expandvars(settings['cli']))
        if cli.suffix.lower() != '.exe' or not cli.is_file():
            raise ProviderError('pippit-tool-cli native executable not found: %s' % cli)
        self.cli = str(cli)
        team = str(settings.get('team_id') or '0')
        self.team = [] if team == '0' else ['--team-id', team]
        self.models = settings['models']

    def _run(self, *args, timeout=120):
        process = subprocess.run([self.cli, args[0], *self.team, *args[1:]], capture_output=True, timeout=timeout,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        out = process.stdout.decode('utf-8', errors='replace').strip()
        err = process.stderr.decode('utf-8', errors='replace').strip()
        try:
            data = json.loads(out) if out else None
        except json.JSONDecodeError:
            data = None
        if process.returncode or not isinstance(data, dict):
            raise ProviderError('pippit-tool-cli %s failed (%s): %s' % (args[0], process.returncode, (err or out)[-1500:]))
        if data.get('error_message'):
            raise ProviderError('pippit-tool-cli %s: %s' % (args[0], data['error_message']))
        return data

    def balance(self):
        data = self._run('get-credit-balance', timeout=60)
        try:
            return Decimal(str(data['total_remain_amount']))
        except (KeyError, InvalidOperation) as exc:
            raise ProviderError('credit balance missing from response') from exc

    def submit(self, request):
        model = self.models.get(request.model)
        if model is None:
            raise ProviderError('model not configured for xyq: ' + request.model)
        ratio = model['ratios'].get(request.ratio)
        if ratio is None:
            raise ProviderError('ratio %s has no xyq code' % request.ratio)
        args = ['generate-image', '--model', model.get('cli_name', request.model),
                '--prompt', request.prompt, '--ratio', str(ratio), '--resolution', request.resolution.upper(),
                '--generate-image-count', str(request.count)]
        for image in request.references:
            args += ['--image', str(image)]
        data = self._run(*args, timeout=600)
        if not data.get('thread_id') or not data.get('run_id'):
            raise ProviderError('generate-image returned no thread_id/run_id')
        return {'threadId': data['thread_id'], 'runId': data['run_id'], 'link': data.get('web_thread_link')}

    def poll(self, handle, download_dir):
        download_dir.mkdir(parents=True, exist_ok=True)
        process = subprocess.run([self.cli, 'query-result', *self.team, '--thread-id', handle['threadId'],
                                  '--run-id', handle['runId'], '--download-dir', str(download_dir)],
                                 capture_output=True, timeout=600,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        try:
            data = json.loads(process.stdout.decode('utf-8', errors='replace'))
        except json.JSONDecodeError:
            return PollResult('unknown', error=process.stderr.decode('utf-8', errors='replace')[-1500:])
        status = data.get('status', 'unknown')
        if status == 'running' and not data.get('error_message'):
            return PollResult('running')
        files = []
        for item in data.get('images') or []:
            path = Path(item.get('output_path') or '')
            if not path.is_absolute():
                path = (Path.cwd() / path)
            path = path.resolve()
            if path.is_file() and path.is_relative_to(download_dir.resolve()):
                files.append(path)
        if status == 'succeeded' and files and not data.get('error_message'):
            return PollResult('succeeded', files)
        return PollResult(status if status != 'running' else 'unknown', files, data.get('error_message') or 'run ended as ' + status)
