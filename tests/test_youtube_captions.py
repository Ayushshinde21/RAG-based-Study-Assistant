"""Tests for the YOUTUBE_CAPTIONS switch in utils/audio_processor.download_youtube_captions.

yt-dlp is replaced by a fake, so nothing is downloaded and no network is needed."""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

VTT = (
    "WEBVTT\n\n"
    "00:00:01.000 --> 00:00:03.000\nHello and welcome to the lecture\n\n"
    "00:00:03.000 --> 00:00:06.000\nToday we study gradient descent\n"
)


class FakeYoutubeDL:
    """Writes a caption file like yt-dlp would; `human_only` mimics a video with no auto captions."""
    created = []
    human_only = False
    info = {"title": "Fake lecture", "id": "abc"}

    def __init__(self, options):
        self.options = options
        FakeYoutubeDL.created.append(options)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        wants_auto = self.options.get("writeautomaticsub")
        if wants_auto or FakeYoutubeDL.human_only:
            folder = os.path.dirname(self.options["outtmpl"])
            Path(folder, "abc.en.vtt").write_text(VTT, encoding="utf-8")
        return dict(FakeYoutubeDL.info)


class TestYoutubeCaptionsMode(unittest.TestCase):
    def setUp(self):
        import utils.audio_processor as audio
        self.audio = audio
        FakeYoutubeDL.created = []
        FakeYoutubeDL.human_only = False
        FakeYoutubeDL.info = {"title": "Fake lecture", "id": "abc"}
        patcher = mock.patch.object(audio.yt_dlp, "YoutubeDL", FakeYoutubeDL)
        patcher.start()
        self.addCleanup(patcher.stop)
        for helper in ("_get_cookie_file", "_get_proxy"):
            p = mock.patch.object(audio, helper, return_value=None)
            p.start()
            self.addCleanup(p.stop)

    def run_mode(self, mode):
        env = {} if mode is None else {"YOUTUBE_CAPTIONS": mode}
        output = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(output):
            if mode is None:
                os.environ.pop("YOUTUBE_CAPTIONS", None)
            result = self.audio.download_youtube_captions("https://youtu.be/abc")
        return result, output.getvalue()

    def test_default_uses_human_and_auto_captions_as_before(self):
        result, _ = self.run_mode(None)
        self.assertIsNotNone(result)
        segments, title = result
        self.assertEqual(title, "Fake lecture")
        self.assertGreaterEqual(len(segments), 2)
        self.assertTrue(FakeYoutubeDL.created[0]["writeautomaticsub"])
        self.assertTrue(FakeYoutubeDL.created[0]["writesubtitles"])

    def test_manual_mode_never_asks_for_auto_generated_captions(self):
        result, log = self.run_mode("manual")
        self.assertIsNone(result, "with no human-written captions the audio must be transcribed instead")
        self.assertTrue(all(not options["writeautomaticsub"] for options in FakeYoutubeDL.created))
        self.assertTrue(all(options["writesubtitles"] for options in FakeYoutubeDL.created))
        self.assertIn("no human-written English captions", log)

    def test_manual_mode_still_uses_human_written_captions(self):
        FakeYoutubeDL.human_only = True
        result, _ = self.run_mode("manual")
        self.assertIsNotNone(result)
        self.assertEqual(result[1], "Fake lecture")

    def test_off_mode_skips_yt_dlp_entirely(self):
        result, log = self.run_mode("off")
        self.assertIsNone(result)
        self.assertEqual(FakeYoutubeDL.created, [])
        self.assertIn("YOUTUBE_CAPTIONS=off", log)

    def test_unknown_values_fall_back_to_auto(self):
        result, _ = self.run_mode("sometimes")
        self.assertIsNotNone(result)
        self.assertTrue(FakeYoutubeDL.created[0]["writeautomaticsub"])

    def test_value_is_case_and_space_insensitive(self):
        result, _ = self.run_mode("  OFF ")
        self.assertIsNone(result)

    def test_auto_mode_warns_when_english_captions_are_translated_from_hindi(self):
        FakeYoutubeDL.info = {"title": "Hindi lecture", "id": "abc",
                              "automatic_captions": {"hi-orig": [{}], "en": [{}]}}
        result, log = self.run_mode("auto")
        self.assertIsNotNone(result, "default behaviour is unchanged: the captions are still used")
        self.assertIn("machine-translated from hi speech", log)
        self.assertIn("YOUTUBE_CAPTIONS=manual", log)

    def test_no_warning_for_english_speech(self):
        FakeYoutubeDL.info = {"title": "English lecture", "id": "abc",
                              "automatic_captions": {"en-orig": [{}], "en": [{}]}}
        _, log = self.run_mode("auto")
        self.assertNotIn("machine-translated", log)


if __name__ == "__main__":
    unittest.main()
