import copy
import importlib.util
import json
import unittest
from unittest.mock import patch
from pathlib import Path

spec = importlib.util.spec_from_file_location('generator', Path(__file__).with_name('generator.py'))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
P = {'project_id':'11111111-1111-4111-8111-111111111111','novel_id':'22222222-2222-4222-8222-222222222222','chapters':[{'id':'33333333-3333-4333-8333-333333333333','version':1,'title':'雨夜','content':'雨夜，阿青推开门。阿青说：“我回来了。”'}],'characters':[{'id':'44444444-4444-4444-8444-444444444444','name':'阿青'}]}
P['snapshot_sha256'] = g.snapshot_sha256(P)
S = {'title':'归来','episodes':[{'title':'雨夜','scenes':[{'title':'门前','content':'阿青推开门。','chapter_id':P['chapters'][0]['id'],'source_quote':'阿青推开门。','dialogues':[{'character_id':P['characters'][0]['id'],'line':'我回来了。'}],'shots':[{'shot_type':'近景','camera':'固定','action':'阿青推门','duration_ms':3000}]}]}]}

class Tests(unittest.TestCase):
    def test_fixed_cross_language_vector(self):
        vector=json.loads((Path(__file__).resolve().parents[2] / 'tests/m3/snapshot-vector.json').read_text(encoding='utf-8'))
        self.assertEqual(vector['sha256'], '64eb63f7819fb124d16a74e24ff2edff5dd4da7be10f10ff47dc2ddabbfae56a')
        self.assertEqual(g.snapshot_sha256(vector['snapshot']), vector['sha256'])
    def test_digest_mismatch(self):
        p=copy.deepcopy(P); p['chapters'][0]['content'] += '篡改'
        with self.assertRaises(g.GenerationError): g.validate_input(p)
    def test_valid(self): self.assertEqual(S, g.validate_script(copy.deepcopy(S), P))
    def test_unknown_character(self):
        s=copy.deepcopy(S); s['episodes'][0]['scenes'][0]['dialogues'][0]['character_id']=P['novel_id']
        with self.assertRaises(g.GenerationError): g.validate_script(s,P)
    def test_fabricated_quote(self):
        s=copy.deepcopy(S); s['episodes'][0]['scenes'][0]['source_quote']='没有出现的内容'
        with self.assertRaises(g.GenerationError): g.validate_script(s,P)
    def test_unknown_fields(self):
        s=copy.deepcopy(S); s['episodes'][0]['scenes'][0]['extra']=1
        with self.assertRaises(g.GenerationError): g.validate_script(s,P)
    def test_loopback_only(self):
        for u in ['http://example.com', 'http://localhost@evil.test', 'http://127.0.0.1/path', 'https://localhost']:
            with self.assertRaises(g.GenerationError): g.generate(P, {'ollama_url':u,'model':'qwen3-4b','timeout':1})
    def test_failure_evidence(self):
        with patch('urllib.request.OpenerDirector.open', side_effect=OSError('offline')):
            with self.assertRaises(g.GenerationError) as ctx: g.generate(P, {'ollama_url':'http://127.0.0.1:11434','model':'qwen3-4b','timeout':1})
        self.assertEqual(ctx.exception.evidence['status'],'failed')
        self.assertIn('阿青',ctx.exception.evidence['prompt'])
        self.assertIsNone(ctx.exception.evidence['validated_script'])

if __name__ == '__main__': unittest.main()
