from rank_bm25 import BM25Okapi
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from retrieval.vector_search import vector_db
from langchain_core.documents import Document

all_docs = vector_db.get()
documents = all_docs.get("documents", []) or []
metadata = all_docs.get("metadatas", []) or []
tokenized_docs = [doc.lower().split() for doc in documents if doc] if documents else []
bm25 = BM25Okapi(tokenized_docs) if tokenized_docs else None

def refresh_bm25():
    """Reloads BM25 index after new documents are ingested into vector_db."""
    global all_docs, documents, metadata, tokenized_docs, bm25
    try:
        from retrieval.vector_search import refresh_vector_db
        vdb = refresh_vector_db()
    except Exception:
        vdb = vector_db
    all_docs = vdb.get() if vdb else {}
    documents = (all_docs.get("documents") or []) if all_docs else []
    metadata = (all_docs.get("metadatas") or []) if all_docs else []
    tokenized_docs = [doc.lower().split() for doc in documents if doc] if documents else []
    bm25 = BM25Okapi(tokenized_docs) if tokenized_docs else None
    return bm25

def bm25_search(query):
    if not bm25 or not documents:
        return []
    tokenized_query = query.lower().split()
    doc_scores = bm25.get_scores(tokenized_query)
    top_n = 8
    top_n_indices = sorted(range(len(doc_scores)), key=lambda i: doc_scores[i], reverse=True)[:top_n]
    retrieved_docs = []
    for i in top_n_indices:
        retrieved_docs.append(Document(page_content=documents[i], metadata=metadata[i]))
    return retrieved_docs