"""
List continuation: a chunk that ends by introducing a list ("The project scope includes:
Technical Components:") is useless without the items, which the chunker often put in the NEXT
section because numbered items ("1 Machine Learning Prediction Engine") look like headings.
When such a chunk is selected, the chunks of the following section (section_id N+1 in the same
document) are inserted right after it. Nothing else is expanded, so context stays small.
"""
import re

_INTRO_END = re.compile(r"(:|\binclude[s]?|\bfollowing|\bare|\bas follows)\s*$", re.I)


def introduces_list(text: str) -> bool:
    lines = [l.strip() for l in (text or "").strip().splitlines() if l.strip()]
    return bool(lines) and bool(_INTRO_END.search(lines[-1])) and lines[-1].endswith(":")


def next_section_id(section_id: str):
    if not section_id or "::" not in section_id:
        return None
    name, num = section_id.rsplit("::", 1)
    if not num.isdigit():
        return None
    return f"{name}::{int(num) + 1:0{len(num)}d}"


def chroma_fetcher(section_id):
    """Chunks of one section from the vector store, in stored order."""
    import retrieval.vector_search as vs
    from langchain_core.documents import Document
    data = vs.vector_db.get(where={"section_id": section_id}, include=["documents", "metadatas"])
    return [Document(page_content=t, metadata=m or {}) for t, m in zip(data.get("documents") or [], data.get("metadatas") or [])]


_ITEM_NO = re.compile(r"^\s*(\d{1,2})[.)]?\s+\S")


def _item_number(doc):
    meta = getattr(doc, "metadata", {}) or {}
    leaf = str(meta.get("leaf_title") or str(meta.get("section_path") or "").split(" > ")[-1])
    m = _ITEM_NO.match(leaf)
    return int(m.group(1)) if m else None


def _follow(section_id, fetch, limit):
    """Next section, plus further sections while their headings continue a numbered run
    (1, 2, 3 ...): the chunker turns each numbered list item into its own 'section'."""
    out, sid, expect = [], next_section_id(section_id), None
    while sid and len(out) < limit:
        chunks = fetch(sid)
        if not chunks:
            break
        n = _item_number(chunks[0])
        if expect is not None and n != expect:
            break
        out.extend(chunks[:2])
        if n is None:
            break
        expect, sid = n + 1, next_section_id(sid)
    return out[:limit]


_HEADER = re.compile(r"^\[[^\]\n]{1,300}\]\n")


def _body_with_heading(doc):
    meta = getattr(doc, "metadata", {}) or {}
    leaf = str(meta.get("leaf_title") or str(meta.get("section_path") or "").split(" > ")[-1]).strip()
    body = _HEADER.sub("", (doc.page_content or "").strip(), count=1).strip()
    return f"{leaf}\n{body}" if leaf and not body.startswith(leaf) else body


def expand_continuations(docs, fetch=chroma_fetcher, max_added=6):
    """Returns (new_docs, n_added). The list items are MERGED into the introducing chunk, so the
    model reads "scope includes: 1 ... 2 ... 3 ..." as one passage instead of unlabelled pieces."""
    from langchain_core.documents import Document
    out, added = [], 0
    seen = {d.page_content for d in docs}
    for d in docs:
        meta = getattr(d, "metadata", {}) or {}
        if added >= max_added or not introduces_list(d.page_content):
            out.append(d)
            continue
        try:
            follow = [f for f in _follow(meta.get("section_id"), fetch, max_added - added) if f.page_content not in seen]
        except Exception:
            follow = []
        if not follow:
            out.append(d)
            continue
        for f in follow:
            seen.add(f.page_content)
        merged = (d.page_content or "").rstrip() + "\n" + "\n".join(_body_with_heading(f) for f in follow)
        out.append(Document(page_content=merged, metadata=dict(meta, list_items_merged=len(follow))))
        added += len(follow)
    return out, added
