import os
import re
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

# NOTE: SemanticChunker and get_embeddings are imported lazily inside
# chunk_semantic(), so short transcripts (fixed chunking) never load
# langchain_experimental / the embedding stack.

_SOURCE_MARKER_PATTERN = re.compile(
    r"(?m)^[ \t]*\[(Page|Slide)\s+(\d+)\][ \t]*(?:\r?\n|$)"
)
_TIMESTAMP_PATTERN = re.compile(
    r"\[(?:(\d{1,3}):)?([0-5]?\d):([0-5]\d)\]"
)

# ── Transcript cleaning ───────────────────────────────────────────────────────
# YouTube auto-captions are "rolling": each caption line repeats the tail of the
# previous one, so the same sentence can appear 2-3 times. Sound tags such as
# [music] add noise as well. Both hurt embeddings, BM25 term statistics and the
# LLM context, so they are removed in memory before chunking (the transcript
# file on disk is left untouched).
_LINE_TIMESTAMP_PATTERN = re.compile(
    r"^\s*\[((?:\d{1,3}:)?[0-5]?\d:[0-5]\d)\]\s*(.*)$"
)
_NOISE_TAG_PATTERN = re.compile(
    r"\[\s*(?:music|applause|laughter|laughs|cheering|silence|noise|inaudible|"
    r"crosstalk|background\s+noise)\s*\]|[\u266a\u266b]+",
    re.IGNORECASE,
)
_FILLER_PATTERN = re.compile(r"\b(?:um+|uh+|uhm+|hmm+)\b,?\s*", re.IGNORECASE)
_MIN_OVERLAP_WORDS = 3     # shorter overlaps are treated as coincidence
_MAX_OVERLAP_WORDS = 40
_TAIL_WORDS_KEPT = 200


def _timestamp_to_seconds(stamp: str) -> int:
    parts = [int(part) for part in stamp.split(":")]
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def _strip_noise(text: str) -> str:
    text = _NOISE_TAG_PATTERN.sub(" ", text)
    text = _FILLER_PATTERN.sub(" ", text)
    text = re.sub(r"\s+([,.;!?])", r"\1", text)
    text = re.sub(r"([,.;!?])\1+", r"\1", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _caption_overlap(tail: list[str], words: list[str]) -> int:
    """Length of the longest suffix of ``tail`` that is also a prefix of ``words``."""
    limit = min(len(tail), len(words), _MAX_OVERLAP_WORDS)
    for size in range(limit, _MIN_OVERLAP_WORDS - 1, -1):
        if tail[-size:] == words[:size]:
            return size
    return 0


_WORD_PATTERN = re.compile(r"[\w\u0900-\u097f]+")


def _words(text: str) -> list[str]:
    return _WORD_PATTERN.findall((text or "").lower())


_PARAGRAPH_STAMP = re.compile(r"^(\[(?:\d{1,3}:)?[0-5]?\d:[0-5]\d\])\s*(.*)$", re.DOTALL)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?\u0964])\s+")
_MIN_LOOP_REPEATS = 3
_MAX_LOOP_CYCLE = 3


def _collapse_repeated_sentences(paragraphs: list[str]) -> list[str]:
    """Keep one copy of a sentence (or 2-3 sentence cycle) that repeats 3+ times in a row.

    Whisper sometimes gets stuck and emits the same sentence dozens of times. That text
    carries no information but is embedded, retrieved and summarised like real content.
    Two repeats are left alone, since emphasis ("Yes. Yes.") is normal speech.
    """
    items: list[tuple[int, str]] = []
    stamps: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        match = _PARAGRAPH_STAMP.match(paragraph)
        stamp, body = (match.group(1), match.group(2)) if match else ("", paragraph)
        stamps.append(stamp)
        items.extend((index, sentence.strip()) for sentence in _SENTENCE_SPLIT.split(body.strip()) if sentence.strip())

    keys = [" ".join(_words(sentence)) for _, sentence in items]
    keep = [True] * len(items)
    i = 0
    while i < len(items):
        for cycle_length in range(1, _MAX_LOOP_CYCLE + 1):
            cycle = keys[i:i + cycle_length]
            if len(cycle) < cycle_length or not all(cycle):
                continue
            repeats = 1
            while keys[i + repeats * cycle_length:i + (repeats + 1) * cycle_length] == cycle:
                repeats += 1
            if repeats >= _MIN_LOOP_REPEATS:
                for position in range(i + cycle_length, i + repeats * cycle_length):
                    keep[position] = False
                i += repeats * cycle_length
                break
        else:
            i += 1

    if all(keep):
        return paragraphs
    kept: dict[int, list[str]] = {}
    for (index, sentence), wanted in zip(items, keep):
        if wanted:
            kept.setdefault(index, []).append(sentence)
    rebuilt = []
    for index, stamp in enumerate(stamps):
        sentences = kept.get(index)
        if sentences:
            rebuilt.append((f"{stamp} " if stamp else "") + " ".join(sentences))
    return rebuilt


