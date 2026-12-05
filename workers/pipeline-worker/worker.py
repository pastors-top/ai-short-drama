"""Pipeline worker: pulls tasks over HTTP, downloads inputs, runs one job, uploads outputs.

Roles (WORKER_ROLES, comma separated):
  image   IMAGE_GENERATE through config/image-providers.json (needs the provider CLI logged in)
  video   VIDEO on MiniMax H3 (GPU)
  audio   AUDIO_TTS on Ming (GPU)
  render  CANVAS_RENDER and FRAME_EXTRACT (ffmpeg)
Nothing is written to the shared storage directly, so the worker may run on another machine."""
import json
import os
import shutil
import signal
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import image
import media
from control import Control, ControlError

REPO = Path(__file__).resolve().parents[2]
VERSION = 'pipeline-worker-1'


def _file(value):
    return bool(value) and Path(value).is_file()


def _module(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure():
    roles = {r.strip() for r in os.environ.get('WORKER_ROLES', 'image,video,audio,render').split(',') if r.strip()}
    worker_id = os.environ.get('WORKER_ID') or '%s-%s' % (socket.gethostname(), '-'.join(sorted(roles)))
    state = Path(os.environ.get('WORKER_STATE_DIR') or REPO / 'storage' / '.worker-state' / worker_id).resolve()
    config = {'roles': roles, 'worker_id': worker_id, 'state_dir': str(state),
              'ffmpeg': os.environ.get('FFMPEG') or os.environ.get('M7_FFMPEG') or shutil.which('ffmpeg') or '',
              'ffprobe': os.environ.get('FFPROBE') or os.environ.get('VIDEO_FFPROBE') or shutil.which('ffprobe') or '',
              'timeout': int(os.environ.get('WORKER_TIMEOUT_SECONDS', '7200')),
              'poll': float(os.environ.get('WORKER_POLL_SECONDS', '3')),
              'idle_exit': float(os.environ.get('WORKER_IDLE_EXIT_SECONDS', '0'))}
    types, providers, limits, problems = [], [], {}, []
    if 'image' in roles:
        catalogue = json.loads(Path(os.environ.get('IMAGE_PROVIDERS_FILE') or REPO / 'config' / 'image-providers.json').read_text(encoding='utf-8'))
        config['image_providers'] = catalogue
        for name, settings in catalogue['providers'].items():
            if _file(os.path.expandvars(settings.get('cli', ''))):
                providers.append(name)
            else:
                problems.append('image provider %s: CLI not found' % name)
        if providers:
            types.append('IMAGE_GENERATE')
    profile_path = Path(os.environ.get('MODEL_SELECTION_FILE') or REPO / 'config' / 'model-selection.json')
    if 'video' in roles:
        try:
            selected = _module('model_selection', REPO / 'workers' / 'local-worker' / 'model_selection.py').load_selection(profile_path)
            needed = ('video_model_path', 'video_text_encoder', 'video_vae', 'video_audio_vae', 'video_python')
            if selected['video_runtime_status'] != 'NATIVE_READY' or not all(_file(selected[k]) for k in needed):
                raise ValueError('H3 runtime not ready')
            if not (_file(config['ffmpeg']) and _file(config['ffprobe'])):
                raise ValueError('ffmpeg/ffprobe required')
            config['video'] = selected
            limits = dict(selected['video_limits'])
            types.append('VIDEO')
        except Exception as exc:
            problems.append('video: %s' % exc)
    if 'audio' in roles:
        profile = json.loads(profile_path.read_text(encoding='utf-8'))
        tts = profile.get('tts') or {}
        paths = [REPO / tts[k] if tts.get(k) else None for k in ('python', 'runner', 'weights')]
        if tts.get('engine') == 'ming' and all(paths) and paths[0].is_file() and paths[1].is_file() and paths[2].is_dir():
            config['tts'] = tts
            types.append('AUDIO_TTS')
        else:
            problems.append('audio: Ming TTS paths incomplete')
        sfx = profile.get('sfx') or {}
        sfx_files = [REPO / sfx[k] if sfx.get(k) else None for k in ('python', 'runner')]
        sfx_dirs = [REPO / sfx[k] if sfx.get(k) else None for k in ('weights_dir', 'ext_weights_dir')]
        if sfx.get('engine') == 'mmaudio' and all(sfx_files) and all(sfx_dirs) and all(p.is_file() for p in sfx_files) \
                and all(p.is_dir() for p in sfx_dirs):
            config['sfx'] = sfx
            types.append('AUDIO_SFX')
        else:
            problems.append('audio: MMAudio SFX paths incomplete')
    if 'render' in roles:
        if _file(config['ffmpeg']) and _file(config['ffprobe']):
            types += ['CANVAS_RENDER', 'FRAME_EXTRACT']
        else:
            problems.append('render: ffmpeg/ffprobe not found')
    config.update(types=types, providers=providers, limits=limits, problems=problems)
    return config


JOBS = dict(media.JOBS, IMAGE_GENERATE=image.generate)


class Runner:
    def __init__(self, config, control):
        self.config = config
        self.control = control
        self.stopping = threading.Event()

    def log(self, *parts):
        print(time.strftime('%H:%M:%S'), *parts, file=sys.stderr, flush=True)

    def register(self):
        while not self.stopping.is_set():
            try:
                self.control.register(self.config['types'], self.config['limits'], self.config['providers'], VERSION)
                self.log('registered', self.config['worker_id'], self.config['types'])
                return True
            except Exception as exc:
                self.log('register failed:', exc)
                self.stopping.wait(10)
        return False

    def report(self, task, action, result=None, error=None):
        """Delivers the outcome; a refused report means the lease is gone and the outcome is dropped."""
        while not self.stopping.is_set():
            try:
                self.control.report(task, action, result, error)
                return True
            except ControlError as exc:
                if exc.status == 409 and action != 'cancelled':
                    try:
                        if self.control.renew(task)['state'] == 'CANCEL_REQUESTED':
                            action, error = 'cancelled', None
                            continue
                    except ControlError:
                        pass
                if exc.status and 400 <= exc.status < 500 and exc.status not in (408, 429):
                    self.log('report %s rejected:' % action, exc)
                    return False
                self.log('report %s failed, retrying:' % action, exc)
            except Exception as exc:
                self.log('report %s failed, retrying:' % action, exc)
            self.stopping.wait(10)
        return False

    def execute(self, task):
        cancel = threading.Event()
        done = threading.Event()

        def keepalive():
            while not done.wait(20):
                try:
                    self.control.heartbeat()
                    if self.control.renew(task)['state'] == 'CANCEL_REQUESTED':
                        cancel.set()
                except ControlError as exc:
                    if exc.status == 409:
                        cancel.set()
                    self.log('renew failed:', exc)
                except Exception as exc:
                    self.log('renew failed:', exc)

        workspace = Path(self.config['state_dir']) / 'work' / task['id'] / str(task['attempt'])
        workspace.mkdir(parents=True, exist_ok=True)
        thread = threading.Thread(target=keepalive, daemon=True)
        thread.start()
        evidence = None
        try:
            outcome = JOBS[task['type']](task, self.control, self.config, workspace, cancel.is_set)
            files, artifacts = outcome[0], outcome[1]
            result = dict(outcome[2]) if len(outcome) > 2 else {}
            for artifact, path in zip(artifacts, files):
                if cancel.is_set():
                    raise media.JobError('cancelled')
                self.control.upload(task, artifact['index'], path)
            result['artifacts'] = artifacts
            action, error = 'complete', None
        except Exception as exc:
            evidence = getattr(exc, 'evidence', None)
            result = evidence
            action, error = 'fail', '%s: %s' % (type(exc).__name__, exc)
            if not isinstance(exc, (media.JobError, ControlError)):
                self.log(traceback.format_exc())
        finally:
            done.set()
            thread.join(timeout=30)
        if cancel.is_set():
            action, error = 'cancelled', None
        self.log(task['type'], task['id'], action, error or '')
        if self.report(task, action, result, error):
            (Path(self.config['state_dir']) / 'image-submissions' / (task['id'] + '.json')).unlink(missing_ok=True)
            shutil.rmtree(workspace, ignore_errors=True)

    def run(self):
        for problem in self.config['problems']:
            self.log('unavailable:', problem)
        if not self.config['types']:
            self.log('no task type is available on this worker')
            return 1
        if not self.register():
            return 0
        idle_since = time.monotonic()
        while not self.stopping.is_set():
            try:
                self.control.heartbeat()
                task = self.control.claim()
            except ControlError as exc:
                if exc.status == 404:
                    self.register()
                    continue
                self.log('claim failed:', exc)
                task = None
            except Exception as exc:
                self.log('claim failed:', exc)
                task = None
            if task is None:
                if self.config['idle_exit'] and time.monotonic() - idle_since > self.config['idle_exit']:
                    self.log('idle timeout reached, exiting')
                    return 0
                self.stopping.wait(self.config['poll'])
                continue
            self.execute(task)
            idle_since = time.monotonic()
        return 0


def main():
    config = configure()
    state = Path(config['state_dir'])
    control = Control(os.environ.get('CONTROL_URL', 'http://127.0.0.1:18080'), os.environ.get('WORKER_TOKEN', ''),
                      config['worker_id'], state / 'cache')
    runner = Runner(config, control)
    signal.signal(signal.SIGINT, lambda *_: runner.stopping.set())
    signal.signal(signal.SIGTERM, lambda *_: runner.stopping.set())
    return runner.run()


if __name__ == '__main__':
    sys.exit(main())
