"""python3 -m piqb ISSUE.pdf --out DIR [--engine none|ollama] [--model qwen2.5:7b] [--offline] [--snapshots DIR [--keep]]

Scores a PROSE PDF with PIQB 2.0.0 from the PDF and its attached issue.json only. Exit 0 = recommend release (human
sign-off still required), 2 = hold."""
import argparse, hashlib, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from piqb.engine import assess, write, default_fetch, SPEC  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("issue")
    p.add_argument("--out", required=True)
    p.add_argument("--engine", choices=("none", "ollama"), default="none")
    p.add_argument("--model", default="qwen2.5:7b")
    p.add_argument("--ollama", default="http://127.0.0.1:11434")
    p.add_argument("--offline", action="store_true", help="read no source pages: external claims stay UNTESTED")
    p.add_argument("--snapshots", help="a folder of kept source snapshots, tried before any fetch")
    p.add_argument("--keep", action="store_true", help="keep each page read into --snapshots, so the next run reads the same text")
    a = p.parse_args(argv)
    pdf = open(a.issue, "rb").read()
    plugin = None
    if a.engine == "ollama":
        from piqb.llm import Ollama
        plugin = Ollama(a.model, a.ollama)
    s, rows = assess(pdf, None if a.offline else default_fetch, a.snapshots, plugin, bool(a.keep and a.snapshots))
    ident = {"issue": os.path.basename(a.issue), "sha256": hashlib.sha256(pdf).hexdigest(), "benchmark": SPEC["version"],
             "engine": a.engine + (f" ({a.model})" if plugin else ""), "offline": a.offline, "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    s = write(a.out, s, rows, ident)
    print(f"{s['score']:.2f}/10.00 — {s['decision']}")
    return 0 if s["decision"].startswith("RECOMMEND") else 2


if __name__ == "__main__":
    sys.exit(main())