def clean_transcript(text: str, tag_interval_seconds: int = 20) -> str:
    """Remove rolling-caption repeats, sound tags and filler words.

    Timestamped transcripts (``[m:ss] text`` per line) are re-flowed into
    paragraphs that start with a timestamp at most every ``tag_interval_seconds``
    so chunks keep a usable start time without a tag every few words. Text
    without timestamps only has noise tags and fillers removed.
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line for line in text.split("\n") if line.strip()]
    if not lines:
        return ""

    timestamped = sum(1 for line in lines if _LINE_TIMESTAMP_PATTERN.match(line))
    if timestamped / len(lines) < 0.5:
        cleaned = [line for line in (_strip_noise(line) for line in lines) if line]
        return "\n".join(_collapse_repeated_sentences(cleaned))

    paragraphs: list[str] = []
    current_stamp: str | None = None
    current_words: list[str] = []
    tail: list[str] = []
    last_tag_seconds: int | None = None
    last_stamp: str | None = None

    def flush() -> None:
        if current_words:
            prefix = f"[{current_stamp}] " if current_stamp else ""
            paragraphs.append(prefix + " ".join(current_words))
            current_words.clear()

    for line in lines:
        match = _LINE_TIMESTAMP_PATTERN.match(line)
        stamp, body = (match.group(1), match.group(2)) if match else (last_stamp, line)
        if stamp:
            last_stamp = stamp
        words = _strip_noise(body).split()
        if not words:
            continue

        new_words = words[_caption_overlap(tail, words):]
        if not new_words:
            continue  # the whole line was a rolling-caption repeat

        seconds = _timestamp_to_seconds(stamp) if stamp else None
        needs_tag = seconds is not None and (
            last_tag_seconds is None
            or seconds < last_tag_seconds
            or seconds - last_tag_seconds >= tag_interval_seconds
        )
        if needs_tag:
            flush()
            current_stamp = stamp
            last_tag_seconds = seconds
        current_words.extend(new_words)
        tail.extend(new_words)
        if len(tail) > _TAIL_WORDS_KEPT * 2:
            del tail[:-_TAIL_WORDS_KEPT]

    flush()
    return "\n".join(_collapse_repeated_sentences(paragraphs))


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _enforce_chunk_limits(chunks: list[str]) -> list[tuple[str, str | None]]:
    """Split oversized semantic chunks and merge tiny ones.

    SemanticChunker has no size limit, so a chunk can be far larger than what
    the chat prompt can hold (later truncated) or what the reranker can read.
    Returns ``(text, parent_start_time)`` pairs.
    """
    max_chars = _int_env("SEMANTIC_CHUNK_MAX_CHARS", 1_200, 400, 4_000)
    min_chars = _int_env("SEMANTIC_CHUNK_MIN_CHARS", 200, 0, max_chars // 2)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=min(100, max_chars // 10),
        separators=["\n\n", "\n", ". ", "? ", "! ", " "],
    )

    pieces: list[tuple[str, str | None]] = []
    for chunk in chunks:
        parent_start = _extract_start_time(chunk)
        parts = splitter.split_text(chunk) if len(chunk) > max_chars else [chunk]
        pieces.extend((part.strip(), parent_start) for part in parts if part.strip())

    merged: list[tuple[str, str | None]] = []
    for text, start in pieces:
        if merged and len(text) < min_chars and len(merged[-1][0]) + len(text) + 1 <= max_chars:
            merged[-1] = (merged[-1][0] + "\n" + text, merged[-1][1])
        else:
            merged.append((text, start))
    return merged


def load_transcript(transcript_path: str) -> str:
    if not os.path.exists(transcript_path):
        raise FileNotFoundError(f"Transcript not found: {transcript_path}")

    with open(transcript_path, "r", encoding="utf-8") as f:
        text = f.read().strip()

    raw_length = len(text)
    if os.getenv("CLEAN_TRANSCRIPTS", "1").strip().lower() not in {"0", "false", "no", "off"}:
        text = clean_transcript(text).strip()
        print(
            f"🧹 Cleaned transcript: {raw_length} → {len(text)} characters",
            flush=True,
        )
    print(f"📄 Loaded transcript: {len(text)} characters", flush=True)
    return text


def _split_marked_sections(text: str) -> list[tuple[str | None, int | None, str]] | None:
    """Split text carrying [Page N] or [Slide N] markers into located sections."""
    matches = list(_SOURCE_MARKER_PATTERN.finditer(text))
    if not matches:
        return None

    sections: list[tuple[str | None, int | None, str]] = []
    prefix = text[:matches[0].start()].strip()
    if prefix:
        sections.append((None, None, prefix))

    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[match.end():end].strip()
        if content:
            sections.append((match.group(1).lower(), int(match.group(2)), content))

    return sections


def _extract_start_time(text: str) -> str | None:
    """Return the first timestamp marker from a timestamped transcript chunk."""
    match = _TIMESTAMP_PATTERN.search(text or "")
    if not match:
        return None
    return match.group(0)[1:-1]


def _base_metadata(source: str, chunk_id: int, method: str) -> dict:
    metadata = {
        "source": source,
        "chunk_id": chunk_id,
        "document_chunk": chunk_id,
        "method": method,
    }
    if source and source != "unknown":
        metadata["filename"] = source
    return metadata


def chunk_fixed(text: str, source: str = "unknown",
                chunk_size: int = 500, overlap: int = 50) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", ".", "!", "?", " "],
    )

    marked_sections = _split_marked_sections(text)
    sections = marked_sections if marked_sections is not None else [(None, None, text)]

    docs: list[Document] = []
    for location_type, location_number, section_text in sections:
        chunks = splitter.split_text(section_text)
        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk:
                continue

            metadata = _base_metadata(source, len(docs), "fixed")
            if location_type == "page":
                metadata["page_number"] = location_number
            elif location_type == "slide":
                metadata["slide_number"] = location_number

            start_time = _extract_start_time(chunk)
            if start_time:
                metadata["start_time_str"] = start_time

            docs.append(Document(page_content=chunk, metadata=metadata))

    print(f"✂️  Fixed chunking: {len(docs)} chunks", flush=True)
    return docs


def chunk_semantic(text: str, source: str = "unknown") -> list[Document]:
    from langchain_experimental.text_splitter import SemanticChunker  # lazy
    from core.vector_store import get_embeddings                      # lazy

    embeddings = get_embeddings()   # shared, not reloaded

    splitter = SemanticChunker(
        embeddings=embeddings,
        breakpoint_threshold_type="standard_deviation",
        breakpoint_threshold_amount=1.0,
    )

    chunks = splitter.split_text(text)
    chunks = [c.strip() for c in chunks if c.strip()]
    limited = _enforce_chunk_limits(chunks)

    docs = []
    for index, (chunk, parent_start) in enumerate(limited):
        metadata = _base_metadata(source, index, "semantic")
        start_time = _extract_start_time(chunk) or parent_start
        if start_time:
            metadata["start_time_str"] = start_time
        docs.append(Document(page_content=chunk, metadata=metadata))

    print(f"✂️  Semantic chunking: {len(docs)} chunks", flush=True)
    return docs


def chunk_text(text: str, source: str = "unknown",
               method: str = "semantic") -> list[Document]:
    if not text.strip():
        raise ValueError("Empty text — nothing to chunk")

    if method == "semantic":
        return chunk_semantic(text, source)
    elif method == "fixed":
        return chunk_fixed(text, source)
    else:
        raise ValueError(f"Unknown method: {method}. Use 'semantic' or 'fixed'")


def chunk_from_file(transcript_path: str,
                    method: str = "semantic") -> list[Document]:
    text = load_transcript(transcript_path)
    source = os.path.basename(transcript_path)

    if len(text) < 2000:
        print("⚠️  Short text detected — switching to fixed chunking", flush=True)
        method = "fixed"

    docs = chunk_text(text, source=source, method=method)

    print(f"\n📦 Sample chunk (chunk 1 of {len(docs)}):")
    print("-" * 50)
    print(docs[0].page_content[:300] if docs else "No chunks generated")
    print("-" * 50)
    print(f"Metadata: {docs[0].metadata if docs else {}}", flush=True)

    return docs