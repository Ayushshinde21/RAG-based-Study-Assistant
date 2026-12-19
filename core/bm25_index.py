"""BM25 indexing helpers with Unicode-aware tokenization for multilingual lectures."""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Iterable

from langchain_core.documents import Document
from langchain_community.retrievers import BM25Retriever

# Keep common technical forms (C++, C#, node.js, self-attention, vector_db) while
# also recognizing Devanagari words and ordinary Latin/Hinglish tokens.
_TOKEN_PATTERN = re.compile(
    r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*(?:\+\+|#)?|[\u0900-\u097f]+|[^\W_]",
    flags=re.UNICODE,
)


def tokenize_bm25(text: str) -> list[str]:
    """Normalize English, Hindi and Hinglish text into BM25 terms.

    Adjacent-token bigrams help match short technical phrases such as
    ``self attention`` without replacing the individual word terms.
    Negations are deliberately retained because they can change an answer.
    """
    normalized = unicodedata.normalize("NFKC", str(text or ""))
    tokens: list[str] = []
    for raw in _TOKEN_PATTERN.findall(normalized):
        # Keep C++/C# intact; trim only separators that can occur at token edges.
        token = raw.strip("._/-:").casefold()
        keep_single_letter_identifier = (
            len(token) == 1 and raw.isascii() and raw.isalpha() and raw.isupper()
        )
        if len(token) >= 2 or keep_single_letter_identifier:
            tokens.append(token)

    # Add phrase features after the original tokens. The individual terms stay
    # present so the index remains useful for partial matches and paraphrases.
    bigrams = [f"{left}__{right}" for left, right in zip(tokens, tokens[1:])]
    return tokens + bigrams


def _configured_k(k: int | None) -> int:
    if k is None:
        try:
            k = int(os.getenv("RAG_RETRIEVAL_CANDIDATES", "20"))
        except (TypeError, ValueError):
            k = 20
    return max(1, min(int(k), 100))


def build_bm25_retriever(docs: list[Document], k: int | None = None) -> BM25Retriever:
    """Build a Unicode-aware BM25 retriever for one lecture collection."""
    valid_docs = [
        doc for doc in (docs or [])
        if str(getattr(doc, "page_content", "") or "").strip()
        and tokenize_bm25(getattr(doc, "page_content", "") or "")
    ]
    if not valid_docs:
        raise ValueError("Cannot build a BM25 index without readable lecture chunks.")

    retriever = BM25Retriever.from_documents(valid_docs, preprocess_func=tokenize_bm25)
    retriever.k = _configured_k(k)
    print(f"BM25 index built: {len(valid_docs)} lecture chunks; k={retriever.k}")
    return retriever
