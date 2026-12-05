"""Selected-scope repairs remain bound to the rejected candidate and constraints."""
import unittest
from test_generator import g
from test_quality import review
from test_event_coverage import run_fixture


class StoryforgeIntegrationTests(unittest.TestCase):
    def test_explicit_rejected_assertion_selects_only_its_path(self):
        content = '甲到城门。乙在屋内。'
        value = review(content)
        value['claims'][0]['support'] = 'CONTRADICTED'
        with self.assertRaises(g.SemanticError) as caught:
            g._validate_review(value, content, [], False, [])
        self.assertEqual(g._repair_scope(caught.exception, content), (['content/0'], 'review-targeted'))

    def test_missing_event_without_location_explicitly_records_fallback(self):
        content = '甲到城门。乙在屋内。'
        error = g.SemanticError('missing', {'eventProblems':[{'paths':[]}]})
        self.assertEqual(g._repair_scope(error, content), (list(g._units(content)), 'all-units-unlocalized-finding'))
        error = g.SemanticError('mixed', {'eventProblems':[{'paths':['content/0']}, {'paths':[]}]})
        self.assertEqual(g._repair_scope(error, content)[1], 'all-units-unlocalized-finding')

    def test_all_explicit_rejections_share_the_single_repair(self):
        content = '甲到城门。乙在屋内。'
        value = review(content)
        for claim in value['claims']: claim['support'] = 'CONTRADICTED'
        with self.assertRaises(g.SemanticError) as caught:
            g._validate_review(value, content, [], False, [])
        self.assertEqual(g._repair_scope(caught.exception, content)[0], list(g._units(content)))

    def test_located_event_conflicts_union_paths_without_guessing(self):
        error = g.SemanticError('conflict', {'eventProblems':[{'paths':['content/1']}, {'paths':['content/1']}]})
        self.assertEqual(g._repair_scope(error, '甲到城门。乙在屋内。'), (['content/1'], 'review-targeted'))

    def test_apply_rejects_stale_candidate_and_unselected_edit(self):
        content = '甲到城门。乙在屋内。'
        contract = g._algorithms.freeze_repair_contract(content, g._units(content), ['content/1'])
        with self.assertRaisesRegex(g.GenerationError, 'unauthorized'):
            g._apply_edits(content, {'edits':[{'path':'content/0','replacement':'修改甲。'}]}, contract)
        with self.assertRaisesRegex(g.GenerationError, 'drift'):
            g._apply_edits('甲已离开。乙在屋内。', {'edits':[{'path':'content/1','replacement':'修改乙。'}]}, contract)
        self.assertEqual(g._apply_edits(content, {'edits':[{'path':'content/1','replacement':'乙进城。'}]}, contract)['content'], '甲到城门。乙进城。')

    def test_real_generation_path_keeps_frozen_repair_audit(self):
        with self.assertRaises(g.GenerationError) as caught:
            run_fixture(['{"content":"李丢丢走开了。"}'])
        self.assertEqual(caught.exception.evidence['diagnostics']['candidate']['content'], '李丢丢走开了。')
        self.assertFalse(caught.exception.evidence.get('repairContracts'))
        self.assertFalse(any(c['stage']=='repair' for c in caught.exception.evidence['calls']))

    def test_crlf_repair_preserves_untouched_bytes_and_non_bmp_text(self):
        content = '场景一：\r\n甲😀进门。\r\n\r\n乙等候。'
        units = g._units(content)
        path = next(p for p, text in units.items() if text == '乙等候。')
        contract = g._algorithms.freeze_repair_contract(content, units, [path])
        changed = g._apply_edits(content, {'edits':[{'path':path,'replacement':'乙起身。'}]}, contract)['content']
        self.assertEqual(changed.encode('utf-8'), '场景一：\r\n甲😀进门。\r\n\r\n乙起身。'.encode('utf-8'))


if __name__ == '__main__': unittest.main()
