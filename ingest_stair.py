import os
import shutil
from pathlib import Path
from doc_loader import load_document, structure_split
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

TARGET_DIR = Path("./chroma_db_stair_v2")

if TARGET_DIR.exists():
    try:
        shutil.rmtree(TARGET_DIR)
        print(f"Cleared existing {TARGET_DIR}")
    except Exception as e:
        print(f"Notice on clearing {TARGET_DIR}: {e}")

sources = [
    "sources/dt documentation.pdf",
    "sources/DOC-20260729-WA0002.pdf",
    "sources/OS.pptx",
]

alldocs = []
for src in sources:
    docs = load_document(src)
    print(f"Loaded {len(docs)} pages from {src}")
    alldocs.extend(docs)

chunks = structure_split(alldocs, chunk_size=800, chunk_overlap=150)
print(f"Total structure-aware chunks created: {len(chunks)}")

green_chunks = [c for c in chunks if "green" in (c.metadata.get("doc_title") or "").lower()]
print(f"Green Buildings chunks created: {len(green_chunks)}")
for gc in green_chunks[:5]:
    print(" -", gc.metadata.get("doc_title"), "->", gc.metadata.get("chapter"), "->", gc.metadata.get("leaf_title"))

embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
vector_db = Chroma(persist_directory=str(TARGET_DIR), embedding_function=embeddings)
vector_db.add_documents(chunks)
print(f"Successfully indexed {vector_db._collection.count()} chunks into {TARGET_DIR}")
