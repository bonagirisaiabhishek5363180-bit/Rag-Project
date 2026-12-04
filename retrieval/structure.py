"""
Document structure extraction for STAIR-style retrieval.

Turns flat loader output (pages) into a hierarchy:
    doc_title > chapter (Unit/Module/Chapter) > section (1.) > subsection (1.1)
and splits text per leaf section, so chunks never cross a section boundary.
Every chunk gets hierarchical metadata plus a short header line that is
prepended to its text (so both embeddings and BM25 can "see" the section).

Heuristic and dependency-light on purpose. Check what it detects on your own
files before re-indexing:

    python -m retrieval.structure "path/to/file.pdf"
"""
import os
import re
import sys
from collections import Counter

from langchain_core.documents import Document


class RecursiveTextSplitter:
    """Dependency-free recursive character splitter (avoids langchain_text_splitters importing torch)."""

    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 150, separators=None):
        self.chunk_size = max(1, int(chunk_size))
        self.chunk_overlap = max(0, min(int(chunk_overlap), self.chunk_size - 1))
        self.separators = list(separators or ["\n\n", "\n", ". ", " ", ""])

    def _split_recursive(self, text: str, seps: list[str]) -> list[str]:
        if len(text) <= self.chunk_size:
            return [text] if text else []
        sep = seps[-1] if seps else ""
        next_seps = seps[1:] if len(seps) > 1 else []
        for idx, candidate in enumerate(seps):
            if candidate == "" or candidate in text:
                sep = candidate
                next_seps = seps[idx + 1:]
                break
        if sep == "":
            step = max(1, self.chunk_size - self.chunk_overlap)
            return [text[i:i + self.chunk_size] for i in range(0, len(text), step)]

        parts = [p for p in text.split(sep) if p]
        final, good = [], []
        for part in parts:
            if len(part) <= self.chunk_size:
                good.append(part)
            else:
                if good:
                    final.extend(self._merge_parts(good, sep))
                    good = []
                final.extend(self._split_recursive(part, next_seps))
        if good:
            final.extend(self._merge_parts(good, sep))
        return final

    def _merge_parts(self, parts: list[str], sep: str) -> list[str]:
        docs, current, total = [], [], 0
        sep_len = len(sep)
        for p in parts:
            p_len = len(p)
            added = p_len + (sep_len if current else 0)
            if total + added > self.chunk_size and current:
                chunk = sep.join(current).strip()
                if chunk:
                    docs.append(chunk)
                while current and (total > self.chunk_overlap or total + p_len + sep_len > self.chunk_size):
                    removed = current.pop(0)
                    total -= len(removed) + (sep_len if current else 0)
            current.append(p)
            total += len(p) + (sep_len if len(current) > 1 else 0)
        if current:
            chunk = sep.join(current).strip()
            if chunk:
                docs.append(chunk)
        return docs

    def split_text(self, text: str) -> list[str]:
        return self._split_recursive(text or "", self.separators)

    def split_documents(self, documents) -> list[Document]:
        out = []
        for d in documents:
            for chunk in self.split_text(getattr(d, "page_content", "") or ""):
                out.append(Document(page_content=chunk, metadata=dict(getattr(d, "metadata", {}) or {})))
        return out

