import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np


class FakeModel:
    """Stands in for faster_whisper.WhisperModel so no model is downloaded."""

    def transcribe(self, audio, **kwargs):
        return iter([]), types.SimpleNamespace(language="en")


class TestTranscribeRouting(unittest.TestCase):
    def setUp(self):
        fake_fw = types.ModuleType("faster_whisper")
        fake_fw.WhisperModel = lambda *a, **k: FakeModel()
        patcher = mock.patch.dict(sys.modules, {"faster_whisper": fake_fw})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("utils.transcriber", None)
        import utils.transcriber as t
        self.t = t
        self.addCleanup(lambda: sys.modules.pop("utils.transcriber", None))
        self.audio = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        self.audio.close()
        self.addCleanup(lambda: os.path.exists(self.audio.name) and os.remove(self.audio.name))

    def test_plain_transcribe_joins_timestamped_text(self):
        with mock.patch.object(self.t, "transcribe_with_timestamps", return_value=[
            {"start": 0, "end": 1, "text": "hello"},
            {"start": 1, "end": 2, "text": "world"},
        ]):
            self.assertEqual(self.t.transcribe(self.audio.name), "hello world")

    def test_hindi_always_uses_local_whisper_even_if_sarvam_key_is_set(self):
        expected = [{"start": 0, "end": 20, "text": "translated locally"}]
        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "stale-paid-key"}), \
             mock.patch.object(self.t, "_get_audio_duration", return_value=60), \
             mock.patch.object(self.t, "load_audio_window", return_value=np.ones(16000, dtype=np.float32)), \
             mock.patch.object(self.t, "detect_language", return_value="hi"), \
             mock.patch.object(self.t, "_transcribe_english_in_chunks", return_value=expected) as local_translate:
            result = self.t.transcribe_with_timestamps(self.audio.name)
        self.assertEqual(result, expected)
        local_translate.assert_called_once_with(
            self.audio.name, 60, None, language="hi", task="translate"
        )

    def test_other_language_uses_local_whisper_translation_task(self):
        expected = [{"start": 0, "end": 1, "text": "translated to English"}]
        with mock.patch.object(self.t, "_get_audio_duration", return_value=720), \
             mock.patch.object(self.t, "load_audio_window", return_value=np.ones(16000, dtype=np.float32)), \
             mock.patch.object(self.t, "detect_language", return_value="fr"), \
             mock.patch.object(self.t, "_transcribe_english_in_chunks", return_value=expected) as translate:
            result = self.t.transcribe_with_timestamps(self.audio.name)
        self.assertEqual(result, expected)
        translate.assert_called_once_with(
            self.audio.name, 720, None, language="fr", task="translate"
        )

    def test_english_uses_transcription_task(self):
        expected = [{"start": 0, "end": 1, "text": "English transcript"}]
        with mock.patch.object(self.t, "_get_audio_duration", return_value=60), \
             mock.patch.object(self.t, "load_audio_window", return_value=np.ones(16000, dtype=np.float32)), \
             mock.patch.object(self.t, "detect_language", return_value="en"), \
             mock.patch.object(self.t, "_transcribe_english_in_chunks", return_value=expected) as transcribe:
            result = self.t.transcribe_with_timestamps(self.audio.name)
        self.assertEqual(result, expected)
        transcribe.assert_called_once_with(
            self.audio.name, 60, None, language="en", task="transcribe"
        )

    def test_hindi_uses_local_whisper_when_no_provider_key_is_configured(self):
        expected = [{"start": 0, "end": 1, "text": "Hindi speech translated to English"}]
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(self.t, "_get_audio_duration", return_value=60), \
             mock.patch.object(self.t, "load_audio_window", return_value=np.ones(16000, dtype=np.float32)), \
             mock.patch.object(self.t, "detect_language", return_value="hi"), \
             mock.patch.object(self.t, "_transcribe_english_in_chunks", return_value=expected) as translate:
            result = self.t.transcribe_with_timestamps(self.audio.name)
        self.assertEqual(result, expected)
        translate.assert_called_once_with(
            self.audio.name, 60, None, language="hi", task="translate"
        )

    def test_hindi_compatibility_helper_uses_local_whisper(self):
        expected = [{"start": 0, "end": 20, "text": "translated locally"}]
        with mock.patch.object(self.t.os.path, "exists", return_value=True), \
             mock.patch.object(self.t, "_get_audio_duration", return_value=60), \
             mock.patch.object(self.t, "_transcribe_english_in_chunks", return_value=expected) as translate:
            result = self.t.transcribe_hindi_segments(self.audio.name)
        self.assertEqual(result, expected)
        translate.assert_called_once_with(
            self.audio.name, 60, None, language="hi", task="translate"
        )

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.t.transcribe("does_not_exist.mp3")

    def test_silent_sample_raises(self):
        with mock.patch.object(self.t, "_get_audio_duration", return_value=10), \
             mock.patch.object(self.t, "load_audio_window", return_value=np.zeros(16000, dtype=np.float32)):
            with self.assertRaisesRegex(RuntimeError, "sampled audio appears silent"):
                self.t.transcribe_with_timestamps(self.audio.name)


if __name__ == "__main__":
    unittest.main()
