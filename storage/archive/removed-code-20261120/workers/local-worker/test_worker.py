import hashlib
import importlib.util
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location('worker', Path(__file__).with_name('worker.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class WorkerTests(unittest.TestCase):
    def test_node_capacity_is_checked_before_starting_inference(self):
        config={'video_family':'minimax_h3','video_runtime':'native_h3','video_runtime_status':'NATIVE_READY',
                'video_limits':{'max_frames':124,'max_pixels':193536}}
        with mock.patch.object(worker,'_isolated_video_task') as execute:
            for p in ({'frames':141,'width':288,'height':512}, {'frames':22,'width':1024,'height':1024}):
                with self.assertRaisesRegex(worker.WorkerError,'规格'):
                    worker.video_task({'parameters':p},config)
            execute.assert_not_called()

    def test_child_does_not_inherit_external_python_sources(self):
        import sys
        script="import os,json; print(json.dumps([os.getenv(k) for k in ('PYTHONHOME','PYTHONPATH','HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE')]))"
        with mock.patch.dict(worker.os.environ,{'PYTHONHOME':'missing-runtime','PYTHONPATH':'external-comfy-source'}):
            result=worker._run_video_process([sys.executable,'-c',script],b'',10)
        self.assertEqual(result.returncode,0)
        self.assertEqual(json.loads(result.stdout),[None,None,'1','1'])

    def test_native_video_crash_is_an_ordinary_task_failure(self):
        config={'video_model_path':'local','video_ffprobe':'probe','storage_root':'storage','timeout':5}
        with mock.patch.object(worker,'_run_video_process',return_value=mock.Mock(returncode=-1073741819,stderr=b'CUDA native failure')):
            with self.assertRaisesRegex(worker.WorkerError,'0xC0000005'):
                worker._isolated_video_task({'id':str(uuid.uuid4())},config)

    def test_native_video_report_is_returned_without_parsing_model_stdout(self):
        config={'video_model_path':'local','video_ffprobe':'probe','storage_root':'storage','timeout':5}
        def execute(*args,**kwargs):
            payload=json.loads(args[1])
            Path(payload['report']).write_text(json.dumps({'objectKey':'videos/result.mp4'}),encoding='utf-8')
            return mock.Mock(returncode=0,stdout=b'unrelated model logging')
        with mock.patch.object(worker,'_run_video_process',side_effect=execute):
            self.assertEqual(worker._isolated_video_task({'id':str(uuid.uuid4())},config)['objectKey'],'videos/result.mp4')

    def test_cancel_reaps_the_actual_inference_process(self):
        import threading
        import sys
        cancel = threading.Event()
        timer = threading.Timer(.2, cancel.set)
        children = []
        original = worker.subprocess.Popen
        def start(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            return child
        timer.start()
        try:
            with mock.patch.object(worker.subprocess, 'Popen', side_effect=start):
                with self.assertRaisesRegex(worker.WorkerError, '取消'):
                    worker._run_video_process([sys.executable, '-c', 'import time; time.sleep(60)'], b'', 10, cancel.is_set)
            self.assertTrue(children)
            self.assertTrue(all(child.poll() is not None for child in children))
        finally:
            timer.cancel()

    def test_h3_does_not_advertise_or_run_the_retired_video_model(self):
        config = {'video_model_path': 'selected.safetensors', 'video_ffprobe': 'probe',
                  'video_family': 'minimax_h3', 'video_runtime_status': 'PENDING_NATIVE_ADAPTER'}
        self.assertNotIn('VIDEO', worker.available_task_types(config))
        with mock.patch.object(worker.subprocess, 'run') as execute:
            with self.assertRaisesRegex(worker.WorkerError, 'H3'):
                worker.video_task({}, config)
            execute.assert_not_called()

    def test_unvalidated_video_is_not_advertised_even_with_legacy_configuration(self):
        self.assertNotIn('VIDEO', worker.available_task_types({'comfy_url': 'http://127.0.0.1:8188', 'ffmpeg': 'ffmpeg'}))
        self.assertIn('RENDER_EXPORT', worker.available_task_types({'ffmpeg': 'ffmpeg'}))

    def test_outline_validates_response(self):
        config = {'ollama_model': 'local', 'ollama_url': 'http://localhost:11434', 'timeout': 3}
        with mock.patch.object(worker, 'post', return_value={'response': json.dumps({'title': '故事', 'chapters': [{'title': '一', 'summary': '开始'}]})}):
            self.assertEqual(worker.outline({'story': '一个故事'}, config)['outline']['title'], '故事')
        with mock.patch.object(worker, 'post', return_value={'response': '{"title":"x","chapters":[]}'}):
            with self.assertRaises(worker.WorkerError):
                worker.outline({'story': '故事'}, config)

    def test_ollama_rejects_remote(self):
        with self.assertRaises(worker.WorkerError):
            worker.local_url('http://example.com:11434')

    def test_image_persists_and_reports_verified_file_without_overwrite(self):
        # Image generation is gone: a request carrying a stale image model id is refused
        # before any inference child process starts, and nothing is written to storage.
        with tempfile.TemporaryDirectory() as root:
            model = Path(root, 'model.safetensors'); model.write_bytes(b'model')
            stat = model.stat()
            config = {'image_model': str(model), 'image_model_id': 'anything-v5', 'image_model_stat': (stat.st_size, stat.st_mtime_ns), 'tokenizer': str(Path(__file__).with_name('sd1_tokenizer')), 'device': 'cpu', 'storage_root': root, 'timeout': 3}
            task = {'id': str(uuid.uuid4()), 'projectId': str(uuid.uuid4()), 'attempt': 1, 'parameters': {'prompt': '山', 'seed': 1, 'model': 'retired-task-override', 'visualStyle': {'styleId': 'cinematic_realism', 'imageModel': 'anything-v5', 'version': 1}}}
            self.assertEqual(worker.VISUAL_STYLE_MODELS, {})
            self.assertEqual(worker.available_visual_styles(config), [])
            with mock.patch.object(worker.subprocess, 'run') as run:
                with self.assertRaises(worker.WorkerError):
                    worker.image(task, config)
                run.assert_not_called()
            self.assertFalse(list(Path(root).rglob('*.png')))

    def test_image_rejects_path_traversal_and_missing_dependency(self):
        with tempfile.TemporaryDirectory() as root:
            model = Path(root, 'model.safetensors'); model.write_bytes(b'model')
            stat = model.stat()
            task = {'id': '../../escape', 'projectId': str(uuid.uuid4()), 'attempt': 1, 'parameters': {'prompt': 'x', 'visualStyle': {'styleId': 'cinematic_realism', 'imageModel': 'anything-v5', 'version': 1}}}
            config = {'image_model': str(model), 'image_model_id': 'anything-v5', 'image_model_stat': (stat.st_size, stat.st_mtime_ns), 'tokenizer': str(Path(__file__).with_name('sd1_tokenizer')), 'device': 'cpu', 'storage_root': root, 'timeout': 3}
            # The disabled image family rejects every request, traversal id included.
            with self.assertRaises(worker.WorkerError): worker.image(task, config)
            task['id'] = str(uuid.uuid4())
            with mock.patch.object(worker.subprocess, 'run', return_value=mock.Mock(returncode=1, stderr='No module named diffusers')) as run:
                with self.assertRaises(worker.WorkerError): worker.image(task, config)
                run.assert_not_called()
            self.assertFalse(list(Path(root).rglob('*.png')))


if __name__ == '__main__':
    unittest.main()
