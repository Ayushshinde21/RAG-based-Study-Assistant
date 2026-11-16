# Phase 5 — Part 3: Audio and Video Ingestion Reliability

## Current transcription provider behavior

- Hindi speech is always processed by the locally hosted `faster-whisper` model with `language="hi"` and `task="translate"`, producing English transcript segments with timestamps.
- Other supported non-English languages also use the local Whisper translation task; English continues to use the local transcription task.
- No Sarvam speech-to-text or translation API is called. `SARVAM_API_KEY` is not required, and a stale key in the environment does not change provider routing.
- Hindi transcription and translation therefore do not incur Sarvam API charges. They do consume the application server's CPU/RAM and can take longer for long recordings.

## Audio ingestion reliability retained

- Audio is decoded through FFmpeg to 16 kHz mono before local Whisper inference.
- Long recordings are processed in bounded windows controlled by `WHISPER_CHUNK_SECONDS` (default 300 seconds), preserving absolute timestamps.
- Language detection uses a short sample rather than decoding an entire long recording.
- FFmpeg/ffprobe failures and silent or invalid recordings return actionable errors.
- YouTube caption-first processing, audio fallback, uploaded audio/video extraction, transcript timestamp persistence, and source indexing remain unchanged.

## Verification

- Behavioural tests assert that Hindi always selects local Whisper translation, both when `SARVAM_API_KEY` is absent and when a stale key is present.
- The compatibility helper `transcribe_hindi_segments` is also tested to use the local Whisper path.
- No live Sarvam, Groq, or YouTube requests are needed for these routing tests.
