import os
import tempfile
import subprocess
import yt_dlp
from pathlib import Path

# Folder where all audio files will be saved
AUDIO_DIR = "audio_files"
os.makedirs(AUDIO_DIR, exist_ok=True)


class YouTubeBlockedError(RuntimeError):
    """Raised when YouTube refuses the download (403 / bot check) on every strategy."""


def _get_cookie_file():
    """
    Cookies are read from a secret (never from a file committed to git).
      - Streamlit Cloud: App settings -> Secrets -> YT_COOKIES = '''<netscape cookies>'''
      - Local dev: set env var YT_COOKIES, or keep an untracked cookies.txt
    Returns a path, or None if no cookies are configured.
    """
    data = os.getenv("YT_COOKIES")
    if not data:
        try:
            import streamlit as st
            data = st.secrets.get("YT_COOKIES")
        except Exception:
            data = None

    if data:
        path = os.path.join(tempfile.gettempdir(), "yt_cookies.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(data.strip() + "\n")
        return path

    return "cookies.txt" if os.path.exists("cookies.txt") else None


def _get_proxy():
    """Optional proxy (e.g. residential) for hosts whose IPs YouTube blocks."""
    proxy = os.getenv("YT_PROXY")
    if not proxy:
        try:
            import streamlit as st
            proxy = st.secrets.get("YT_PROXY")
        except Exception:
            proxy = None
    return proxy or None


# YouTube blocks/changes individual player clients all the time, so instead of
# hard-coding one (tv_embedded was returning 403), try several in order.
_CLIENT_STRATEGIES = [None, ["tv"], ["mweb"], ["web_safari"], ["android_vr"]]


def download_youtube_audio(url: str) -> str:
    """
    Download audio from a YouTube URL.
    Returns the path to the saved .mp3 file.
    Raises YouTubeBlockedError if YouTube blocks every strategy.
    """
    output_template = os.path.join(AUDIO_DIR, "%(title)s.%(ext)s")
    cookie_file = _get_cookie_file()
    proxy = _get_proxy()
    last_error = None

    for clients in _CLIENT_STRATEGIES:
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "restrictfilenames": True,
            "noplaylist": True,
            "retries": 3,
            "socket_timeout": 30,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "quiet": True,
            "no_warnings": True,
            # Recent yt-dlp versions need a JS runtime to solve YouTube's
            # challenges (nodejs is installed via packages.txt). Ignored by
            # versions that don't know this option.
            "js_runtimes": {"node": {}},
        }
        if cookie_file:
            ydl_opts["cookiefile"] = cookie_file
        if proxy:
            ydl_opts["proxy"] = proxy
        if clients:
            ydl_opts["extractor_args"] = {"youtube": {"player_client": clients}}

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                raw_path = ydl.prepare_filename(info)
                audio_path = os.path.splitext(raw_path)[0] + ".mp3"

            if os.path.exists(audio_path):
                print(f"✅ Downloaded: {audio_path} (client: {clients or 'default'})")
                return audio_path
            last_error = FileNotFoundError(f"Expected file not found: {audio_path}")
        except yt_dlp.utils.DownloadError as e:
            last_error = e
            print(f"⚠️ yt-dlp failed with client {clients or 'default'}: {e}")

    raise YouTubeBlockedError(
        "YouTube blocked the download from this server (HTTP 403 / bot check). "
        "Please download the video yourself and use the Upload tab instead. "
        f"Details: {last_error}"
    )



