# piqb: PROSE Issue Quality Benchmark runner (no AI by default)

`python3 -m piqb ISSUE.pdf --out DIR [--offline] [--snapshots data/evidence] [--engine ollama --model qwen2.5:7b]`

Reads only the PDF and the `issue.json` attached inside it (Piquet's machine-readable copy). Scoring is PIQB 2.0.0's,
kept verbatim in `score.py` with the benchmark's own unit tests (`tests/test_piqb_score.py`); `benchmark.json` and
`ASSESSMENT.md` are the benchmark's files unchanged. `engine.py` builds the rows without AI: each printed claim checked
against its retrieved source page (value, unit, nearby words, negation), the issue's map, wording and preflight checks,
and the claims' times. `--offline` reads no page: external claims stay UNTESTED and the score is PROVISIONAL (capped at
6.99). `llm.py` is the optional Ollama plugin: its yes lifts a claim to QUALIFIED at most, never VERIFIED.

Exit 0 = recommend release (a person still signs off); 2 = hold. Piquet keeps every build under
`data/encyclopedia/builds/<id>/` with its score; only an approved build goes on Wormhole.
