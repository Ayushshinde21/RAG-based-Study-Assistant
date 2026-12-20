import os

from sentence_transformers import CrossEncoder
from langchain_core.documents import Document

DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _load_model() -> CrossEncoder:
    """Load the CrossEncoder once.

    The default is unchanged. RERANKER_MODEL, RERANKER_DEVICE and RERANKER_MAX_LENGTH
    let you try another reranker (for example a multilingual one) without editing code.
    Scores differ between models, so re-check CHAT_LOW_CONFIDENCE_SCORE after switching.
    """
    kwargs = {}
    device = os.getenv("RERANKER_DEVICE", "").strip()
    if device:
        kwargs["device"] = device
    max_length = os.getenv("RERANKER_MAX_LENGTH", "").strip()
    if max_length:
        try:
            kwargs["max_length"] = max(64, min(int(max_length), 8192))
        except ValueError:
            pass
    name = os.getenv("RERANKER_MODEL", "").strip() or DEFAULT_RERANKER_MODEL
    return CrossEncoder(name, **kwargs)


# Load CrossEncoder model once
model = _load_model()


def rerank(query: str, docs: list[Document], top_n: int = 5) -> list[Document]:
    """
    Rerank documents using CrossEncoder.
    CrossEncoder scores each query-document pair directly
    which is more accurate than vector similarity alone.
    Returns top_n most relevant documents.
    """
    if not docs:
        return []

    # create query-document pairs
    pairs = [(query, doc.page_content) for doc in docs]

    # score all pairs
    scores = model.predict(pairs)

    # sort by score descending
    scored_docs = sorted(
        zip(scores, docs),
        key=lambda x: x[0],
        reverse=True
    )

    # return top_n docs
    top_docs = [doc for _, doc in scored_docs[:top_n]]

    print(f"🎯 Reranked {len(docs)} → top {len(top_docs)} chunks")
    return top_docs