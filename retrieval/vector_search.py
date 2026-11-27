import os
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

default_chroma = "./chroma_db"
chroma_dir = os.getenv("CHROMA_DIR", default_chroma)
vector_db = Chroma(
    persist_directory=chroma_dir,
    embedding_function=HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
)
retriever = vector_db.as_retriever(
    search_type="mmr", search_kwargs={"k": 8, "fetch_k": 25}
)

def refresh_vector_db():
    global vector_db, retriever
    vector_db = Chroma(
        persist_directory=chroma_dir,
        embedding_function=HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    )
    retriever = vector_db.as_retriever(
        search_type="mmr", search_kwargs={"k": 8, "fetch_k": 25}
    )
    return vector_db

def vector_search(query):
    retrieved_docs = retriever.invoke(query)
    return retrieved_docs
