# eval300: 300-question benchmark (30 Nov 2026)

- `sources/`: the 4 openly licensed PDFs (OWASP Top 10 2017, OWASP API Security Top 10 2019,
  OWASP ASVS 4.0.3: CC BY-SA 4.0; Git Internals by Scott Chacon: CC BY-SA 3.0).
- `dataset/eval300.jsonl` and `eval300.csv`: 200 answerable + 100 unanswerable questions.
- `results/`: raw answers (before/after), judge verdicts, `final_numbers.json`,
  `final_review_300.csv` (per-question labels after manual review).
- Report: `docs/DocSage_300Q_Evaluation.pdf`.

Pipeline: `build_dataset.py` -> `ingest.py` -> `run_eval.py before after` ->
`judge2.py gemini-3.1-flash-lite before after` -> `final_numbers.py` -> `make_report300.py`.

Note: the scripts were run from /home/claude/eval300 and the repo at
/home/claude/bonagirisaiabhishek5363180-bit/rag-project; edit those absolute paths
(top of each script) before re-running on your machine. They read API keys from the repo's .env.
