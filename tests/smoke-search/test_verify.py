import unittest

from verify import frames


class FrameTests(unittest.TestCase):
    def test_partial_frames_and_utf8(self):
        wire = 'event: packages\ndata: 日本\n\ndata: hello\n\n'.encode()
        self.assertEqual(list(frames([wire[i:i + 1] for i in range(len(wire))])), [
            ("packages", "日本"), ("message", "hello"),
        ])

    def test_truncated_frame_fails(self):
        with self.assertRaisesRegex(AssertionError, "EOF"):
            list(frames([b"event: done\ndata: [DONE]\n"]))

    def test_bad_line_fails(self):
        with self.assertRaisesRegex(AssertionError, "unexpected"):
            list(frames([b"invalid\n\n"]))


if __name__ == "__main__":
    unittest.main()
