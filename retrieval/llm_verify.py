"""
LLM fact-check of a drafted answer (one extra call).

The lexical checks in verify.py catch invented numbers and citations, but not real document text
used for the wrong question (heldout u05) or a sentence that reuses the excerpt's words with a
different meaning. This pass asks the model to judge, sentence by sentence, whether the excerpts
support the answer and whether the answer is about what was asked. Unsupported sentences are
removed; if nothing supported remains, the answer becomes a refusal.

Fails open: if the check itself errors or returns unparseable output, the drafted answer is kept
and the result says the check was unavailable (never a silent pass).
"""
import json
import re

from retrieval.verify import _CITE, _content_words

CHECK_PROMPT = """You are a strict fact-checker for a question-answering system that must answer ONLY from document excerpts.

EXCERPTS:
{context}

QUESTION:
{question}

DRAFTED ANSWER, split into numbered sentences:
{numbered}

For each numbered sentence decide whether the excerpts support it. A sentence is SUPPORTED if an
excerpt states it or it is a faithful paraphrase or summary of what an excerpt states. It is
UNSUPPORTED if it adds facts, numbers, names or conclusions that no excerpt states, or if it
attributes something to a different subject (course, unit, document, system) than the excerpt does.
Ignore citation markers like [1]. Headings and connecting phrases with no factual claim are supported.

Also decide ON_TOPIC: false only if the answer talks about a different subject from the one the
question names (for example general rules or another course/document, when the excerpts never
connect them to the subject asked about). A correct partial answer is still on topic.

Reply with JSON only, no prose:
{{"on_topic": true, "unsupported": [sentence numbers], "reason": "one short sentence"}}
"""

REWRITE_PROMPT = """Rewrite the drafted answer so that it contains ONLY what the excerpts support.

EXCERPTS:
{context}

QUESTION:
{question}

DRAFTED ANSWER:
{answer}

A fact-checker flagged these sentences as containing unsupported content:
{flagged}

Rules: keep every supported fact (including the supported parts of flagged sentences), remove or
correct only the unsupported details using the excerpts, add nothing from general knowledge,
start with the direct answer, and keep a citation like [1] after each factual sentence.
If nothing in the excerpts answers the question, reply exactly:
I could not find enough information in the provided documents to answer this question.

FINAL ANSWER:
"""

_SENT = re.compile(r"(?<=[.!?])\s+")


def split_units(answer: str):
    """[(line_no, text)] sentence units; citation-only fragments attach to the previous unit."""
    units = []
    for li, line in enumerate((answer or "").split("\n")):
        for part in _SENT.split(line):
            if not part.strip():
                continue
            if units and units[-1][0] == li and _CITE.sub("", part).strip(" .,;:") == "":
                units[-1] = (li, units[-1][1] + " " + part.strip())
            else:
                units.append((li, part))
    return units


def rebuild(answer: str, units, drop_idx):
    lines = (answer or "").split("\n")
    kept = {}
    for i, (li, text) in enumerate(units):
        if i not in drop_idx:
            kept.setdefault(li, []).append(text.strip() if kept.get(li) else text.rstrip())
    out = []
    for li, line in enumerate(lines):
        if not line.strip():
            out.append("")
        elif li in kept:
            out.append(" ".join(kept[li]))
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _parse(raw):
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        raise ValueError("no JSON object")
    data = json.loads(m.group(0))
    unsupported = {int(x) for x in data.get("unsupported", []) if str(x).strip().lstrip("-").isdigit()}
    return bool(data.get("on_topic", True)), unsupported, str(data.get("reason", ""))[:300]


def check_answer(answer: str, question: str, context: str, generate):
    """generate(prompt) -> (text, model, trace). Returns (new_answer_or_None, report).
    new_answer None means: replace with a refusal."""
    units = split_units(answer)
    numbered = "\n".join(f"{i + 1}. {t.strip()}" for i, (_, t) in enumerate(units))
    prompt = CHECK_PROMPT.format(context=context, question=question, numbered=numbered)
    try:
        raw, model, trace = generate(prompt)
        on_topic, unsupported, reason = _parse(raw)
    except Exception as e:  # fail open, but say so
        return answer, {"llm_check": "unavailable", "error": type(e).__name__}

    drop = {n - 1 for n in unsupported if 1 <= n <= len(units)}
    report = {"llm_check": "done", "model": model, "on_topic": on_topic,
              "removed_sentences": [units[i][1].strip()[:200] for i in sorted(drop)], "reason": reason}
    if not on_topic:
        report["action"] = "refused_off_topic"
        return None, report
    if not drop:
        report["action"] = "kept"
        return answer, report
    # Rewrite instead of deleting: a flagged sentence often mixes the correct answer with one
    # unsupported detail (q013), and deleting it threw the correct part away.
    try:
        flagged = "\n".join(f"- {units[i][1].strip()}" for i in sorted(drop))
        rewritten, _, _ = generate(REWRITE_PROMPT.format(context=context, question=question,
                                                         answer=answer, flagged=flagged))
        rewritten = (rewritten or "").strip()
        from retrieval.verify import is_refusal
        if rewritten and not is_refusal(rewritten):
            report["action"] = "rewritten"
            return rewritten, report
    except Exception as e:
        report["rewrite_error"] = type(e).__name__
    # refuse only when every unit that carried content was judged unsupported (a correct
    # one-line answer such as "Fitbit OS [1]." must survive: it has few content words)
    remaining = [t for i, (_, t) in enumerate(units) if i not in drop and _content_words(_CITE.sub("", t))]
    if not remaining:
        report["action"] = "refused_nothing_supported"
        return None, report
    report["action"] = "removed_unsupported"
    return rebuild(answer, units, drop), report
