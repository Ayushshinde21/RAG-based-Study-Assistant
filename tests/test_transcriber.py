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


class _RecordingModel:
    """Fake WhisperModel that records the keyword arguments of every transcribe call."""

    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        segment = types.SimpleNamespace(start=0.0, end=1.0, text=" hello ")
        return iter([segment]), types.SimpleNamespace(language="en")


class TestWhisperOptions(unittest.TestCase):
    def _import_transcriber(self, env=None, model_factory=None):
        fake_fw = types.ModuleType("faster_whisper")
        fake_fw.WhisperModel = model_factory or (lambda *a, **k: _RecordingModel())
        patcher = mock.patch.dict(sys.modules, {"faster_whisper": fake_fw})
        patcher.start()
        self.addCleanup(patcher.stop)
        env_patch = mock.patch.dict(os.environ, env or {})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        sys.modules.pop("utils.transcriber", None)
        self.addCleanup(lambda: sys.modules.pop("utils.transcriber", None))
        import utils.transcriber as t
        return t

    def test_loop_prevention_is_on_by_default(self):
        t = self._import_transcriber({"WHISPER_CONDITION_ON_PREVIOUS_TEXT": "", "WHISPER_REPETITION_PENALTY": "", "WHISPER_NO_REPEAT_NGRAM_SIZE": ""})
        audio = np.ones(16000, dtype=np.float32)
        segments = t.transcribe_english_segments("unused.wav", audio=audio, language="hi", task="translate")
        self.assertEqual(segments, [{"start": 0.0, "end": 1.0, "text": "hello"}])
        call = t.model.calls[0]
        self.assertIs(call["condition_on_previous_text"], False)
        self.assertNotIn("repetition_penalty", call)
        self.assertNotIn("no_repeat_ngram_size", call)
        self.assertEqual((call["language"], call["task"], call["vad_filter"]), ("hi", "translate", True))

    def test_options_can_be_changed_from_the_environment(self):
        t = self._import_transcriber({
            "WHISPER_CONDITION_ON_PREVIOUS_TEXT": "1",
            "WHISPER_REPETITION_PENALTY": "1.1",
            "WHISPER_NO_REPEAT_NGRAM_SIZE": "4",
        })
        options = t._whisper_options(t.model.transcribe)
        self.assertEqual(options, {"condition_on_previous_text": True, "repetition_penalty": 1.1, "no_repeat_ngram_size": 4})

    def test_invalid_values_are_ignored_and_unsupported_options_are_dropped(self):
        t = self._import_transcriber({"WHISPER_REPETITION_PENALTY": "fast", "WHISPER_NO_REPEAT_NGRAM_SIZE": "3"})

        def older_version(audio, language=None, no_repeat_ngram_size=0):
            pass

        self.assertEqual(t._whisper_options(older_version), {"no_repeat_ngram_size": 3})
        self.assertEqual(t._whisper_options(lambda audio: None), {})

    def test_the_vad_retry_also_uses_the_options(self):
        t = self._import_transcriber()
        empty_then_speech = [iter([]), iter([types.SimpleNamespace(start=0, end=1, text="x")])]
        t.model.transcribe = lambda audio, **kwargs: (t.model.calls.append(kwargs) or (empty_then_speech.pop(0), None))
        t.transcribe_english_segments("unused.wav", audio=np.ones(16000, dtype=np.float32))
        self.assertEqual([c["vad_filter"] for c in t.model.calls], [True, False])
        self.assertTrue(all(c["condition_on_previous_text"] is False for c in t.model.calls))

    def test_model_size_device_and_precision_come_from_the_environment(self):
        created = []
        factory = lambda *a, **k: created.append((a, k)) or _RecordingModel()
        self._import_transcriber({"WHISPER_MODEL": "medium", "WHISPER_DEVICE": "cuda", "WHISPER_COMPUTE_TYPE": "float16"}, factory)
        self.assertEqual(created, [(("medium",), {"device": "cuda", "compute_type": "float16"})])

    def test_defaults_are_unchanged_when_nothing_is_set(self):
        created = []
        factory = lambda *a, **k: created.append((a, k)) or _RecordingModel()
        self._import_transcriber({"WHISPER_MODEL": "", "WHISPER_DEVICE": "", "WHISPER_COMPUTE_TYPE": ""}, factory)
        self.assertEqual(created, [(("small",), {"device": "cpu", "compute_type": "int8"})])


if __name__ == "__main__":
    unittest.main()