import sys, glob, os
sys.path.insert(0, "/home/claude/bonagirisaiabhishek5363180-bit/rag-project")
from doc_loader import load_document, structure_split
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
os.chdir("/home/claude/eval300")
alldocs = []
for src in sorted(glob.glob("sources/*.pdf")):
    d = load_document(src); print(len(d), "pages", src); alldocs.extend(d)
chunks = structure_split(alldocs, chunk_size=800, chunk_overlap=150)
from collections import Counter
print(len(chunks), Counter(c.metadata["source"] for c in chunks))
db = Chroma(persist_directory="chroma_eval300", embedding_function=HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2"))
db.add_documents(chunks); print("indexed", db._collection.count())
