import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('video_episode_pipeline', Path(__file__).resolve().parents[2] / 'workers/reference-worker/video_episode_pipeline.py')
video = importlib.util.module_from_spec(spec)
spec.loader.exec_module(video)


class VideoEpisodeContractTest(unittest.TestCase):
    def test_codepoint_ranges_and_ordered_coverage(self):
        snapshot = {'videoUnits': [{'unitId': 'a', 'referenceId': 'r', 'start': 0, 'end': 2, 'text': '😀甲'},
                                   {'unitId': 'b', 'referenceId': 'r', 'start': 2, 'end': 3, 'text': '乙'}]}
        video.validate_input('REFERENCE_VIDEO_BEATS', snapshot)
        video.validate_output('REFERENCE_VIDEO_BEATS', snapshot, {'content': {'beats': [{'unitId': 'a', 'summary': '甲'}, {'unitId': 'b', 'summary': '乙'}]}})
        with self.assertRaises(ValueError):
            video.validate_output('REFERENCE_VIDEO_BEATS', snapshot, {'content': {'beats': [{'unitId': 'b', 'summary': '乙'}, {'unitId': 'a', 'summary': '甲'}]}})
        snapshot['videoUnits'][0]['end'] = 3
        with self.assertRaises(ValueError): video.validate_input('REFERENCE_VIDEO_BEATS', snapshot)

    def test_plan_boundaries_cover_ordered_beats(self):
        snapshot = {'videoBeats': [{'unitId': str(i), 'summary': '剧情'} for i in range(4)], 'targetSeconds': 120}
        video.validate_input('REFERENCE_VIDEO_PLAN', snapshot)
        def episode(end): return {'endUnitId': end, 'title': '标题', 'summary': '剧情'}
        video.validate_output('REFERENCE_VIDEO_PLAN', snapshot, {'content': {'episodes': [episode('1'), episode('3')]}})
        for ends in [('2',), ('2', '1', '3'), ('3', '3'), ('missing', '3')]:
            with self.subTest(ends=ends), self.assertRaises(ValueError):
                video.validate_output('REFERENCE_VIDEO_PLAN', snapshot, {'content': {'episodes': [episode(end) for end in ends]}})

    def test_budget_auto_partitions_without_truncation(self):
        import json
        units = [{'unitId': str(i), 'referenceId': 'r', 'start': 1500*i, 'end': 1500*(i+1), 'text': '😀' * 1500} for i in range(8)]
        schema_bytes = len(json.dumps(video.schema('REFERENCE_VIDEO_BEATS'), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8'))
        pending, seen = list(units), []
        while pending:
            count = video.fitting_prefix('REFERENCE_VIDEO_BEATS', {'videoUnits': pending}, 12000, 32768, 2048, schema_bytes)
            self.assertGreater(count, 0)
            seen.extend(pending[:count]); del pending[:count]
        self.assertEqual(seen, units)
        self.assertLess(video.fitting_prefix('REFERENCE_VIDEO_BEATS', {'videoUnits': units}, 12000, 32768, 2048, schema_bytes), 8)

    def test_script_state_chain_and_citations(self):
        prior = [{'entity': '钥匙', 'attribute': 'possession', 'after': '甲', 'sourceVersionId': 'v1'}]
        units = {'content/0': '甲把钥匙交给乙。', 'content/1': '乙收起钥匙。'}
        transition = {'entity': '钥匙', 'attribute': 'possession', 'before': '甲', 'after': '乙', 'unitId': 'content/0', 'causeUnitId': 'content/0'}
        memory = video.validate_state_review({'states': [transition]}, units, prior)
        self.assertEqual(memory[0]['after'], '乙')
        self.assertEqual(video.validate_state_review({'states': []}, units, prior), prior)
        for changes in ({'before': '丙'}, {'unitId': 'missing'}, {'causeUnitId': 'content/1'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                video.validate_state_review({'states': [dict(transition, **changes)]}, units, prior)
        with self.assertRaises(ValueError):
            video.validate_state_review({'states': [transition]}, {'content/0': '甲说：“钥匙给你。”'}, prior)

if __name__ == '__main__': unittest.main()
