"""HTTP client for the control plane worker protocol (/api/v1/worker/*)."""
import hashlib
import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class ControlError(Exception):
    def __init__(self, status, message):
        super().__init__('%s %s' % (status, message))
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirect())


class Control:
    def __init__(self, base, token, worker_id, cache_dir):
        parsed = urllib.parse.urlparse(base)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('invalid CONTROL_URL')
        if parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
            raise ValueError('CONTROL_URL must use HTTPS unless it is loopback')
        if not token:
            raise ValueError('WORKER_TOKEN is required')
        self.base = base.rstrip('/') + '/api/v1/worker'
        self.token = token
        self.worker_id = worker_id
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)

    def _request(self, method, path, body=None, headers=None, timeout=60):
        h = {'Authorization': 'Bearer ' + self.token}
        h.update(headers or {})
        request = urllib.request.Request(self.base + path, body, h, method=method)
        try:
            return _opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode('utf-8', errors='replace')
            raise ControlError(exc.code, detail) from None

    def post(self, path, payload, timeout=60):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        with self._request('POST', path, data, {'Content-Type': 'application/json'}, timeout) as response:
            raw = response.read(8 * 1024 * 1024)
            return None if response.status == 204 or not raw else json.loads(raw)

    def register(self, types, limits, providers, version):
        return self.post('/register', {'workerId': self.worker_id, 'version': version, 'types': types,
                                       'limits': limits, 'providers': providers})

    def heartbeat(self):
        return self.post('/heartbeat', {'workerId': self.worker_id})

    def claim(self):
        return self.post('/tasks/claim', {'workerId': self.worker_id})

    def lease(self, task):
        return {'workerId': self.worker_id, 'attempt': task['attempt'], 'leaseToken': task['leaseToken']}

    def renew(self, task):
        return self.post('/tasks/%s/renew' % task['id'], self.lease(task))

    def report(self, task, action, result=None, error=None):
        body = self.lease(task)
        if result is not None:
            body['result'] = result
        if error is not None:
            body['error'] = error[:4000]
        return self.post('/tasks/%s/%s' % (task['id'], action), body, timeout=300)

    def upload(self, task, index, path):
        path = Path(path)
        size = path.stat().st_size
        headers = {'Content-Type': 'application/octet-stream', 'Content-Length': str(size),
                   'X-Worker-Id': self.worker_id, 'X-Attempt': str(task['attempt']), 'X-Lease-Token': task['leaseToken']}
        with path.open('rb') as stream:
            with self._request('PUT', '/tasks/%s/artifacts/%d' % (task['id'], index), stream, headers, timeout=1800) as response:
                result = json.loads(response.read(65536))
        with path.open('rb') as stream:
            local = hashlib.file_digest(stream, 'sha256').hexdigest()
        if result.get('sha256') != local or result.get('sizeBytes') != size:
            raise ControlError(0, 'upload verification mismatch for artifact %d' % index)
        return result

    def fetch(self, asset):
        """Download one task input into the content cache; returns the verified cached path."""
        digest = asset['sha256']
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ControlError(0, 'invalid input digest')
        target = self.cache / digest
        if target.is_file() and target.stat().st_size == asset['sizeBytes']:
            return target
        partial = self.cache / (digest + '.%d.part' % os.getpid())
        h = hashlib.sha256()
        with self._request('GET', '/assets/%s' % asset['id'], headers={'X-Worker-Id': self.worker_id}, timeout=600) as response, \
                partial.open('wb') as out:
            while chunk := response.read(1024 * 1024):
                h.update(chunk)
                out.write(chunk)
        if h.hexdigest() != digest or partial.stat().st_size != asset['sizeBytes']:
            partial.unlink(missing_ok=True)
            raise ControlError(0, 'input %s failed verification' % asset['id'])
        os.replace(partial, target)
        return target

    def place(self, asset, destination):
        """Copy a verified input to a workspace path (inputs are never modified in the cache)."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.fetch(asset), destination)
        return destination
