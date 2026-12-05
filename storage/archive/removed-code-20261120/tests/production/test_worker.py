import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('production', ROOT/'workers/production-worker/production.py')
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)


def plan(shots=2):
    return {'title': '雨夜重逢', 'summary': '阿青回到故乡，在雨夜遇见多年不见的朋友。',
            'shots': [{'title': '雨夜', 'narration': '阿青推开旧门，熟悉的灯光照亮了归途。', 'prompt': 'A woman in a blue coat opens an old door in the rain.'} for _ in range(shots)]}


class PlanTests(unittest.TestCase):
    def test_screenplay_uses_frozen_custom_style(self):
        snapshot = {'styleId': 'custom', 'version': 4, 'imageModel': None,
                    'customStyle': {'name': 'Ink', 'baseStyleId': 'chinese_3d',
                                    'prompt': 'ink wash lighting', 'negativePrompt': 'neon colors'}}
        calls = []
        def post(url, body, timeout):
            calls.append(body['prompt'])
            return {'response': json.dumps(plan(), ensure_ascii=False)}
        params = {'sourceText': '原始小说资料', 'brief': '创作要求', 'shots': 2, 'model': 'local',
                  'style': 'CINEMATIC', 'visualStyle': snapshot}
        cfg = {'ollama_model': 'local', 'ollama_url': 'http://localhost', 'timeout': 3}
        result = p.screenplay(params, cfg, post, lambda u: u)
        self.assertIn('stylized 3D Chinese animation', calls[0])
        self.assertIn('ink wash lighting', calls[0])
        self.assertIn('原始小说资料', calls[0])
        self.assertIn('创作要求', calls[0])
        self.assertNotIn('neon colors', calls[0])
        self.assertNotIn('cinematic live-action', calls[0])
        self.assertNotIn('anime film', calls[0])
        self.assertEqual(result['promptVersion'], 'production-v2')
        self.assertEqual(result['visualStyle'], snapshot)
        self.assertIsNot(result['visualStyle'], snapshot)
        params['visualStyle'] = None
        with self.assertRaises(p.ProductionError):
            p.screenplay(params, cfg, post, lambda u: u)

    def test_fixed_output_presets_and_unknown_values(self):
        self.assertEqual(p.output_dimensions('21:9', '4K'), (5040, 2160))
        self.assertEqual(p.output_dimensions('9:16', '720P'), (720, 1280))
        self.assertEqual(p.output_dimensions('1:1', '480P'), (480, 480))
        for ratio in p.ASPECT_RATIOS:
            for size in p.OUTPUT_SHORT_EDGES:
                w, h = p.output_dimensions(ratio, size)
                self.assertEqual(w % 2, 0)
                self.assertEqual(h % 2, 0)
        with self.assertRaises(p.ProductionError): p.output_dimensions('2:1', '720P')

    def test_full_source_coverage_and_hierarchical_reduce(self):
        calls = []
        def post(url, body, timeout):
            calls.append(body['prompt'])
            return {'response': json.dumps(plan() if '必须恰好' in body['prompt'] else {'summary': '完整摘要'}, ensure_ascii=False)}
        text = ''.join(chr(0x4e00+i)*6000 for i in range(8))
        result = p.screenplay({'sourceText': text, 'shots': 2, 'model': 'local'},
                              {'ollama_url': 'http://localhost:11434', 'ollama_model': 'local', 'timeout': 3},post,lambda u:u)
        self.assertEqual(result['sourceCharacters'], len(text))
        self.assertEqual(result['sourceSegments'], 8)
        self.assertEqual(result['summaryCalls'], 10)
        for i in range(8): self.assertIn(text[i*6000:(i+1)*6000], calls[i])
        self.assertEqual(len(calls), 11)

    def test_reject_missing_shots_and_wrong_model_and_cancel(self):
        with self.assertRaises(p.ProductionError): p.validate_plan(plan(1), 2)
        cfg = {'ollama_model': 'local', 'ollama_url': 'http://localhost', 'timeout': 3}
        with self.assertRaises(p.ProductionError): p.screenplay({'sourceText':'故事','shots':2,'model':'remote'},cfg,None,None)
        with self.assertRaises(p.ProductionError): p.screenplay({'sourceText':'故事','shots':2,'model':'local'},cfg,None,None,lambda:True)

    def test_cross_project_and_modified_assets_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            project = str(uuid.uuid4()); dest = Path(root)/'out.mp4'
            with self.assertRaises(p.ProductionError):
                p.checked_copy(Path(root), {'key':f'videos/{uuid.uuid4()}/{uuid.uuid4()}/1.mp4','sha256':'0'*64}, project, dest, 'video')
            path=Path(root)/f'videos/{project}/{uuid.uuid4()}/1.mp4';path.parent.mkdir(parents=True);path.write_bytes(b'modified')
            with self.assertRaises(p.ProductionError):
                p.checked_copy(Path(root), {'key':path.relative_to(root).as_posix(),'sha256':'0'*64,'durationMs':1000},project,dest,'video')

    @unittest.skipUnless(os.environ.get('M7_FFMPEG') and os.environ.get('VIDEO_FFPROBE'), 'set FFmpeg / ffprobe paths')
    def test_generated_video_sound_is_preserved_and_can_mix_with_narration(self):
        import array
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); project = str(uuid.uuid4())
            video = root/f'videos/{project}/{uuid.uuid4()}/1.mp4'; video.parent.mkdir(parents=True)
            voice = root/f'audio/{project}/{uuid.uuid4()}/1.wav'; voice.parent.mkdir(parents=True)
            ffmpeg = os.environ['M7_FFMPEG']
            subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=blue:s=128x128:r=24',
                '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '1',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video)], check=True)
            subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=48000',
                '-t', '1', str(voice)], check=True)
            asset = lambda f: {'key':f.relative_to(root).as_posix(),'sha256':p.digest(f),'durationMs':1000}
            config = {'storage_root':str(root),'ffmpeg':ffmpeg,'video_ffprobe':os.environ['VIDEO_FFPROBE'],'timeout':30}
            for narration in (False, True):
                clip = {'video':asset(video),'text':'音视频测试'}
                if narration: clip['audio'] = asset(voice)
                result = p.render({'id':str(uuid.uuid4()),'projectId':project,'attempt':1,
                    'parameters':{'width':480,'height':480,'aspectRatio':'1:1','outputResolution':'480P','clips':[clip]}}, config)
                pcm = subprocess.run([ffmpeg,'-v','error','-i',str(root/result['objectKey']),
                    '-map','0:a:0','-f','s16le','-ac','1','-'],capture_output=True,check=True).stdout
                samples = array.array('h'); samples.frombytes(pcm)
                self.assertGreater(max(abs(x) for x in samples), 100)

    @unittest.skipUnless(os.environ.get('M7_FFMPEG') and os.environ.get('VIDEO_FFPROBE'), 'set FFmpeg / ffprobe paths')
    def test_real_ffmpeg_assembly_subtitles_duration_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            project, tid = str(uuid.uuid4()), str(uuid.uuid4()); root=Path(root)
            video=root/f'videos/{project}/{uuid.uuid4()}/1.mp4';video.parent.mkdir(parents=True)
            audio=root/f'audio/{project}/{uuid.uuid4()}/1.wav';audio.parent.mkdir(parents=True)
            ffmpeg=os.environ['M7_FFMPEG']
            subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=blue:s=128x128:r=24','-t','1','-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True)
            subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','1.5','-c:a','pcm_s16le',str(audio)],check=True)
            item=lambda f,ms:{'key':f.relative_to(root).as_posix(),'sha256':p.digest(f),'durationMs':ms}
            task={'id':tid,'projectId':project,'attempt':1,'parameters':{'width':720,'height':1280,'clips':[{'video':item(video,1000),'audio':item(audio,1500),'text':'第一段中文旁白。'},{'video':item(video,1000),'text':'第二段中文旁白。'}]}}
            config={'storage_root':str(root),'ffmpeg':ffmpeg,'video_ffprobe':os.environ['VIDEO_FFPROBE'],'timeout':30}
            result=p.render(task,config)
            self.assertAlmostEqual(result['durationMs'],2500,delta=150)
            self.assertEqual(result['sha256'],p.digest(root/result['objectKey']))
            with self.assertRaises(p.ProductionError): p.render(task,config)
            subtitles=subprocess.run([ffmpeg,'-v','error','-i',str(root/result['objectKey']),'-map','0:s:0','-f','srt','-'],capture_output=True,check=True).stdout.decode('utf-8')
            self.assertIn('第一段中文旁白',subtitles);self.assertIn('第二段中文旁白',subtitles)


if __name__=='__main__': unittest.main()
