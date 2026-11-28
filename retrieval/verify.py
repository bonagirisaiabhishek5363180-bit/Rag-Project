"""
Post-generation answer verification (pure functions, no models).

Checks an LLM answer against the excerpts it was given:
  * citations: every [n] must point at an excerpt that exists (fabricated numbers are removed)
  * claim support: each factual sentence is compared with its cited excerpt(s) by content-word
    overlap; sentences with no citation or weak overlap are flagged as unsupported
  * numbers: every number in the answer must appear somewhere in the excerpts

This is a lexical check, not an entailment model: it reliably catches fabricated citations and
invented numbers, and flags sentences whose words are not in the cited excerpt. A paraphrase with
no shared content words can be flagged although correct, so flags lower `support_score`; the
answer is only replaced when the evidence is clearly absent (see rag_pipe_line.finalize_answer).
"""
import re

REFUSAL_PREFIX = "I could not find enough information"
_REFUSAL_PATTERNS = (
    "could not find enough information", "cannot find enough information",
    "couldn't find enough information", "not enough information in the provided",
    "the provided documents do not contain", "the documents do not contain",
    "no information in the provided documents",
)

_CITE = re.compile(r"\[(\d{1,3})\]")
_WORD = re.compile(r"[a-z0-9]+")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w])")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")

STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be been being this that these
those it its it's they them their there here which who whom whose what when where why how than then so
such can could should would may might must will shall do does did done not no nor also very more most
about into over under between within without through during each any all some both either neither other
has have had having i we you he she our your his her us me my mine yours per via using used use based
document documents provided information following include includes including given shown
""".split())


def is_refusal(text) -> bool:
    if not text:
        return True
    low = str(text).strip().lower()
    return low.startswith(REFUSAL_PREFIX.lower()) or (
        len(low) < 220 and any(p in low for p in _REFUSAL_PATTERNS))


def _content_words(text):
    out = set()
    for t in _WORD.findall(str(text).lower()):
        if t in STOPWORDS or len(t) < 3 and not t.isdigit():
            continue
        out.add(t[:-1] if len(t) > 4 and t.endswith("s") else t)
    return out


def _numbers(text):
    return {n.replace(",", "") for n in _NUMBER.findall(str(text))}


def strip_invalid_citations(answer: str, n_contexts: int):
    """Remove [n] markers that do not correspond to an excerpt. Returns (answer, removed list)."""
    removed = []

    def repl(m):
        n = int(m.group(1))
        if 1 <= n <= n_contexts:
            return m.group(0)
        removed.append(n)
        return ""

    cleaned = _CITE.sub(repl, answer or "")
    return re.sub(r"[ \t]+([.,;:])", r"\1", cleaned), removed


_LIST_MARKER = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]|[-*•])\s+")


def _sentences(answer):
    # Citations written after the full stop ("... prices. [3][1]") form their own fragment;
    # attach them to the preceding sentence so it is not reported as uncited.
    parts = []
    for raw in _SENT_SPLIT.split(_LIST_MARKER.sub("", answer or "")):
        s = raw.strip(" \t-*•#>")
        if not s:
            continue
        if parts and _CITE.sub("", s).strip(" .,;:") == "":
            parts[-1] = parts[-1] + " " + s
        else:
            parts.append(s)
    for s in parts:
        # headings / labels such as "Unit II:" or "**Overview**" carry no claim
        words = _content_words(_CITE.sub("", s))
        if len(words) < 2 and not _numbers(_CITE.sub("", s)):
            continue
        yield s


def verify_answer(answer: str, contexts, min_overlap: float = 0.35):
    """contexts: list of excerpt strings in prompt order (excerpt [i] == contexts[i-1]).
    Returns a dict that is safe to return to clients."""
    contexts = list(contexts or [])
    if is_refusal(answer):
        return {"refusal": True, "support_score": None, "claims": 0, "supported_claims": 0,
                "unsupported_claims": [], "uncited_claims": [], "invalid_citations": [],
                "unsupported_numbers": []}

    _, invalid = strip_invalid_citations(answer, len(contexts))
    all_ctx_words = set().union(*[_content_words(c) for c in contexts]) if contexts else set()
    all_ctx_numbers = set().union(*[_numbers(c) for c in contexts]) if contexts else set()

    claims = supported = 0
    unsupported, uncited = [], []
    for sent in _sentences(answer):
        claims += 1
        cites = [int(c) for c in _CITE.findall(sent) if 1 <= int(c) <= len(contexts)]
        words = _content_words(_CITE.sub("", sent))
        if cites:
            evidence = set().union(*[_content_words(contexts[c - 1]) for c in cites])
        else:
            evidence = all_ctx_words
        overlap = len(words & evidence) / max(1, len(words))
        if overlap >= min_overlap:
            supported += 1
            if not cites:
                uncited.append(sent[:200])
        else:
            unsupported.append(sent[:200])

    body = re.sub(r"(?m)^\s*\d{1,2}[.)]\s+", "", _CITE.sub("", answer))  # drop list markers "1. "
    answer_numbers = _numbers(body)
    bad_numbers = sorted(n for n in answer_numbers if n not in all_ctx_numbers)
    score = supported / claims if claims else 0.0
    return {
        "refusal": False,
        "support_score": round(score, 3),
        "claims": claims,
        "supported_claims": supported,
        "unsupported_claims": unsupported,
        "uncited_claims": uncited,
        "invalid_citations": sorted(set(invalid)),
        "unsupported_numbers": bad_numbers,
    }
