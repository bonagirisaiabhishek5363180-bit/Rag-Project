import os
import sys
from google import genai
from langchain_community.document_loaders import (
    PyPDFLoader,
    CSVLoader,
    TextLoader,
    UnstructuredWordDocumentLoader,
    UnstructuredPowerPointLoader,
    UnstructuredExcelLoader
)
from langchain_text_splitters import RecursiveCharacterTextSplitter
from retrieval.structure import structure_split

# STRUCTURE_AWARE=1 (default): section-aware chunks with hierarchical metadata.
# STRUCTURE_AWARE=0: the original flat chunking.
STRUCTURE_AWARE = os.getenv("STRUCTURE_AWARE", "1") == "1"
def load_document(file_path):
    file_path = file_path.strip().strip('"').strip("'")
    file_extension = os.path.splitext(file_path)[1].lower().strip()
    if file_extension == '.pdf':
        loader = PyPDFLoader(file_path)
    elif file_extension == '.csv':
        loader = CSVLoader(file_path)
    elif file_extension in ['.txt', '.md']:
        try:
            loader = TextLoader(file_path, encoding='utf-8')
            return loader.load()
        except Exception:
            loader = TextLoader(file_path, autodetect_encoding=True)
            return loader.load()
    elif file_extension in ['.docx', '.doc']:
        loader = UnstructuredWordDocumentLoader(file_path)
    elif file_extension in ['.pptx', '.ppt']:
        loader = UnstructuredPowerPointLoader(file_path)
    elif file_extension in ['.xlsx', '.xls']:
        loader = UnstructuredExcelLoader(file_path)
    else:
        raise ValueError(f"does not support file type: {file_extension!r} (path: {file_path!r})")
    return loader.load()

if __name__ == '__main__':
    from langchain_chroma import Chroma
    from langchain_huggingface import HuggingFaceEmbeddings

    alldocs=[]
    file_paths = sys.argv[1:]
    if file_paths:
        for file_path in file_paths:
            file_path = file_path.strip().strip('"').strip("'")
            try:
                documents = load_document(file_path)
                print(f"Loaded {len(documents)} pages from {file_path}")
                alldocs.extend(documents)
            except Exception as e:
                print(f"Error loading document: {e}")
    else:
        while True:
            try:
                file_path=input("enter the file path (or 'done' to finish): ").strip().strip('"')
            except EOFError:
                break
            if file_path == 'done':
                break
            else:
                try:
                    documents=load_document(file_path)
                    for doc in documents:
                        print(f"doc metadata: {doc.metadata}")
                        print(f"doc page content: {doc.page_content[:300]}")
                    alldocs.extend(documents)
                except Exception as e:
                    print(f"Error loading document: {e}")
    print(f"Total documents loaded: {len(alldocs)}")
    embeddings=HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    chroma_dir = os.getenv("CHROMA_DIR", "./chroma_db")
    vector_db=Chroma(persist_directory=chroma_dir,embedding_function=embeddings)
    if len(alldocs) > 0:
        if STRUCTURE_AWARE:
            chunks=structure_split(alldocs,chunk_size=800,chunk_overlap=150)
        else:
            text_splitter=RecursiveCharacterTextSplitter(chunk_size=800,chunk_overlap=150,separators=["\n\n","\n",",","."," ",""])
            chunks=text_splitter.split_documents(alldocs)
        vector_db.add_documents(chunks)
        DEBUG=False
        if DEBUG:
            print(f"Total chunks created: {len(chunks)}")
            for i,chunk in enumerate(chunks[:5]):
                print(f"Chunk {i+1}:")
                print("Page Content:")
                print(chunk.page_content[:300])
                print("Metadata:")
                print(chunk.metadata)
            print("-"*50)

        print("Documents added to Chroma vector database.")
        print("number of documents in the vector database:", vector_db._collection.count())
    else:
        print("No new documents uploaded.")
        print("Using existing database.")
    print("Number of documents in DB:", vector_db._collection.count())


    