# ------------------------------------------------------------------ patterns
_NUM = r"(?:[ivxlcdm]+|\d{1,2})"
CHAPTER_RE = re.compile(
    rf"^(?P<kind>chapter|unit|module|part)\s*[-\u2013\u2014:.]?\s*(?P<num>{_NUM})\b"
    r"\s*[-\u2013\u2014:.]?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
NUMBERED_RE = re.compile(
    r"^(?P<num>\d{1,2}(?:\.\d{1,2}){0,2})[.)]?\s+(?P<title>[A-Z][^\n]{2,90})$"
)
ALLCAPS_RE = re.compile(r"^[A-Z][A-Z0-9 &/\-()]{2,70}$")


def _is_table_or_ticket_line(line: str) -> bool:
    """Detect lines with airport/station codes, table rows, or ticket headers to prevent false chapter splits."""
    if re.search(r"\([A-Z0-9]{2,6}\)", line):
        return True
    low = line.lower()
    return any(marker in low for marker in (
        "pnr", "gstin", "sac code", "cnf", "rac", "wl", "₹", "rs.", "total fare",
        "ticket fare", "passenger details", "payment details", "booking date",
        "departure*", "arrival*", "train no"
    ))
# course code + name, e.g. "20CE32071-GREEN BUILDINGS (OPEN ELECTIVE-I)"
COURSE_CODE_RE = re.compile(
    r"^(?P<code>\d{2}[A-Z]{2,4}\d{3,6})\s*[-\u2013\u2014:]?\s*(?P<name>[A-Za-z][A-Za-z &/'-]{2,60})"
)
LOOKAHEAD_FOR_UNIT = 8

# ALL-CAPS labels that are not titles. "COURSE_LEVEL" ones belong to the
# course/document, not to the previous unit, so they reset the chapter.
BOILERPLATE_PREFIXES = (
    "course objectives", "course outcomes", "course outcome", "syllabus",
    "l t p c", "department of", "b.tech", "page",
)
COURSE_LEVEL_PREFIXES = ("text book", "textbook", "reference book", "references")

MIN_SECTION_CHARS = 120
MAX_HEADING_WORDS = 12


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _is_boilerplate(line: str) -> bool:
    low = line.lower()
    return any(low.startswith(p) for p in BOILERPLATE_PREFIXES)


def _is_course_level(line: str) -> bool:
    low = line.lower()
    return any(low.startswith(p) for p in COURSE_LEVEL_PREFIXES)


def _looks_like_title(line: str) -> bool:
    words = line.split()
    return (
        0 < len(words) <= 10
        and not line.endswith((".", ";"))
        and not line.startswith(("\u2022", "-", "*"))
        and not CHAPTER_RE.match(line)
        and not NUMBERED_RE.match(line)
    )


def _clean_stem(source: str) -> str:
    stem = os.path.splitext(os.path.basename(str(source).replace("\\", "/")))[0]
    return stem.strip() or "document"


# --------------------------------------------------------------- extraction
def _page_lines(pages):
    """Yield (page_number or None, normalized_line) for all pages, with
    running headers/footers (lines repeating on many pages) removed."""
    per_page = []
    for d in pages:
        page = d.metadata.get("page")
        page = page + 1 if isinstance(page, int) else None
        lines = [_norm(l) for l in d.page_content.splitlines()]
        per_page.append((page, [l for l in lines if l]))

    counts = Counter()
    for _, lines in per_page:
        for key in {re.sub(r"\d+", "#", l) for l in lines if len(l) <= 80}:
            counts[key] += 1
    n_pages = len(per_page)
    repeated = set()
    if n_pages >= 4:
        threshold = max(3, int(0.3 * n_pages))
        repeated = {k for k, c in counts.items() if c >= threshold}

    for page, lines in per_page:
        for l in lines:
            protected = CHAPTER_RE.match(l) or NUMBERED_RE.match(l)
            if not protected and re.sub(r"\d+", "#", l) in repeated:
                continue
            yield page, l


def extract_sections(pages, source):
    """pages: loader Documents of ONE source, in order. Returns a list of
    section Documents (text of one leaf section + hierarchy metadata)."""
    stem = _clean_stem(source)
    lines = list(_page_lines(pages))

    state = {"title": "", "chapter": "", "section": "", "subsection": ""}
    buf, buf_page = [], None
    has_body = False  # buffer holds at least one non-heading line
    spans = []

    def flush():
        # A short section used to stay in the buffer and be emitted later under the NEXT
        # heading's labels (e.g. Unit IV topics filed as "Unit V"). Any buffer with body text is
        # now emitted under its own heading; only a lone heading line is carried forward.
        nonlocal buf, buf_page, has_body
        text = "\n".join(buf).strip()
        if text and (len(text) >= MIN_SECTION_CHARS or has_body):
            spans.append((dict(state), buf_page, text))
            buf, buf_page, has_body = [], None, False

    i = 0
    while i < len(lines):
        page, line = lines[i]
        clean_heading = line.strip(" :-\u2013\u2014.")
        words = len(clean_heading.split())
        m_chap = CHAPTER_RE.match(clean_heading) if words <= MAX_HEADING_WORDS else None
        m_num = NUMBERED_RE.match(line)
        heading = None

        if m_chap and not line.endswith("."):
            flush()
            rest = m_chap.group("rest").strip(" -\u2013\u2014:.")
            if not rest and i + 1 < len(lines) and _looks_like_title(lines[i + 1][1]):
                rest = lines[i + 1][1]
                i += 1
            label = f"{m_chap.group('kind').title()} {m_chap.group('num').upper()}"
            state["chapter"] = f"{label}: {rest}" if rest else label
            state["section"] = state["subsection"] = ""
            heading = True
        elif (
            m_num
            and len(m_num.group("title").split()) <= MAX_HEADING_WORDS
            and m_num.group("title").count(",") == 0
            and m_num.group("title").count("/") == 0
            and not any(code in m_num.group("title") for code in ("CNF", "RAC", "WL", "₹", "Rs.", "ID:", "GST", "Date*"))
            and not m_num.group("title").endswith(".")
        ):
            flush()
            depth = m_num.group("num").count(".") + 1
            title = f"{m_num.group('num')} {m_num.group('title').rstrip(': ')}"
            if depth == 1 or not state["section"]:
                state["section"], state["subsection"] = title, ""
            else:
                state["subsection"] = title
            heading = True
        elif COURSE_CODE_RE.match(line):
            m_code = COURSE_CODE_RE.match(line)
            flush()
            name = m_code.group("name").strip(" -\u2013\u2014:").title()
            state.update({"title": f"{m_code.group('code')} {name}", "chapter": "",
                          "section": "", "subsection": ""})
            heading = True
        elif (
            ALLCAPS_RE.match(clean_heading)
            and 1 <= words <= 8
            and not clean_heading.isdigit()
            and not _is_table_or_ticket_line(line)
        ):
            if _is_course_level(clean_heading):
                flush()
                state["chapter"], state["subsection"] = "", ""
                state["section"] = clean_heading.title().replace("(S)", "(s)")
                heading = True
            elif not _is_boilerplate(clean_heading):
                flush()
                ahead = lines[i + 1:i + 1 + LOOKAHEAD_FOR_UNIT]
                if any(CHAPTER_RE.match(l) for _, l in ahead):  # a Unit/Chapter follows -> course/doc title
                    state.update({"title": clean_heading.title(), "chapter": "",
                                  "section": "", "subsection": ""})
                else:  # plain ALL-CAPS heading (e.g. "LIST OF EXPERIMENTS"): label, not a title
                    state.update({"chapter": clean_heading.title(), "section": "", "subsection": ""})
                heading = True

        if buf_page is None:
            buf_page = page
        buf.append(line)
        if not heading:
            has_body = True
        i += 1
    flush()

    sections = []
    for n, (st, page, text) in enumerate(spans):
        parts = [p for p in (st["title"], st["chapter"], st["section"], st["subsection"]) if p]
        leaf = parts[-1] if parts else stem
        path_str = " > ".join(parts) if parts else stem
        is_bp = any(b in path_str.lower() for b in ("instruction", "terms", "condition", "refund", "helpline", "disclaimer", "cancellation"))
        meta = {
            "source": str(source),
            "doc_name": stem,
            "doc_title": st["title"],
            "chapter": st["chapter"],
            "section": st["section"],
            "subsection": st["subsection"],
            "leaf_title": leaf,
            "section_path": path_str,
            "section_id": f"{stem}::{n:04d}",
            "page": page if page is not None else -1,
            "is_boilerplate": is_bp,
        }
        sections.append(Document(page_content=text, metadata=meta))

    if not sections:  # no structure found -> one section = whole source
        text = "\n".join(l for _, l in lines).strip()
        if text:
            sections.append(Document(page_content=text, metadata={
                "source": str(source), "doc_name": stem, "doc_title": "",
                "chapter": "", "section": "", "subsection": "",
                "leaf_title": stem, "section_path": stem,
                "section_id": f"{stem}::0000", "page": -1,
                "is_boilerplate": False}))
    return sections


def make_header(meta: dict) -> str:
    return f"[{meta.get('doc_name', 'document')} | {meta.get('section_path', '')}]"


def structure_split(documents, chunk_size=1000, chunk_overlap=150):
    """Drop-in replacement for splitter.split_documents(documents)."""
    by_source, order = {}, []
    for d in documents:
        src = d.metadata.get("source", "unknown")
        if src not in by_source:
            by_source[src] = []
            order.append(src)
        by_source[src].append(d)

    splitter = RecursiveTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        # no "," separator: it cut bullet lists and enumerations apart
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = []
    for src in order:
        for section in extract_sections(by_source[src], src):
            # For cohesive single-page structured forms, tickets, or compact sections (<= 2200 chars),
            # keep the section intact so table rows, labels, and values are never separated.
            if len(section.page_content) <= 2200:
                chunk = Document(
                    page_content=f"{make_header(section.metadata)}\n{section.page_content.strip()}",
                    metadata=dict(section.metadata),
                )
                chunks.append(chunk)
            else:
                for chunk in splitter.split_documents([section]):
                    chunk.metadata = dict(section.metadata)
                    chunk.page_content = f"{make_header(chunk.metadata)}\n{chunk.page_content.strip()}"
                    chunks.append(chunk)
    return chunks


# ---------------------------------------------------------------------- CLI
def _load_for_cli(path):
    from langchain_community.document_loaders import (
        PyPDFLoader, TextLoader, UnstructuredWordDocumentLoader,
        UnstructuredPowerPointLoader)
    ext = os.path.splitext(path)[1].lower()
    loader = {
        ".pdf": PyPDFLoader, ".txt": TextLoader,
        ".docx": UnstructuredWordDocumentLoader, ".doc": UnstructuredWordDocumentLoader,
        ".pptx": UnstructuredPowerPointLoader, ".ppt": UnstructuredPowerPointLoader,
    }.get(ext)
    if loader is None:
        raise SystemExit(f"unsupported type: {ext}")
    return loader(path).load()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit('usage: python -m retrieval.structure "file.pdf"')
    path = sys.argv[1]
    secs = extract_sections(_load_for_cli(path), path)
    print(f"{len(secs)} leaf sections in {path}\n")
    for s in secs:
        m = s.metadata
        print(f"{m['section_id']}  p.{m['page']}  {len(s.page_content):>5} chars  {m['section_path']}")
