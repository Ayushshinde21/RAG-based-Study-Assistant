import os
import math
import inspect
import tempfile
import subprocess
import numpy as np
from faster_whisper import WhisperModel

# Model size, device and precision can be changed from .env without editing code.
# "small" on CPU with int8 stays the default; "medium" translates Hindi noticeably
# better but is several times slower on CPU.
model = WhisperModel(
    os.getenv("WHISPER_MODEL", "").strip() or "small",
    device=os.getenv("WHISPER_DEVICE", "").strip() or "cpu",
    compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "").strip() or "int8",
)

# BatchedInferencePipeline (faster-whisper >= 1.1) batches audio segments and
# skips silence via VAD instead of decoding the whole file frame-by-frame —
# typically 2-4x faster than the plain model on CPU for lecture-style audio.
# Fall back to the plain model on older faster-whisper versions.
try:
    from faster_whisper import BatchedInferencePipeline
    batched_model = BatchedInferencePipeline(model=model)
except ImportError:
    batched_model = None


def _whisper_options(transcribe_fn) -> dict:
    """Decoding options that reduce Whisper's repetition-loop hallucinations.

    By default each stretch of audio is decoded without conditioning on the text before
    it (condition_on_previous_text=False). Conditioning is the usual way a model gets
    stuck repeating one sentence for minutes. Optional extra controls stay off unless set:
      WHISPER_CONDITION_ON_PREVIOUS_TEXT=1  restore faster-whisper's default behaviour
      WHISPER_REPETITION_PENALTY=1.1        penalise repeated tokens
      WHISPER_NO_REPEAT_NGRAM_SIZE=4        forbid repeating any n-gram within a segment
    Options the installed faster-whisper version does not accept are dropped.
    """
    flag = os.getenv("WHISPER_CONDITION_ON_PREVIOUS_TEXT", "0").strip().lower()
    options = {"condition_on_previous_text": flag in {"1", "true", "yes", "on"}}
    for env_name, key, cast in (
        ("WHISPER_REPETITION_PENALTY", "repetition_penalty", float),
        ("WHISPER_NO_REPEAT_NGRAM_SIZE", "no_repeat_ngram_size", int),
    ):
        raw = os.getenv(env_name, "").strip()
        if raw:
            try:
                options[key] = cast(raw)
            except ValueError:
                print(f"Ignoring invalid {env_name}={raw!r}")
    try:
        parameters = inspect.signature(transcribe_fn).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return options
    return {key: value for key, value in options.items() if key in parameters}


