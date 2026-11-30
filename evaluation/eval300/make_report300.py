import json, sys
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = sys.argv[1]
R = json.load(open("/home/claude/eval300/results/final_numbers.json"))
B, A = R["before"], R["after"]

ss = getSampleStyleSheet()
INK = colors.HexColor("#1b2430"); ACC = colors.HexColor("#2f5d8a"); MUTED = colors.HexColor("#5b6675")
LIGHT = colors.HexColor("#eef2f6"); GOOD = colors.HexColor("#1f7a3a"); BAD = colors.HexColor("#a32020"); WARN = colors.HexColor("#9a6400")
body = ParagraphStyle("b", parent=ss["Normal"], fontName="Helvetica", fontSize=10.3, leading=14.2, textColor=INK, spaceAfter=5)
cell = ParagraphStyle("c", parent=body, fontSize=8.7, leading=11.1, spaceAfter=0)
cellb = ParagraphStyle("cb", parent=cell, fontName="Helvetica-Bold")
h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=15.5, leading=19.5, textColor=ACC, spaceBefore=6, spaceAfter=7, keepWithNext=1)
h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11.5, leading=14.5, spaceBefore=7, spaceAfter=4, keepWithNext=1)
bullet = ParagraphStyle("bu", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=2)
code = ParagraphStyle("code", parent=body, fontName="Courier", fontSize=7.8, leading=9.8, backColor=LIGHT, borderPadding=4, leftIndent=4)
big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=ACC, alignment=1, spaceAfter=0)
bigl = ParagraphStyle("bigl", parent=body, fontSize=8.3, leading=10.5, textColor=MUTED, alignment=1)

S = []
def P(t, st=body): S.append(Paragraph(t, st))
def H1(t): S.append(Paragraph(t, h1))
def H2(t): S.append(Paragraph(t, h2))
def BL(items):
    for t in items: S.append(Paragraph(t, bullet, bulletText="•"))
