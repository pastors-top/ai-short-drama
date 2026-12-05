"""IMAGE_GENERATE through a replaceable provider. The prompt is passed through verbatim."""
import json
import time
from pathlib import Path

from media import JobError
from providers.base import ImageRequest, ProviderError, load


class ImageJobError(JobError):
    def __init__(self, message, evidence):
        super().__init__(message)
        self.evidence = evidence


def _png(source, target):
    from PIL import Image
    with Image.open(source) as image:
        original = image.format
        image.load()
        converted = image.convert('RGBA' if image.mode in ('RGBA', 'LA', 'P') else 'RGB')
    converted.save(target, format='PNG')
    return converted.size, original


def generate(task, control, config, workspace, cancelled):
    p = task['parameters']
    catalogue = config['image_providers']
    settings = catalogue['providers'].get(p['provider'])
    if settings is None:
        raise JobError('provider not configured on this worker: ' + p['provider'])
    provider = load(p['provider'], settings)
    evidence = {'provider': p['provider'], 'model': p['model'], 'estimatedCredits': p.get('estimatedCredits')}

    def balance(field):
        try:
            value = provider.balance()
            evidence[field] = float(value) if value is not None else None
        except ProviderError as exc:
            evidence[field + 'Error'] = str(exc)[:500]

    references = []
    inputs = {a['id']: a for a in task['inputs']}
    for n, asset_id in enumerate(p.get('referenceAssetIds', [])):
        references.append(control.place(inputs[asset_id], workspace / ('ref-%d.png' % n)))

    # A resubmission after a crash would be charged again, so an existing handle is resumed instead.
    submissions = Path(config['state_dir']) / 'image-submissions'
    submissions.mkdir(parents=True, exist_ok=True)
    record = submissions / (task['id'] + '.json')
    handle = json.loads(record.read_text(encoding='utf-8')) if record.is_file() else None
    if handle is None:
        balance('balanceBefore')
        try:
            handle = provider.submit(ImageRequest(p['model'], p['prompt'], p['ratio'], p['resolution'], p['count'], references))
        except ProviderError as exc:
            balance('balanceAfter')
            raise ImageJobError(str(exc), evidence) from exc
        handle['balanceBefore'] = evidence.get('balanceBefore')
        record.write_text(json.dumps(handle, ensure_ascii=False), encoding='utf-8')
    else:
        evidence['balanceBefore'] = handle.get('balanceBefore')
        evidence['resumed'] = True
    evidence.update(threadId=handle['threadId'], runId=handle['runId'])

    download = workspace / 'download'
    deadline = time.monotonic() + int(settings.get('timeout_seconds', 1800))
    unknown = 0
    while True:
        if cancelled():
            balance('balanceAfter')
            raise ImageJobError('cancelled', evidence)
        result = provider.poll(handle, download)
        if not result.done:
            unknown = 0
        elif result.status == 'unknown' and unknown < 6:
            unknown += 1
        else:
            break
        if time.monotonic() > deadline:
            balance('balanceAfter')
            raise ImageJobError('provider timed out; the run is kept for manual follow-up', evidence)
        time.sleep(int(settings.get('poll_seconds', 10)))

    balance('balanceAfter')
    if result.status != 'succeeded':
        raise ImageJobError('provider run %s: %s' % (result.status, result.error), evidence)

    files, artifacts = [], []
    for index, source in enumerate(result.files[:p['count']]):
        target = workspace / ('image-%d.png' % index)
        (width, height), original = _png(source, target)
        files.append(target)
        artifacts.append({'index': index, 'width': width, 'height': height,
                          'metadata': {'provider': p['provider'], 'model': p['model'], 'threadId': handle['threadId'],
                                       'runId': handle['runId'], 'originalFormat': original,
                                       'promptSource': p.get('promptSource')}})
    return files, artifacts, evidence
