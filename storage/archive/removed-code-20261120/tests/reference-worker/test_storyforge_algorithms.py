"""Trust-boundary and comparison-hint tests, without a model or service."""
import importlib.util
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


a = load('storyforge_algorithms', 'workers/reference-worker/storyforge_algorithms.py')
g = load('generator', 'workers/reference-worker/generator.py')


class RepairContractTests(unittest.TestCase):
    def setUp(self):
        self.content = {'episodes': [{'title': '首句。\n\n次句。', 'summary': '原摘要。',
                                      'episodeId': 'unchanged', 'other': {'id': 4}}],
                        'nonNarrative': ['still', 1]}
        self.units = g._units(self.content)
        self.contract = a.freeze_repair_contract(self.content, self.units, ['episodes/0/title/1'])
        self.edit = {'edits': [{'path': 'episodes/0/title/1', 'replacement': '修正。'}]}

    def test_apply_preserves_untouched_fields_and_text(self):
        a.validate_repair_contract(self.contract, self.content, g._units(self.content), self.edit)
        result = g._apply_edits(self.content, self.edit)['content']
        self.assertEqual(result['episodes'][0]['title'], '首句。\n\n修正。')
        self.assertEqual(result['episodes'][0]['summary'], '原摘要。')
        self.assertEqual(result['episodes'][0]['other'], {'id': 4})
        self.assertEqual(result['nonNarrative'], ['still', 1])
        self.assertEqual(self.content['episodes'][0]['title'], '首句。\n\n次句。')

    def test_rejects_content_and_unit_drift_even_outside_scope(self):
        import copy
        for change in ('unselected unit', 'non-narrative field'):
            changed = copy.deepcopy(self.content)
            if change == 'unselected unit': changed['episodes'][0]['summary'] = '变化。'
            else: changed['episodes'][0]['other']['id'] = 5
            with self.subTest(change=change), self.assertRaisesRegex(a.RepairContractError, 'content drift'):
                a.validate_repair_contract(self.contract, changed, g._units(changed), self.edit)
        units = dict(self.units, **{'episodes/0/title/1': 'different unit'})
        with self.assertRaisesRegex(a.RepairContractError, 'unit drift'):
            a.validate_repair_contract(self.contract, self.content, units, self.edit)

    def test_rejects_unknown_unauthorized_and_duplicate_paths(self):
        for paths in (['episodes/0/title/0'], ['missing/0'],
                      ['episodes/0/title/1', 'episodes/0/title/1']):
            edits = {'edits': [{'path': path, 'replacement': 'x'} for path in paths]}
            with self.subTest(paths=paths), self.assertRaises(a.RepairContractError):
                a.validate_repair_contract(self.contract, self.content, self.units, edits)

    def test_scope_validation_and_frozen_contract(self):
        for paths in ([], ['unknown'], ['episodes/0/title/1'] * 2):
            with self.subTest(paths=paths), self.assertRaises(a.RepairContractError):
                a.freeze_repair_contract(self.content, self.units, paths)
        with self.assertRaises(AttributeError):
            self.contract.content_sha256 = 'forged'
        all_units = a.freeze_repair_contract(self.content, self.units)
        edit = {'edits': [{'path': 'episodes/0/summary/0', 'replacement': ''}]}
        a.validate_repair_contract(all_units, self.content, self.units, edit)

    def test_rejects_malformed_edits(self):
        for value in ({'edits': []}, {'edits': [{'path': [], 'replacement': 'x'}]},
                      {'edits': [{'path': 'episodes/0/title/1', 'replacement': 1}]},
                      {'edits': [{'path': 'episodes/0/title/1', 'replacement': 'x' * 1201}]}):
            with self.subTest(value=value), self.assertRaises(a.RepairContractError):
                a.validate_repair_contract(self.contract, self.content, self.units, value)


class FactKeyTests(unittest.TestCase):
    def test_numeric_and_width_normalization(self):
        for left, right in [('身高：１．５ 米', '身高 1.5米'), ('零下－１０度', '零下-10度'),
                            ('十七岁', '17岁'), ('两百零五', '205'), ('一千零一十', '1010'),
                            ('一千二百三十四', '1234'), ('一.五米', '1.5米')]:
            with self.subTest(left=left): self.assertEqual(a.fact_key(left), a.fact_key(right))
        for left, right in [('1.5', '15'), ('-10', '10'), ('－十', '十'),
                            ('10-20', '1020'), ('二〇二六', '8'), ('一百五', '105'),
                            ('①', '1'), ('Ａ', '①')]:
            with self.subTest(left=left): self.assertNotEqual(a.fact_key(left), a.fact_key(right))
        self.assertEqual(a.fact_key('二〇二六年'), '二〇二六年')

    def test_invalid_chinese_number_runs_remain_literal(self):
        for value in ('一二', '十百', '一百零零五', '一百零', '一千五'):
            with self.subTest(value=value): self.assertEqual(a.fact_key(value), value)


if __name__ == '__main__':
    unittest.main()