def SP(h=6): S.append(Spacer(1, h))
def T(data, widths, header=True, status_col=None, bold_last=False):
    d = [[Paragraph(str(c), cellb if (header and i == 0) or (bold_last and i == len(data) - 1) else cell) for c in r] for i, r in enumerate(data)]
    t = Table(d, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d2dc")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
          ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6)]
    if header: st.append(("BACKGROUND", (0, 0), (-1, 0), LIGHT))
    if bold_last: st.append(("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), colors.HexColor("#f4f7fa")))
    t.setStyle(TableStyle(st)); S.append(t); SP(8)
def pc(k, n): return f"{k}/{n} ({100*k/n:.1f}%)"
def ci(x): return f"{x[0]}% – {x[1]}%"
def footer(c, doc):
    c.saveState(); c.setFont("Helvetica", 7.5); c.setFillColor(MUTED)
    c.drawString(18 * mm, 10 * mm, "DocSage 300-question evaluation · 4 public PDFs · generator gemini-3.5-flash-lite · 30 Nov 2026")
    c.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}"); c.restoreState()

# ------------------------------------------------------------------ cover
S.append(Spacer(1, 26 * mm))
P("DocSage RAG System", ParagraphStyle("t0", parent=h1, fontSize=13, textColor=MUTED))
P("300-Question Evaluation and Project Rating", ParagraphStyle("t1", parent=h1, fontSize=24, leading=29, textColor=INK))
P("Hallucination, accuracy and reliability measured on four public documents the system had never seen, before and after the answer-quality fixes",
  ParagraphStyle("t2", parent=body, fontSize=12, leading=16, textColor=MUTED))
SP(14)
k = [[Paragraph("0.3%", big), Paragraph("0 / 191", big), Paragraph("94.0%", big), Paragraph("7.8 / 10", big)],
     [Paragraph("hallucination rate over 300 questions (1/300)", bigl), Paragraph("answers with an invented or misattributed fact", bigl),
      Paragraph("answerable questions answered correctly (188/200)", bigl), Paragraph("overall project rating", bigl)]]
kt = Table(k, colWidths=[42.5 * mm] * 4)
kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#c9d2dc")), ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e1e7ee")),
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f9fb")), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
S.append(kt); SP(14)
T([["System", "DocSage (github.com/bonagirisaiabhishek5363180-bit/Rag-Project) with docsage_final.patch"],
   ["Corpus", "4 openly licensed PDFs, 248 pages, ~65,000 words, indexed into a fresh index of 741 chunks (Section 2)"],
   ["Test set", "300 questions: 200 answerable (50 per document) and 100 unanswerable (25 per document)"],
   ["Models", "Answers: gemini-3.5-flash-lite (both runs, every answer). Question writing: gemini-3.1-flash-lite. Unanswerable checks: gemini-3-flash-preview. Judging: gemini-3.1-flash-lite plus manual review"],
   ["Runs", "Before = original pipeline settings; After = final settings. Same questions, index, model and machine"],
   ["Date", "29–30 November 2026"]], [26, 144], header=False)
S.append(PageBreak())

# ------------------------------------------------------------------ 1
H1("1. Summary")
P(f"On 300 questions about four documents it had never seen, the final DocSage configuration answered <b>188 of 200 answerable questions correctly (94.0%)</b>, "
  f"gave <b>no answer containing an invented or misattributed fact (0 of 191 answers)</b>, and declined <b>99 of 100 unanswerable questions</b>. "
  f"Counting every kind of hallucination, it hallucinated on <b>1 question in 300 (0.3%, 95% interval 0.1%–1.9%)</b>. "
  f"The one failure, u045, quoted real ASVS text about serverless APIs for a question meant to be unanswerable.")
P(f"Against the original settings on the same questions and model, correct answers rose from 177 to 188, refusals of answerable questions fell from 20 to 10, "
  f"and hallucinations fell from 2 to 1. Paired by question, the fixes turned 13 answers correct and lost 2 (refused where the original answered). "
  f"The cost is latency: median 2.0 s to 2.9 s.")
P("The weakest link is now <b>retrieval</b>, not generation: in 6 of the 10 remaining refusals the evidence never reached the model, and the model correctly declined instead of guessing.")

# ------------------------------------------------------------------ 2
H1("2. Source documents")
T([["Document", "Pages", "Licence", "Source"],
   ["OWASP Top 10 2017", "25", "CC BY-SA 4.0", "raw.githubusercontent.com/OWASP/Top10/master/2017/OWASP Top 10-2017 (en).pdf"],
   ["OWASP API Security Top 10 2019", "31", "CC BY-SA 4.0", "raw.githubusercontent.com/OWASP/API-Security/master/editions/2019/en/dist/owasp-api-security-top-10.pdf"],
   ["OWASP ASVS 4.0.3", "71", "CC BY-SA 4.0", "raw.githubusercontent.com/OWASP/ASVS/master/4.0/OWASP Application Security Verification Standard 4.0.3-en.pdf"],
   ["Git Internals (Scott Chacon)", "121", "CC BY-SA 3.0", "raw.githubusercontent.com/pluralsight/git-internals-pdf/master/drafts/peepcode-git.pdf"]],
  [44, 12, 22, 92])
P("Three security standards that overlap heavily (several cover authentication, logging and injection) make cross-document confusion a real risk; Git Internals adds an unrelated technical book. None of these documents was used while developing DocSage.")

# ------------------------------------------------------------------ 3
H1("3. How the test set was built and checked")
BL(["<b>Answerable (200):</b> gemini-3.1-flash-lite wrote questions from randomly chosen 3-page sections. Each came with a verbatim evidence quote, and the item was kept only if code found that quote in the PDF text. Types: explain 60, paraphrase 49 (worded differently from the text), fact 46, list 45.",
    "<b>Unanswerable (100):</b> written to tempt guessing: non-existent items (\"API11:2019\", \"ASVS chapter V17\") 28, missing details (exact versions, dates, numbers) 26, out-of-scope topics 25, false premises 21. gemini-3-flash-preview checked every candidate against all four documents together. All 100 were then reviewed by hand; 3 turned out to be answerable and were replaced with questions verified absent by text search.",
    "<b>Judging:</b> gemini-3.1-flash-lite read all four documents in full and labelled each answer correct / partial / wrong / refused, plus whether it contained any unsupported claim. Every non-correct verdict and every hallucination flag was then reviewed by hand against the PDFs (Section 6), and 25 randomly chosen 'correct' answers were checked for hidden errors.",
    "<b>Judge reliability:</b> on 275 'before' answers also graded by the stronger gemini-3-flash-preview, the two judges agreed on 92% of labels. The light judge is slightly lenient on completeness."])

# ------------------------------------------------------------------ 4
H1("4. Hallucination rate")
T([["Measure", "Before", "After", "After 95% interval"],
   ["Questions with any hallucination (out of 300)", pc(len(B["any_hallucination_300"][3]), 300), pc(len(A["any_hallucination_300"][3]), 300), ci(A["any_hallucination_300"][2])],
   ["Answers with an invented or misattributed fact", pc(B["invented_or_misattributed"][0], B["answers_given"]), pc(A["invented_or_misattributed"][0], A["answers_given"]), ci(A["invented_or_misattributed"][2])],
   ["Unanswerable questions answered anyway", pc(B["unanswerable_answered"][0], 100), pc(A["unanswerable_answered"][0], 100), ci(A["unanswerable_answered"][2])],
   ["Citations to excerpts that do not exist", "0", "0", "-"]],
  [72, 30, 30, 38])
P("<b>The cases:</b> <i>a088 (before only)</i>: CWE-285 given for API6 Mass Assignment, whose document lists CWE-915. The final settings answer it correctly. "
  "<i>u045 (both)</i>: asked how 'the document' (API Top 10) handles serverless security; the answer quoted ASVS requirements that do mention serverless APIs. Real text, not invented, but it should have said the API Top 10 does not cover this.")
P("By unanswerable type (after): false premise 0/21 answered, non-existent item 0/28, missing detail 0/26, out of scope 1/25.")
P("<b>Statement for a report or viva:</b> \"On a 300-question benchmark built from four public documents, DocSage hallucinated on 1 of 300 questions (0.3%, 95% CI 0.1–1.9%). "
  "None of its 191 answers contained an invented or misattributed fact (95% upper bound 2.0%), and it declined 99 of 100 unanswerable questions.\"")

# ------------------------------------------------------------------ 5
H1("5. Accuracy, refusals and retrieval")
T([["Measure (200 answerable questions)", "Before", "After"],
   ["Correct", pc(B["correct"][0], 200), pc(A["correct"][0], 200) + f"  (95%: {ci(A['correct'][2])})"],
   ["Correct or partial", pc(B["correct_or_partial"], 200), pc(A["correct_or_partial"], 200)],
   ["Wrong", str(B["labels_answerable"].get("wrong", 0)), str(A["labels_answerable"].get("wrong", 0))],
   ["Refused", str(B["refused_answerable"]), str(A["refused_answerable"])],
   ["... of which the evidence never reached the model", str(B["refusals_with_evidence_missing"]), str(A["refusals_with_evidence_missing"])],
   ["Evidence reached the model (retrieval hit rate)", pc(B["evidence_retrieved"][0], 200), pc(A["evidence_retrieved"][0], 200)],
   ["Latency median / p95", f"{B['latency_p50_p95'][0]} s / {B['latency_p50_p95'][1]} s", f"{A['latency_p50_p95'][0]} s / {A['latency_p50_p95'][1]} s"]],
  [80, 40, 50])
P(f"<b>Paired comparison:</b> 13 questions moved to correct ({', '.join(R['paired']['fixed'])}); 2 moved away from correct ({', '.join(R['paired']['broken'])}), both now refused although the original settings answered them. "
  "The gain comes from three changes: 8 excerpts instead of 3 (retrieval hit rate 79.5% to 88.0%), the prompt allowing partial answers, and the refusal second look.")
P("<b>Spot check of 25 random 'correct' answers:</b> no hidden hallucinations; 23 fully correct and 2 (a057, a067) only partial. The strict correct rate is therefore probably 1–3 points below 94%.")
H2("By document (after)")
pd = A["per_doc"]
rows = [["Document", "Correct", "Partial", "Wrong", "Refused", "Unanswerable answered"]]
for name in ["OWASP Top 10 2017", "OWASP API Security Top 10 2019", "OWASP ASVS 4.0.3", "Git Internals"]:
    x = pd[name]
    rows.append([name, f"{x.get('correct',0)}/50", x.get("partial", 0), x.get("wrong", 0), x.get("refused", 0), f"{x.get('una_answered',0)}/25"])
T(rows, [62, 22, 18, 18, 20, 30])
H2("By question type (after)")
pt = A["per_type"]
T([["Type", "Correct", "Refused", "Other"]] + [[t, f"{pt[t].get('correct',0)}/{pt[t]['n']}", pt[t].get("refused", 0), pt[t]["n"] - pt[t].get("correct", 0) - pt[t].get("refused", 0)] for t in ["fact", "list", "explain", "paraphrase"]],
  [50, 40, 40, 40])
P("Paraphrased questions are hardest (44/49): when the question shares few words with the text, retrieval misses more often (4 of the 10 refusals).")

# ------------------------------------------------------------------ 6
H1("6. Manual review of the judge's verdicts")
T([["ID", "Judge said", "Final label", "Reason"],
   ["a021", "partial", "correct", "Gives both GitHub methods (pull request, ticketing system) plus a true third one"],
   ["a024", "wrong", "partial", "\"Restores stashed changes\" is true; it omits that they come back unstaged"],
   ["u048", "partial", "declined correctly", "Says no exact date is given; \"first presented May 2019, Tel Aviv\" is in the document"],
   ["u085", "wrong + hallucination", "declined correctly", "The IoT patching sentence it quotes is in the document (judge false alarm)"],
   ["u045", "wrong + hallucination", "answered (failure)", "Real ASVS text, not invented; counted as a hallucination because it should have declined"],
   ["a095, a191", "-", "correct", "Number-check flags caused by citation format [5, 7], not by numbers"],
   ["a088 (before)", "wrong", "wrong + hallucination", "CWE-285 vs the document's CWE-915: a misattributed fact"],
   ["a199 (before)", "wrong", "partial", "True but incomplete"]],
  [20, 30, 32, 88])

# ------------------------------------------------------------------ 7
H1("7. Project rating")
P("The rating weighs what this evaluation and the earlier audit (28 November) measured. Scores are my judgement against what a production document assistant needs.")
rub = [["Area", "Weight", "Score", "Evidence"],
       ["Grounding and hallucination control", "25%", "9.5", "1/300 hallucination; 0/191 invented facts; 99/100 unanswerables declined; subject check and fact-check layers"],
       ["Answer accuracy and coverage", "20%", "8.5", "94.0% correct on unseen documents; 13 fixed vs 2 regressed; paraphrased questions weaker"],
       ["Retrieval", "15%", "7.0", "Evidence reached the model for 88%; misses drive the remaining refusals; earlier ingestion gaps (OS.pptx slide lost)"],
       ["Reliability and fallback", "10%", "6.5", "Provider fallback works, but free-tier quotas ran out mid-run; p95 latency 4.5 s"],
       ["Security", "15%", "6.5", "Critical OAuth takeover and open upload/delete fixed; shared knowledge base without per-user isolation; unpinned dependencies; ChromaDB advisories"],
       ["Engineering quality and testing", "10%", "8.0", "107 automated tests; reproducible evaluation harness; general fixes, no benchmark-specific rules"],
       ["Production readiness and operations", "5%", "4.0", "No CI, monitoring or alerting; free-tier API keys"],
       ["Weighted total", "100%", "7.8 / 10", "Strong portfolio-grade RAG system; answer quality near production level, operations not yet"]]
T(rub, [44, 14, 16, 96], bold_last=True)
H2("Highest-impact next steps")
BL(["<b>Retrieval:</b> add query rewriting for paraphrased questions, or a stronger reranker; that targets 6 of the 10 remaining refusals.",
    "<b>Document scoping:</b> when a question says \"the document\" or names a standard, restrict retrieval to that document (would have prevented u045).",
    "<b>Security:</b> per-user document collections, pinned dependencies, and the open items from the 28 November audit.",
    "<b>Operations:</b> CI running the 107 tests, paid-tier or rate-aware API keys, and logging of refusals and fact-check actions."])

# ------------------------------------------------------------------ 8
H1("8. Limitations")
BL(["Labels come from an AI judge with manual review of every flagged item and a 25-answer sample; a full human review would be stronger.",
    "Questions were written by an LLM, so they may be easier or more uniform than real user questions; 2–3 may fit more than one document.",
    "All answers used gemini-3.5-flash-lite. An interrupted run on 29 November showed the Groq fallback models answering when Gemini's quota ran out; their hallucination rate was not measured.",
    "The fact-check layer adds about 0.9 s per answer and one extra model call."])

H1("9. Reproduce")
S.append(Preformatted("python3 build_dataset.py          # dataset/eval300.jsonl (300 questions)\npython3 ingest.py                 # chroma_eval300 index (741 chunks)\npython3 run_eval.py before after  # answers, resumable\npython3 judge2.py gemini-3.1-flash-lite before after\npython3 final_numbers.py          # adjudicated metrics + results/final_review_300.csv", code))

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                        title="DocSage 300-Question Evaluation", author="Claude", subject="RAG hallucination and accuracy evaluation")
doc.build(S, onFirstPage=footer, onLaterPages=footer)
print("ok")
