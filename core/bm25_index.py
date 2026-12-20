import re

from langchain_core.documents import Document
from langchain_community.retrievers import BM25Retriever

# Timestamp markers such as [12:34] or [1:02:03] carry no meaning for keyword search.
_TIMESTAMP_TAG = re.compile(r"\[\d{1,3}(?::\d{2}){1,2}\]")
# \w alone splits Hindi words at vowel signs (matras), so the Devanagari block is
# listed explicitly. "+" and "#" keep terms such as C++ and C# intact.
_TOKEN = re.compile(r"[\w\u0900-\u097f+#]+")

# Question words and function words (English, romanised Hindi, Devanagari) match
# almost every chunk and only dilute keyword scores, especially on short lectures.
_STOP_WORDS = frozenset(
    """
    a an the and or but if of to in on at by for with from as into about than
    is are was were be been being am do does did done have has had having
    what which who whom whose when where why how this that these those it its
    i you he she we they me my your our their can could should would will shall
    may might must not no so just also then there here very more most some any
    explain tell please give define describe mean means
    hai hain tha thi the kya ka ki ke ko mein me se par yeh ye woh wo aur bhi toh to
    hota hoti hote karte karta karna
    और है हैं था थे थी का की के को में से पर यह इस एक जो कि तो भी हम आप
    """.split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase, punctuation-free tokens for BM25 (used for documents and queries).

    LangChain's default is ``text.split()``, which keeps case and punctuation, so
    "Attention," in a transcript never matched the query word "attention".
    Stop words are dropped for the same reason on both sides of the match.
    """
    text = _TIMESTAMP_TAG.sub(" ", text or "").lower()
    return [
        token
        for token in _TOKEN.findall(text)
        if token not in _STOP_WORDS
        and (len(token) > 1 or not token.isascii() or token.isdigit())
    ]


def build_bm25_retriever(docs: list[Document], k: int = 10) -> BM25Retriever:
    """
    Build BM25 keyword retriever from documents.
    BM25 is good at exact keyword matching.
    Returns top-k results.
    """
    print("🔨 Building BM25 index...")

    retriever = BM25Retriever.from_documents(docs, preprocess_func=tokenize)
    retriever.k = k

    print(f"✅ BM25 index built! {len(docs)} chunks indexed")
    return retriever