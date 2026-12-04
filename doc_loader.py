import csv
import os
import sys

from langchain_core.documents import Document
from retrieval.structure import RecursiveTextSplitter, structure_split

# STRUCTURE_AWARE=1 (default): section-aware chunks with hierarchical metadata.
# STRUCTURE_AWARE=0: the original flat chunking.
STRUCTURE_AWARE = os.getenv("STRUCTURE_AWARE", "1") == "1"


def _load_pdf(file_path: str) -> list[Document]:
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    docs = []
    for page_idx, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        docs.append(Document(page_content=text, metadata={"source": file_path, "page": page_idx}))
    return docs


def _load_text(file_path: str) -> list[Document]:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with open(file_path, "r", encoding=enc) as fh:
                return [Document(page_content=fh.read(), metadata={"source": file_path})]
        except UnicodeDecodeError:
            continue
    with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
        return [Document(page_content=fh.read(), metadata={"source": file_path})]


def _load_csv(file_path: str) -> list[Document]:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with open(file_path, "r", encoding=enc, newline="") as fh:
                rows = list(csv.reader(fh))
            break
        except UnicodeDecodeError:
            continue
    else:
        return []
    if not rows:
        return []
    headers = rows[0]
    docs = []
    for idx, row in enumerate(rows[1:]):
        pairs = [
            f"{headers[col] if col < len(headers) else f'col_{col}'}: {val}"
            for col, val in enumerate(row)
        ]
        text = "\n".join(pairs).strip()
        if text:
            docs.append(Document(page_content=text, metadata={"source": file_path, "row": idx}))
    if not docs and headers:
        docs.append(Document(page_content=", ".join(headers), metadata={"source": file_path, "row": 0}))
    return docs


def _load_docx(file_path: str) -> list[Document]:
    import docx

    document = docx.Document(file_path)
    parts = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    text = "\n\n".join(parts).strip()
    return [Document(page_content=text, metadata={"source": file_path})] if text else []


def _load_pptx(file_path: str) -> list[Document]:
    import pptx

    prs = pptx.Presentation(file_path)
    docs = []
    for slide_idx, slide in enumerate(prs.slides):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = (shape.text_frame.text or "").strip()
                if txt:
                    parts.append(txt)
            if shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
        slide_text = "\n".join(parts).strip()
        if slide_text:
            docs.append(Document(page_content=slide_text, metadata={"source": file_path, "page": slide_idx}))
    return docs


def _load_xlsx(file_path: str) -> list[Document]:
    import openpyxl

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    docs = []
    try:
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            lines = []
            for row in sheet.iter_rows(values_only=True):
                vals = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
                if vals:
                    lines.append(" | ".join(vals))
            if lines:
                docs.append(Document(page_content=f"[{sheet_name}]\n" + "\n".join(lines), metadata={"source": file_path}))
    finally:
        wb.close()
    return docs


def load_document(file_path):
    file_path = file_path.strip().strip('"').strip("'")
    file_extension = os.path.splitext(file_path)[1].lower().strip()
    if file_extension == '.pdf':
        return _load_pdf(file_path)
    if file_extension == '.csv':
        return _load_csv(file_path)
    if file_extension in ['.txt', '.md']:
        return _load_text(file_path)
    if file_extension == '.docx':
        return _load_docx(file_path)
    if file_extension == '.doc':
        from langchain_community.document_loaders import UnstructuredWordDocumentLoader
        return UnstructuredWordDocumentLoader(file_path).load()
    if file_extension == '.pptx':
        return _load_pptx(file_path)
    if file_extension == '.ppt':
        from langchain_community.document_loaders import UnstructuredPowerPointLoader
        return UnstructuredPowerPointLoader(file_path).load()
    if file_extension == '.xlsx':
        return _load_xlsx(file_path)
    if file_extension == '.xls':
        from langchain_community.document_loaders import UnstructuredExcelLoader
        return UnstructuredExcelLoader(file_path).load()
    raise ValueError(f"does not support file type: {file_extension!r} (path: {file_path!r})")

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
            text_splitter=RecursiveTextSplitter(chunk_size=800,chunk_overlap=150,separators=["\n\n","\n",",","."," ",""])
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


    