def load_audio(audio_path: str, sr: int = 16000) -> np.ndarray:
    """
    Decode any audio file to 16 kHz mono float32 with the ffmpeg binary.
    Passing this array to Whisper avoids faster-whisper's own PyAV decoder, which
    crashes ("open() got an unexpected keyword argument 'metadata_errors'") when
    the installed `av` version doesn't match faster-whisper.
    """
    cmd = ["ffmpeg", "-nostdin", "-threads", "0", "-i", audio_path,
           "-f", "s16le", "-ac", "1", "-ar", str(sr), "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise RuntimeError("ffmpeg was not found. Install ffmpeg and make sure it is on your PATH.")
    except subprocess.CalledProcessError as e:
        raise RuntimeError("Could not decode the audio: " + e.stderr.decode(errors="ignore")[-300:])
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def load_audio_window(audio_path: str, start_seconds: float = 0, duration_seconds: float = 30, sr: int = 16000) -> np.ndarray:
    """Decode only a small time window so language detection does not load hours of audio."""
    cmd = [
        "ffmpeg", "-nostdin", "-threads", "0", "-ss", str(max(0, start_seconds)),
        "-i", audio_path, "-t", str(max(1, duration_seconds)), "-f", "s16le",
        "-ac", "1", "-ar", str(sr), "-",
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise RuntimeError("ffmpeg was not found. Install ffmpeg and make sure it is on your PATH.")
    except subprocess.CalledProcessError as e:
        raise RuntimeError("Could not decode an audio sample: " + e.stderr.decode(errors="ignore")[-300:])
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def detect_language(audio_path: str, audio=None) -> str:
    sample = audio if audio is not None else load_audio_window(audio_path, 0, 30)
    if not len(sample):
        raise RuntimeError("Could not read audio from the beginning of this recording.")
    _, info = model.transcribe(sample, beam_size=1)
    detected = info.language
    print(f"🌐 Detected language: {detected}")
    return detected


def transcribe_english(audio_path: str) -> str:
    """Back-compat: plain text only, no timestamps."""
    segments = transcribe_english_segments(audio_path)
    return " ".join(s["text"] for s in segments).strip()


def transcribe_english_segments(
    audio_path: str,
    audio=None,
    language: str = "en",
    task: str = "transcribe",
) -> list[dict]:
    """
    Same as transcribe_english but keeps each segment's start/end time —
    Whisper returns these for free, we just weren't keeping them before.
    Needed so chat answers can cite "see 14:32" instead of just quoting text.
    """
    if audio is None:
        audio = load_audio(audio_path)
    if batched_model is not None:
        print(f"📝 Processing audio with Whisper (language={language}, task={task}, batched + VAD)...")
        segments, _ = batched_model.transcribe(
            audio, language=language, task=task, vad_filter=True, batch_size=16,
            **_whisper_options(batched_model.transcribe),
        )
    else:
        print(f"📝 Processing audio with Whisper (language={language}, task={task})...")
        segments, _ = model.transcribe(
            audio, language=language, task=task, vad_filter=True,
            **_whisper_options(model.transcribe),
        )

    def _collect(segs):
        return [
            {"start": seg.start, "end": seg.end, "text": seg.text.strip()}
            for seg in segs if seg.text.strip()
        ]

    result = _collect(segments)
    if not result:
        # The silence filter (VAD) can wrongly discard everything on quiet or
        # music-heavy audio. Retry once with it off before giving up.
        print("⚠️ No speech found with VAD on. Retrying without VAD...")
        segments, _ = model.transcribe(
            audio, language=language, task=task, vad_filter=False,
            **_whisper_options(model.transcribe),
        )
        result = _collect(segments)
    total_chars = sum(len(s["text"]) for s in result)
    print(f"✅ Transcription done! ({total_chars} characters, {len(result)} segments)")
    return result


def transcribe_hindi(audio_path: str) -> str:
    """Back-compat: translate Hindi speech to English with local Whisper."""
    segments = transcribe_hindi_segments(audio_path)
    return " ".join(s["text"] for s in segments).strip()


def transcribe_hindi_segments(audio_path: str, progress_callback=None) -> list[dict]:
    """Translate Hindi audio to English locally with faster-whisper timestamps."""
    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    duration = _get_audio_duration(audio_path)
    if duration < 1:
        raise RuntimeError(
            f"The audio file contains no usable audio ({duration:.1f} seconds). "
            "The download was probably incomplete. Try again or upload the file."
        )

    _report_progress(progress_callback, "Translating Hindi speech to English locally with Whisper")
    return _transcribe_english_in_chunks(
        audio_path, duration, progress_callback, language="hi", task="translate"
    )


def _get_audio_duration(audio_path: str) -> float:
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", audio_path,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        raise RuntimeError("ffprobe was not found. Install ffmpeg and make sure ffprobe is on your PATH.")
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or "").strip()[-300:]
        raise RuntimeError("Could not read the audio duration with ffprobe. " + detail)

    try:
        duration = float(result.stdout.strip())
    except ValueError:
        raise RuntimeError("ffprobe did not return a valid audio duration.")
    if not math.isfinite(duration) or duration < 0:
        raise RuntimeError("ffprobe returned an invalid audio duration.")
    return duration


def _split_audio(audio_path: str, output_dir: str, chunk_duration: int = 25, progress_callback=None):
    duration = _get_audio_duration(audio_path)

    if duration <= 30:
        return [audio_path]

    print(
        f"🎧 Audio duration: {duration:.1f} seconds. "
        f"Splitting into {chunk_duration}-second chunks..."
    )

    os.makedirs(output_dir, exist_ok=True)

    total_chunks = math.ceil(duration / chunk_duration)
    chunk_paths = []

    for i in range(total_chunks):
        start = i * chunk_duration
        output_path = os.path.join(
            output_dir,
            f"chunk_{i + 1:04d}.mp3"
        )

        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-ss",
                    str(start),
                    "-i",
                    audio_path,
                    "-t",
                    str(chunk_duration),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "64k",
                    output_path,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
            )
        except FileNotFoundError:
            raise RuntimeError("ffmpeg was not found. Install ffmpeg and make sure it is on your PATH.")
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip()[-300:]
            raise RuntimeError(
                f"FFmpeg could not prepare audio segment {i + 1} of {total_chunks}. {detail}"
            ) from exc

        chunk_paths.append(output_path)
        progress_interval = max(1, total_chunks // 20)
        if progress_callback is not None and ((i + 1) % progress_interval == 0 or i + 1 == total_chunks):
            try:
                progress_callback(f"Preparing audio segments {i + 1} of {total_chunks}")
            except Exception:
                pass

    print(f"✂️ Created {len(chunk_paths)} audio chunks")

    return chunk_paths


def transcribe(audio_path: str) -> str:
    """Back-compat: plain text only, no timestamps."""
    segments = transcribe_with_timestamps(audio_path)
    return " ".join(s["text"] for s in segments).strip()


def _report_progress(progress_callback, message: str):
    if progress_callback is not None:
        try:
            progress_callback(message)
        except Exception:
            pass


def _transcribe_english_in_chunks(
    audio_path: str,
    duration: float,
    progress_callback=None,
    language: str = "en",
    task: str = "transcribe",
) -> list[dict]:
    """Transcribe long recordings in small windows to keep peak memory bounded."""
    try:
        chunk_seconds = int(os.getenv("WHISPER_CHUNK_SECONDS", "300"))
    except ValueError:
        chunk_seconds = 300
    chunk_seconds = max(60, min(chunk_seconds, 900))

    if duration <= chunk_seconds:
        action = "Translating lecture to English" if task == "translate" else "Transcribing lecture"
        _report_progress(progress_callback, action)
        audio = load_audio(audio_path)
        try:
            return transcribe_english_segments(
                audio_path, audio, language=language, task=task
            )
        finally:
            del audio
            import gc
            gc.collect()

    with tempfile.TemporaryDirectory(prefix="whisper_chunks_") as temp_dir:
        chunk_paths = _split_audio(audio_path, temp_dir, chunk_duration=chunk_seconds, progress_callback=progress_callback)
        if not chunk_paths:
            raise RuntimeError("Could not split the recording into transcription windows.")

        all_segments = []
        total = len(chunk_paths)
        for index, chunk_path in enumerate(chunk_paths):
            _report_progress(
                progress_callback,
                f"Transcribing audio window {index + 1} of {total} ({(index * chunk_seconds) // 60}-{min(((index + 1) * chunk_seconds), duration) // 60} min)",
            )
            chunk_segments = transcribe_english_segments(
                chunk_path, language=language, task=task
            )
            offset = index * chunk_seconds
            for segment in chunk_segments:
                all_segments.append({
                    "start": float(segment["start"]) + offset,
                    "end": float(segment["end"]) + offset,
                    "text": segment["text"],
                })
            del chunk_segments
            import gc
            gc.collect()

        return all_segments


def transcribe_with_timestamps(audio_path: str, progress_callback=None) -> list[dict]:
    """
    Transcribe a recording without loading its full decoded audio into memory.
    Returns timestamped segments, including offsets for long audio windows.
    """
    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    duration = _get_audio_duration(audio_path)
    if duration < 1:
        raise RuntimeError(
            f"The audio file contains no usable audio ({duration:.1f} seconds). "
            "The download was probably incomplete. Try again or upload the file."
        )

    sample = load_audio_window(audio_path, 0, min(30, duration))
    peak = float(np.abs(sample).max()) if len(sample) else 0.0
    if peak < 0.001 and duration > 30:
        sample_starts = sorted({min(60.0, max(0.0, duration - 30.0)), max(0.0, duration / 2 - 15.0)})
        for sample_start in sample_starts:
            candidate = load_audio_window(audio_path, sample_start, min(30, duration - sample_start))
            candidate_peak = float(np.abs(candidate).max()) if len(candidate) else 0.0
            if candidate_peak > peak:
                sample, peak = candidate, candidate_peak
            else:
                del candidate
            if peak >= 0.001:
                break
    print(f"🔊 Audio: {duration:.1f}s long, detection-sample peak {peak:.3f}")
    if not len(sample):
        raise RuntimeError("The audio track could not be decoded. Try another video or upload the recording again.")
    if peak < 0.001:
        raise RuntimeError("The sampled audio appears silent. Check that the recording contains audible speech.")

    lang = detect_language(audio_path, sample)
    del sample
    import gc
    gc.collect()

    if lang == "hi":
        _report_progress(
            progress_callback,
            "Translating Hindi speech to English locally with Whisper",
        )
        return _transcribe_english_in_chunks(
            audio_path, duration, progress_callback, language="hi", task="translate"
        )

    if lang == "en":
        return _transcribe_english_in_chunks(
            audio_path, duration, progress_callback, language="en", task="transcribe"
        )

    _report_progress(
        progress_callback,
        f"Translating detected {lang} speech to English with local Whisper",
    )
    return _transcribe_english_in_chunks(
        audio_path, duration, progress_callback, language=lang, task="translate"
    )


def format_timestamp(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def save_transcript(segments, audio_path: str) -> str:
    """
    Writes one timestamped line per segment, e.g. "[05:20] ...text...".
    core/chunker.py parses this format so every chunk can keep an
    approximate start time. Accepts a plain string too (old call signature)
    for backward compatibility — in that case no timestamps are written.
    """
    os.makedirs("transcripts", exist_ok=True)

    base = os.path.splitext(os.path.basename(audio_path))[0]
    output_path = os.path.join("transcripts", f"{base}.txt")

    if isinstance(segments, str):
        content = segments
    else:
        content = "\n".join(
            f"[{format_timestamp(s['start'])}] {s['text']}"
            for s in segments if s.get("text", "").strip()
        )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"💾 Transcript saved: {output_path}")

    return output_path