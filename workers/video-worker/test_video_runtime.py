import unittest
from video_runtime import VideoError, generate


class VideoRuntimeTests(unittest.TestCase):
    def test_invalid_task_does_not_reach_inference(self):
        # Invalid user input must fail before creating outputs or loading weights.
        with self.assertRaises((VideoError, KeyError, ValueError)):
            generate({}, {'storage_root': '.'})


if __name__ == '__main__':
    unittest.main()
