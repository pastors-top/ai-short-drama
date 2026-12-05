"""分镜 prompt 构造器：六段齐全、排除项去重、非法入参报错、十州长度上限。"""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 目录名 local-worker 含连字符，不能直接 import，按路径加载（同 test_tts_ming.py 的写法）。
spec = importlib.util.spec_from_file_location('shot_prompt', HERE / 'shot_prompt.py')
shot_prompt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shot_prompt)

JI_VISUAL = '天没亮，巷子里一层薄雪被踩实，土墙剥落，墙根发绿，远处堤上柳枝挂着霜。'


class ShotPromptTests(unittest.TestCase):
    def test_jizhou_six_segments(self):
        """冀州 + 大远景，六要素逐项断言。"""
        text = shot_prompt.build(
            region='冀州', shot_type='大远景，固定，俯 15°', visual=JI_VISUAL)
        self.assertIn('Photorealistic live-action film still', text)  # 风格句片段
        self.assertIn('cinema camera', text)
        self.assertIn('natural film grain', text)
        self.assertIn('low saturation', text)
        self.assertIn('everything weathered and dusty', text)
        self.assertIn('Tang dynasty era', text)                       # 时代锚
        self.assertIn('Ji Prefecture', text)
        self.assertIn('Extreme wide shot', text)                      # 构图句·景别
        self.assertIn('locked-off static camera', text)               # 构图句·机位
        self.assertIn('horizontal 16:9', text)
        self.assertIn('24 fps', text)
        self.assertIn('rammed earth walls', text)                     # 逐件细节
        self.assertIn('low grey tile roofs', text)
        self.assertIn('river levee market street', text)
        self.assertIn('willow', text)
        self.assertIn('muddy ground', text)
        self.assertIn('dust haze', text)
        self.assertIn('Hard 45-degree', text)                         # 光影
        self.assertIn('wind from the northwest', text)
        self.assertIn('Avoid:', text)                                 # 禁止项
        self.assertIn('No text, no watermark.', text)
        self.assertNotIn('画面', text)
        self.assertFalse(any('\u4e00' <= ch <= '\u9fff' for ch in text),
                         'prompt must stay English: %r' % text)

    def test_extra_avoid_is_deduplicated(self):
        """extra_avoid=('people',) 追加后 people 只出现一次。"""
        text = shot_prompt.build(
            region='冀州', shot_type='中景，固定', visual=JI_VISUAL,
            extra_avoid=('people',))
        self.assertEqual(text.count('people'), 1)
        self.assertIn('people', text)

    def test_base_avoid_has_no_scene_dependent_items(self):
        """默认输出的禁止项里不得出现场景相关词（09 §9.0：由调用方按镜头给）。"""
        text = shot_prompt.build(
            region='冀州', shot_type='大远景，固定，俯 15°', visual=JI_VISUAL)
        self.assertNotIn('people', text)
        self.assertNotIn('sunlight', text)
        self.assertNotIn('warm colors', text)
        self.assertNotIn('clean snow', text)

    def test_scene_dependent_avoid_is_opt_in(self):
        """extra_avoid=('sunlight','people') 时两项都进 Avoid 段。"""
        text = shot_prompt.build(
            region='冀州', shot_type='中景，固定', visual=JI_VISUAL,
            extra_avoid=('sunlight', 'people'))
        avoid_segment = text.split('Avoid:', 1)[1]
        self.assertIn('sunlight', avoid_segment)
        self.assertIn('people', avoid_segment)

    def test_explicit_portrait_aspect(self):
        """显式传入 aspect='9:16' 时方向判为 vertical。"""
        text = shot_prompt.build(
            region='冀州', shot_type='中景，固定', visual=JI_VISUAL,
            aspect='9:16')
        self.assertIn('vertical 9:16', text)
        self.assertNotIn('horizontal', text)

    def test_invalid_aspect_raises(self):
        """非法 aspect 抛 ValueError。"""
        with self.assertRaises(ValueError):
            shot_prompt.build(region='冀州', shot_type='中景', visual=JI_VISUAL,
                              aspect='bad')

    def test_unknown_region_raises(self):
        with self.assertRaises(ValueError):
            shot_prompt.build(region='雍州', shot_type='中景', visual=JI_VISUAL)

    def test_unsupported_style_raises(self):
        with self.assertRaises(ValueError):
            shot_prompt.build(region='冀州', shot_type='中景', visual=JI_VISUAL,
                              style='donghua')

    def test_all_regions_are_anchored_and_bounded(self):
        """十州各跑一次：含 Tang dynasty era 且长度 < 1600。"""
        for region in shot_prompt.REGION_EN:
            with self.subTest(region=region):
                text = shot_prompt.build(
                    region=region, shot_type='大远景，固定，俯 15°', visual=JI_VISUAL)
                self.assertIn('Tang dynasty era', text)
                self.assertLess(len(text), 1600, '%s len=%d' % (region, len(text)))


if __name__ == '__main__':
    unittest.main()
