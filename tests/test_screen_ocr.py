"""整形・画面取得の順序・コピーの回帰テスト

実行: python -m unittest discover -s tests
OCRエンジン・画面・クリップボードは使わず、代役で確認する。
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with mock.patch.dict(
    sys.modules,
    {
        "easyocr": types.ModuleType("easyocr"),
        "numpy": types.ModuleType("numpy"),
        "PIL": types.SimpleNamespace(ImageGrab=None),
    },
):
    import screen_ocr_app
    from ocr_processor import OCRProcessor


def results(*texts):
    """EasyOCR が返す (座標, 文字列, 信頼度) の形にする"""
    return [(None, text, 1.0) for text in texts]


class FormatTextTest(unittest.TestCase):
    def format(self, *texts):
        return OCRProcessor.__new__(OCRProcessor).format_text(results(*texts))

    def test_tokens_are_preserved(self):
        for text in (
            "3.14",
            "1,000",
            "1,234,567.89",
            "３．１４",
            "https://example.com/a",
            "https://example.com/a?x=1,2&y=v1.2!#top",
            "user.name@example.co.jp",
            "report.final.tar.gz",
            ".gitignore",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.format(text), text)
                if text.isascii():
                    self.assertEqual(self.format("see", text, "now"), f"see {text} now")

    def test_text_formatting(self):
        for texts, expected in (
            (("一文目です。二文目です。",), "一文目です。\n二文目です。"),
            (("一文目です。", "二文目です。"), "一文目です。\n二文目です。"),
            (("本当？！はい",), "本当？！\nはい"),
            (("「行こう。」と言った",), "「行こう。」と言った"),
            (("東京、", "大阪"), "東京、大阪"),
            (("価格は", "1,000", "円です"), "価格は1,000円です"),
            (("Hello", ",", "world", "."), "Hello, world."),
            (("First one.", "Second  one."), "First one. Second one."),
            (("https://example.com/a", "を参照"), "https://example.com/a を参照"),
            ((), ""),
        ):
            with self.subTest(texts=texts):
                self.assertEqual(self.format(*texts), expected)


class FakeText:
    def __init__(self):
        self.value = ""

    def get(self, _start, _end):
        return self.value + "\n"

    def delete(self, _start, _end):
        self.value = ""

    def insert(self, _index, text):
        self.value += text

    def config(self, **_options):
        pass


class FakeRoot:
    def __init__(self, events):
        self.events = events
        self.jobs = []
        self.clipboard = "元の内容"

    def after(self, delay, callback):
        self.jobs.append((delay, callback))

    def run_capture(self):
        (_delay, callback), = self.jobs
        self.jobs.clear()
        callback()

    def deiconify(self):
        self.events.append("restore")

    def clipboard_clear(self):
        self.clipboard = ""

    def clipboard_append(self, text):
        self.clipboard += text


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        app = screen_ocr_app.ScreenOCRApp.__new__(screen_ocr_app.ScreenOCRApp)
        app.root = FakeRoot(self.events)
        app.text_area = FakeText()
        app.status_label = mock.Mock()
        app.ocr_processor = OCRProcessor.__new__(OCRProcessor)
        app.ocr_processor.capture_screen = mock.Mock(
            side_effect=lambda *_box: self.events.append("grab") or "image"
        )
        app.ocr_processor.process_image = mock.Mock(
            side_effect=lambda _image: self.events.append("ocr") or results("3.14")
        )
        app.init_variables()
        self.app = app
        patcher = mock.patch.object(screen_ocr_app, "messagebox")
        patcher.start()
        self.addCleanup(patcher.stop)

    def select(self, end=(110, 60)):
        self.app.capture_screen = mock.Mock()
        self.app.capture_screen.destroy.side_effect = lambda: self.events.append("hide overlay")
        self.app.on_click(types.SimpleNamespace(x=10, y=20))
        self.app.on_release(types.SimpleNamespace(x=end[0], y=end[1]))
        self.app.root.run_capture()

    def copied(self):
        self.app.copy_to_clipboard()
        return self.app.root.clipboard

    def test_window_is_restored_only_after_grab(self):
        self.select()
        self.assertEqual(self.events, ["hide overlay", "grab", "restore", "ocr"])
        self.app.ocr_processor.capture_screen.assert_called_once_with(10, 20, 110, 60)

    def test_window_is_restored_when_selection_is_too_small(self):
        self.select(end=(12, 22))
        self.assertEqual(self.events, ["hide overlay", "restore"])

    def test_window_is_restored_when_grab_fails(self):
        self.app.ocr_processor.capture_screen.side_effect = OSError("grab failed")
        self.select()
        self.assertEqual(self.events, ["hide overlay", "restore"])
        self.assertEqual(self.copied(), "元の内容")

    def test_ocr_text_is_copied_unchanged(self):
        self.select()
        self.assertEqual(self.app.text_area.value, "3.14")
        self.assertEqual(self.copied(), "3.14")

    def test_result_shown_before_initialization_is_kept(self):
        self.select()
        self.app.initialization_complete()
        self.assertEqual(self.app.text_area.value, "3.14")
        self.assertEqual(self.copied(), "3.14")

    def test_error_shown_before_initialization_is_kept(self):
        self.app.ocr_processor.process_image.side_effect = RuntimeError("ocr failed")
        self.select()
        self.app.initialization_complete()
        self.assertIn("ocr failed", self.app.text_area.value)

    def test_placeholder_is_shown_when_nothing_was_captured(self):
        self.app.initialization_complete()
        self.assertEqual(self.app.text_area.value, screen_ocr_app.PLACEHOLDER_TEXT)

    def test_clipboard_is_kept_without_ocr_text(self):
        self.assertEqual(self.copied(), "元の内容")
        self.app.initialization_complete()
        self.assertEqual(self.copied(), "元の内容")

        for name, outcome in (
            ("not found", {"return_value": []}),
            ("blank", {"return_value": results(" ")}),
            ("error", {"side_effect": RuntimeError("ocr failed")}),
        ):
            with self.subTest(name=name):
                self.app.root.jobs.clear()
                self.app.ocr_processor.process_image = mock.Mock(**outcome)
                self.select()
                self.assertTrue(self.app.text_area.value)
                self.assertEqual(self.copied(), "元の内容")


if __name__ == "__main__":
    unittest.main()
