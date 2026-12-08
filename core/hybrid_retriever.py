from concurrent.futures import ThreadPoolExecutor

from langchain_core.documents import Document
from langchain_community.retrievers import BM25Retriever
from langchain_chroma import Chroma


def _document_identity(doc: Document) -> tuple:
    """Identify a passage without collapsing identical text from different sources."""
    metadata = doc.metadata or {}
    return (
        doc.page_content,
        metadata.get("source"),
        metadata.get("filename"),
        metadata.get("page_number"),
        metadata.get("slide_number"),
        metadata.get("start_time_str"),
        metadata.get("document_chunk", metadata.get("chunk_id")),
    )


def reciprocal_rank_fusion(
    dense_results: list[Document],
    bm25_results: list[Document],
    k: int = 60
) -> list[Document]:
    """
    Combine dense + BM25 results using Reciprocal Rank Fusion (RRF).
    RRF gives higher scores to documents that rank well in both lists.
    Returns merged and re-ranked list.
    """
    scores = {}
    doc_map = {}

    # score dense results
    for rank, doc in enumerate(dense_results):
        key = _document_identity(doc)
        scores[key] = scores.get(key, 0) + 1 / (k + rank + 1)
        doc_map[key] = doc

    # score BM25 results
    for rank, doc in enumerate(bm25_results):
        key = _document_identity(doc)
        scores[key] = scores.get(key, 0) + 1 / (k + rank + 1)
        doc_map[key] = doc

    # sort by combined score
    sorted_keys = sorted(scores, key=scores.get, reverse=True)
    return [doc_map[key] for key in sorted_keys]


def hybrid_retrieve(
    query: str,
    dense_retriever,
    bm25_retriever: BM25Retriever,
    top_n: int = 10
) -> list[Document]:
    """
    Main retrieval function.
    Queries both dense and BM25 retrievers,
    combines results with RRF, returns top_n.
    """
    print(f"🔍 Retrieving for: '{query}'")

    # Dense and keyword retrieval are independent read-only operations. Run
    # them concurrently to reduce interactive chat retrieval latency.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-retrieval") as pool:
        dense_future = pool.submit(dense_retriever.invoke, query)
        bm25_future = pool.submit(bm25_retriever.invoke, query)
        dense_results = dense_future.result()
        bm25_results = bm25_future.result()

    print(f"   Dense results : {len(dense_results)}")
    print(f"   BM25 results  : {len(bm25_results)}")

    # combine with RRF
    merged = reciprocal_rank_fusion(dense_results, bm25_results)
    final  = merged[:top_n]

    print(f"   After RRF     : {len(final)} chunks")
    return final
