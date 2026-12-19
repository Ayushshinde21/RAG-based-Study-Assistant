import os
import re

from langchain_core.documents import Document

_SOURCE_MARKER_PATTERN = re.compile(
    r"(?m)^[ \t]*\[(Page|Slide)\s+(\d+)\][ \t]*(?:\r?\n|$)"
)
_TIMESTAMP_PATTERN = re.compile(
    r"\[(?:(\d{1,3}):)?([0-5]?\d):([0-5]\d)\]"
)
_PARAGRAPH_BOUNDARY_PATTERN = re.compile(r"\n[ \t]*\n+")
_LINE_BOUNDARY_PATTERN = re.compile(r"\n+")
_SENTENCE_BOUNDARY_PATTERN = re.compile(r"(?<=[.!?。！？।॥])[\"'”’\)\]]*\s+")
_WHITESPACE_BOUNDARY_PATTERN = re.compile(r"\s+")


def load_transcript(transcript_path: str) -> str:
    if not os.path.exists(transcript_path):
        raise FileNotFoundError(f"Transcript not found: {transcript_path}")

    with open(transcript_path, "r", encoding="utf-8") as f:
        text = f.read().strip()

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


def _bounded_settings(
    size_env: str,
    overlap_env: str,
    default_size: int,
    default_overlap: int,
    size: int | None = None,
    overlap: int | None = None,
) -> tuple[int, int]:
    try:
        configured_size = int(os.getenv(size_env, str(default_size)))
    except (TypeError, ValueError):
        configured_size = default_size

    try:
        configured_overlap = int(os.getenv(overlap_env, str(default_overlap)))
    except (TypeError, ValueError):
        configured_overlap = default_overlap

    resolved_size = configured_size if size is None else int(size)
    resolved_overlap = configured_overlap if overlap is None else int(overlap)
    resolved_size = max(200, min(resolved_size, 4000))
    resolved_overlap = max(0, min(resolved_overlap, resolved_size // 3))
    return resolved_size, resolved_overlap


def _fixed_chunk_settings(chunk_size: int | None, overlap: int | None) -> tuple[int, int]:
    """Read bounded chunk settings for newly indexed fixed-size documents."""
    return _bounded_settings(
        "RAG_FIXED_CHUNK_SIZE",
        "RAG_FIXED_CHUNK_OVERLAP",
        700,
        100,
        chunk_size,
        overlap,
    )


def _semantic_chunk_settings() -> tuple[int, int]:
    """Read the maximum size used to cap unusually large semantic chunks."""
    return _bounded_settings(
        "RAG_SEMANTIC_MAX_CHUNK_SIZE",
        "RAG_SEMANTIC_CHUNK_OVERLAP",
        1800,
        120,
    )


def _boundary_positions(
    pattern: re.Pattern,
    text: str,
    start: int,
    end: int,
) -> list[int]:
    return [match.end() for match in pattern.finditer(text, start, end)]


def _choose_chunk_end(text: str, start: int, max_end: int, chunk_size: int) -> int:
    if max_end >= len(text):
        return len(text)

    min_end = min(max_end, start + max(1, int(chunk_size * 0.5)))
    patterns = (
        _PARAGRAPH_BOUNDARY_PATTERN,
        _LINE_BOUNDARY_PATTERN,
        _SENTENCE_BOUNDARY_PATTERN,
        _WHITESPACE_BOUNDARY_PATTERN,
    )

    for pattern in patterns:
        positions = _boundary_positions(pattern, text, min_end, max_end)
        if positions:
            return positions[-1]

    return max_end


def _choose_overlap_start(text: str, start: int, end: int, overlap: int) -> int:
    if overlap <= 0:
        return end

    target = max(start + 1, end - overlap)
    if target >= end:
        return end

    natural_patterns = (
        _PARAGRAPH_BOUNDARY_PATTERN,
        _LINE_BOUNDARY_PATTERN,
        _SENTENCE_BOUNDARY_PATTERN,
    )
    for pattern in natural_patterns:
        candidates = _boundary_positions(pattern, text, start + 1, target)
        if candidates:
            return candidates[-1]

    whitespace_positions = _boundary_positions(
        _WHITESPACE_BOUNDARY_PATTERN, text, start + 1, target
    )
    if whitespace_positions:
        return whitespace_positions[-1]
    return target


def _split_text_with_overlap(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split at natural text boundaries, falling back to whitespace or a hard cap."""
    if not text or not text.strip():
        return []

    chunks: list[str] = []
    start = 0
    text_length = len(text)

    while start < text_length:
        max_end = min(start + chunk_size, text_length)
        end = _choose_chunk_end(text, start, max_end, chunk_size)
        if end <= start:
            end = max_end

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= text_length:
            break

        next_start = _choose_overlap_start(text, start, end, overlap)
        if next_start <= start or next_start >= end:
            next_start = end
        start = next_start

    return chunks


def _apply_location_metadata(
    metadata: dict,
    location_type: str | None,
    location_number: int | None,
) -> None:
    if location_type == "page":
        metadata["page_number"] = location_number
    elif location_type == "slide":
        metadata["slide_number"] = location_number


def chunk_fixed(
    text: str,
    source: str = "unknown",
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> list[Document]:
    resolved_size, resolved_overlap = _fixed_chunk_settings(chunk_size, overlap)
    marked_sections = _split_marked_sections(text)
    sections = marked_sections if marked_sections is not None else [(None, None, text)]

    docs: list[Document] = []
    for location_type, location_number, section_text in sections:
        chunks = _split_text_with_overlap(section_text, resolved_size, resolved_overlap)
        for chunk in chunks:
            metadata = _base_metadata(source, len(docs), "fixed")
            metadata["chunk_size"] = resolved_size
            metadata["chunk_overlap"] = resolved_overlap
            _apply_location_metadata(metadata, location_type, location_number)

            start_time = _extract_start_time(chunk)
            if start_time:
                metadata["start_time_str"] = start_time

            docs.append(Document(page_content=chunk, metadata=metadata))

    print(f"✂️  Fixed chunking: {len(docs)} chunks", flush=True)
    return docs


def chunk_semantic(text: str, source: str = "unknown") -> list[Document]:
    from langchain_experimental.text_splitter import SemanticChunker
    from core.vector_store import get_embeddings

    embeddings = get_embeddings()
    splitter = SemanticChunker(
        embeddings=embeddings,
        breakpoint_threshold_type="standard_deviation",
        breakpoint_threshold_amount=1.0,
    )

    max_chunk_size, overlap = _semantic_chunk_settings()
    marked_sections = _split_marked_sections(text)
    sections = marked_sections if marked_sections is not None else [(None, None, text)]

    docs: list[Document] = []
    for location_type, location_number, section_text in sections:
        semantic_chunks = splitter.split_text(section_text)
        for semantic_chunk in semantic_chunks:
            semantic_chunk = semantic_chunk.strip()
            if not semantic_chunk:
                continue

            bounded_chunks = (
                _split_text_with_overlap(semantic_chunk, max_chunk_size, overlap)
                if len(semantic_chunk) > max_chunk_size
                else [semantic_chunk]
            )

            for chunk in bounded_chunks:
                metadata = _base_metadata(source, len(docs), "semantic")
                metadata["chunk_size"] = max_chunk_size
                metadata["chunk_overlap"] = overlap
                _apply_location_metadata(metadata, location_type, location_number)

                start_time = _extract_start_time(chunk)
                if start_time:
                    metadata["start_time_str"] = start_time

                docs.append(Document(page_content=chunk, metadata=metadata))

    print(f"✂️  Semantic chunking: {len(docs)} chunks", flush=True)
    return docs


def chunk_text(
    text: str,
    source: str = "unknown",
    method: str = "semantic",
) -> list[Document]:
    if not text.strip():
        raise ValueError("Empty text — nothing to chunk")

    if method == "semantic":
        return chunk_semantic(text, source)
    elif method == "fixed":
        return chunk_fixed(text, source)
    else:
        raise ValueError(f"Unknown method: {method}. Use 'semantic' or 'fixed'")


def chunk_from_file(transcript_path: str, method: str = "semantic") -> list[Document]:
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