def _caption_timestamp_to_seconds(value: str) -> float:
    value = value.strip().replace(",", ".")
    pieces = value.split(":")
    if len(pieces) == 2:
        minutes, seconds = pieces
        hours = 0
    elif len(pieces) == 3:
        hours, minutes, seconds = pieces
    else:
        raise ValueError("Invalid caption timestamp")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_caption_file(caption_path: str) -> list[dict]:
    """Read timestamped VTT/SRT captions into the segment format used by the indexer."""
    import html
    import re

    with open(caption_path, "r", encoding="utf-8-sig", errors="replace") as file:
        content = file.read().replace("\r\n", "\n").replace("\r", "\n")

    timestamp = re.compile(
        r"^\s*((?:\d{2}:)?\d{2}:\d{2}[.,]\d{1,3})\s+-->\s+((?:\d{2}:)?\d{2}:\d{2}[.,]\d{1,3})"
    )
    segments = []
    for block in re.split(r"\n\s*\n", content):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        match_index = next((i for i, line in enumerate(lines) if timestamp.match(line)), None)
        if match_index is None:
            continue
        match = timestamp.match(lines[match_index])
        try:
            start = _caption_timestamp_to_seconds(match.group(1))
            end = _caption_timestamp_to_seconds(match.group(2))
        except (TypeError, ValueError):
            continue
        text_lines = lines[match_index + 1:]
        clean = " ".join(text_lines)
        clean = re.sub(r"<[^>]*>", "", clean)
        clean = html.unescape(clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        if clean and end >= start:
            segments.append({"start": start, "end": end, "text": clean})
    return segments


def _captions_mode() -> str:
    """YOUTUBE_CAPTIONS: auto (default), manual (human-written captions only) or off."""
    mode = os.getenv("YOUTUBE_CAPTIONS", "auto").strip().lower()
    return mode if mode in {"auto", "manual", "off"} else "auto"


def download_youtube_captions(url: str) -> tuple[list[dict], str] | None:
    """Try English captions first; return None so callers can fall back to audio.

    YOUTUBE_CAPTIONS controls which captions are trusted:
      auto    human-written or YouTube auto-generated English captions (default)
      manual  only human-written English captions; otherwise the audio is transcribed
      off     never use captions; always transcribe the audio
    Auto-generated captions can be badly garbled for lectures spoken in Hindi or
    Hinglish, where manual or off sends the audio through Whisper instead.
    """
    import glob

    mode = _captions_mode()
    if mode == "off":
        print("ℹ️ YouTube captions are disabled (YOUTUBE_CAPTIONS=off); using audio transcription.")
        return None

    cookie_file = _get_cookie_file()
    proxy = _get_proxy()
    for clients in _CLIENT_STRATEGIES:
        with tempfile.TemporaryDirectory(prefix="yt_captions_") as temp_dir:
            output_template = os.path.join(temp_dir, "%(id)s.%(ext)s")
            options = {
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": mode == "auto",
                "subtitleslangs": ["en", "en-US", "en-GB", "en-orig"],
                "subtitlesformat": "vtt/best",
                "outtmpl": output_template,
                "restrictfilenames": True,
                "noplaylist": True,
                "retries": 2,
                "socket_timeout": 20,
                "quiet": True,
                "no_warnings": True,
                "js_runtimes": {"node": {}},
            }
            if cookie_file:
                options["cookiefile"] = cookie_file
            if proxy:
                options["proxy"] = proxy
            if clients:
                options["extractor_args"] = {"youtube": {"player_client": clients}}

            try:
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(url, download=True)
                if mode == "auto":
                    # "-orig" marks the auto-caption track in the language actually spoken. If that
                    # is not English, the English captions are a machine translation of it.
                    originals = [
                        language for language in ((info or {}).get("automatic_captions") or {})
                        if str(language).endswith("-orig")
                    ]
                    if originals and not any(str(language).startswith("en") for language in originals):
                        print(
                            f"⚠️ The English captions are machine-translated from {str(originals[0])[:-5]} speech "
                            "and may be inaccurate. Set YOUTUBE_CAPTIONS=manual to transcribe the audio instead."
                        )
                caption_paths = glob.glob(os.path.join(temp_dir, "*.vtt")) + glob.glob(os.path.join(temp_dir, "*.srt"))
                if not caption_paths:
                    if mode == "manual":
                        print("ℹ️ This video has no human-written English captions (YOUTUBE_CAPTIONS=manual).")
                    else:
                        print("ℹ️ This video has no downloadable English captions.")
                    return None

                def language_priority(path: str) -> tuple[int, str]:
                    name = os.path.basename(path).lower()
                    if ".en." in name:
                        rank = 0
                    elif ".en-orig." in name:
                        rank = 1
                    elif ".en-us." in name:
                        rank = 2
                    elif ".en-gb." in name:
                        rank = 3
                    else:
                        rank = 10
                    return rank, name

                for caption_path in sorted(caption_paths, key=language_priority):
                    # Skip non-English caption tracks if yt-dlp downloaded a fallback track.
                    name = os.path.basename(caption_path).lower()
                    if not any(code in name for code in (".en.", ".en-orig.", ".en-us.", ".en-gb.")):
                        continue
                    segments = parse_caption_file(caption_path)
                    if segments:
                        title = str((info or {}).get("title") or (info or {}).get("id") or "YouTube lecture")
                        print(f"✅ Using YouTube captions: {len(segments)} segments")
                        return segments, title
            except Exception as e:
                print(f"⚠️ YouTube caption retrieval failed with client {clients or 'default'}: {e}")
                continue

    print("ℹ️ No usable English YouTube captions found; falling back to audio transcription.")
    return None

def extract_audio_from_video(video_path: str) -> str:
    """
    Extract audio from an uploaded video file (.mp4, .mkv, .avi etc.)
    Returns the path to the saved .mp3 file.
    """
    video_path = Path(video_path)

    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    output_path = os.path.join(AUDIO_DIR, video_path.stem + ".mp3")

    command = [
        "ffmpeg",
        "-i", str(video_path),   # input file
        "-map", "a",             # audio only
        # The local Whisper model only needs mono 16kHz — matches utils/transcriber.py's
        # chunking format. A smaller file extracts faster and every
        # downstream step (chunking, upload, transcription) is quicker too.
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "libmp3lame",
        "-b:a", "64k",
        output_path,
        "-y",                    # overwrite if exists
        "-loglevel", "quiet"
    ]

    result = subprocess.run(command, capture_output=True, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg error: {result.stderr}")

    print(f"✅ Audio extracted: {output_path}")
    return output_path


def extract_audio_from_audio(audio_path: str) -> str:
    """
    If user uploads an audio file directly (.wav, .m4a etc.),
    convert it to .mp3 for consistency.
    Returns the path to the .mp3 file.
    """
    audio_path = Path(audio_path)

    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # already mp3 — just return as is
    if audio_path.suffix.lower() == ".mp3":
        return str(audio_path)

    output_path = os.path.join(AUDIO_DIR, audio_path.stem + ".mp3")

    command = [
        "ffmpeg",
        "-i", str(audio_path),
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "libmp3lame",
        "-b:a", "64k",
        output_path,
        "-y",
        "-loglevel", "quiet"
    ]

    result = subprocess.run(command, capture_output=True, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg error: {result.stderr}")

    print(f"✅ Converted to mp3: {output_path}")
    return output_path


def get_audio_path(source: str) -> str:
    """
    Main entry point.
    Figures out what the source is and returns a clean .mp3 path.

    source can be:
      - a YouTube URL
      - a path to a video file
      - a path to an audio file
    """
    if source.startswith("http://") or source.startswith("https://"):
        return download_youtube_audio(source)

    path = Path(source)
    video_formats = [".mp4", ".mkv", ".avi", ".mov", ".webm"]
    audio_formats = [".mp3", ".wav", ".m4a", ".ogg", ".flac"]

    if path.suffix.lower() in video_formats:
        return extract_audio_from_video(source)
    elif path.suffix.lower() in audio_formats:
        return extract_audio_from_audio(source)
    else:
        raise ValueError(f"Unsupported file format: {path.suffix}")