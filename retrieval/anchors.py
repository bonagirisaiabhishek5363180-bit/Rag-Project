"""
Subject anchors: specific things a question names (a course code, "Unit V", a title-cased name
such as "Green Buildings", a quoted phrase). If the question names one and none of the excerpts
the answer relies on mentions it, the answer is about something else (heldout u05: university
grading rules quoted for a question about one course) and must not be given.

General by design: nothing here knows any document name. Matching is whole-word, Roman and
Arabic unit numbers are equivalent ("Unit V" == "Unit 5"), and "Unit V" never matches "Unit VI".
"""
import re

_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
          "xi": 11, "xii": 12}
_ARABIC_TO_ROMAN = {v: k for k, v in _ROMAN.items()}

_CODE = re.compile(r"\b\d{2}[A-Za-z]{2,3}\d{4,6}\b")
_NUMBERED = re.compile(r"\b(unit|chapter|module|week|semester|lab|experiment)\s*[-:.]?\s*([ivx]{1,4}|\d{1,2})\b", re.I)
_QUOTED = re.compile(r"[\"“‘]([^\"”’]{3,60})[\"”’]")
_TITLE = re.compile(r"\b[A-Z][A-Za-z0-9&+\-]*(?:\s+(?:of|and|for|in|the|&|on)?\s*[A-Z][A-Za-z0-9&+\-]*)+")
_LEADING = {"what", "which", "who", "whom", "whose", "when", "where", "why", "how", "is", "are", "does",
            "do", "did", "can", "could", "should", "would", "will", "list", "name", "explain", "describe",
            "define", "give", "tell", "compare", "summarize", "summarise", "according", "in", "the", "a", "an"}
_SMALL = {"of", "and", "for", "in", "the", "on", "&", "a", "an"}
_WORD = re.compile(r"[a-z0-9]+")


def _fold(t):
    return t[:-1] if len(t) > 3 and t.endswith("s") else t


def _tokens(text):
    return {_fold(t) for t in _WORD.findall(str(text).lower())}


def _num(value):
    v = value.lower()
    return int(v) if v.isdigit() else _ROMAN.get(v)


def extract_anchors(question: str):
    """[(kind, display, matcher)] for the specific subjects a question names."""
    q = question or ""
    found, seen = [], set()

    def add(kind, display, key, matcher):
        if key not in seen:
            seen.add(key)
            found.append((kind, display, matcher))

    for code in _CODE.findall(q):
        add("code", code, code.lower(), re.compile(r"\b" + re.escape(code) + r"\b", re.I))

    for kind, val in _NUMBERED.findall(q):
        n = _num(val)
        if not n:
            continue
        forms = {str(n)}
        if n in _ARABIC_TO_ROMAN:
            forms.add(_ARABIC_TO_ROMAN[n])
        alt = "|".join(sorted(forms, key=len, reverse=True))
        pat = re.compile(r"\b" + kind + r"\s*[-:.]?\s*(?:" + alt + r")\b", re.I)
        add("numbered", f"{kind.title()} {val.upper() if not val.isdigit() else val}", f"{kind.lower()}:{n}", pat)

    for phrase in _QUOTED.findall(q):
        toks = {t for t in _tokens(phrase) if t not in _SMALL}
        if toks:
            add("phrase", phrase.strip(), "p:" + " ".join(sorted(toks)), toks)

    for m in _TITLE.finditer(q):
        words = m.group(0).split()
        while words and words[0].lower() in _LEADING:
            words = words[1:]
        while words and words[-1].lower() in _SMALL:
            words = words[:-1]
        caps = [w for w in words if w[:1].isupper()]
        if len(caps) < 2:
            continue
        phrase = " ".join(words)
        if _NUMBERED.fullmatch(phrase) or _CODE.fullmatch(phrase):
            continue
        toks = {t for t in _tokens(phrase) if t not in _SMALL}
        if toks:
            add("name", phrase, "p:" + " ".join(sorted(toks)), toks)
    return found


def _doc_text(doc):
    meta = getattr(doc, "metadata", {}) or {}
    return " ".join([str(getattr(doc, "page_content", "") or ""), str(meta.get("section_path", "")),
                     str(meta.get("doc_name", "")), str(meta.get("source", ""))])


def missing_anchors(question: str, docs):
    """Display names of anchors the question names that no document in `docs` mentions."""
    anchors = extract_anchors(question)
    if not anchors or not docs:
        return []
    texts = [_doc_text(d) for d in docs]
    token_sets = [_tokens(t) for t in texts]
    missing = []
    for kind, display, matcher in anchors:
        if isinstance(matcher, set):
            ok = any(matcher <= ts for ts in token_sets)
        else:
            ok = any(matcher.search(t) for t in texts)
        if not ok:
            missing.append(display)
    return missing
