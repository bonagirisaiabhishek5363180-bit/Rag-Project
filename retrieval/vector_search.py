"""Chroma vector store, created lazily.

The store (and the embedding model download) used to be created at import time, so merely
importing rag_pipe_line needed the Hugging Face model and a Chroma directory; offline unit tests
of the generation/fallback code could not even be collected. `vector_db` and `retriever` are now
created on first use (PEP 562 module __getattr__), keeping `from retrieval.vector_search import
vector_db` and `vs.vector_db` working unchanged.
"""
import os

EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
default_chroma = "./chroma_db"
chroma_dir = os.getenv("CHROMA_DIR", default_chroma)


def _create():
    from langchain_chroma import Chroma
    from langchain_huggingface import HuggingFaceEmbeddings
    target_dir = os.getenv("CHROMA_DIR", default_chroma)
    db = Chroma(persist_directory=target_dir, embedding_function=HuggingFaceEmbeddings(model_name=EMBED_MODEL))
    ret = db.as_retriever(search_type="mmr", search_kwargs={"k": 8, "fetch_k": 25})
    return db, ret


def __getattr__(name):
    if name in ("vector_db", "retriever"):
        global vector_db, retriever
        vector_db, retriever = _create()
        return globals()[name]
    raise AttributeError(name)


def refresh_vector_db():
    global vector_db, retriever
    vector_db, retriever = _create()
    return vector_db


def vector_search(query):
    import retrieval.vector_search as self_module
    return self_module.retriever.invoke(query)
