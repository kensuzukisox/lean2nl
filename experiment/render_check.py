"""Secondary metric: how often does a system's output fail to render? (PROTOCOL.md, added 2026-12-08)

An output "renders" if, on the rating page (KaTeX 0.16.11, delimiters $...$, $$...$$, \\(...\\), \\[...\\]):
  (a) every math delimiter is closed,
  (b) KaTeX accepts every formula, and
  (c) no LaTeX command is left in the plain text (the reader would see raw source).
The check is collect/latex.py:latex_problems, the same function used to clean the training data.
Both delimiter styles count as fine, so the base model isn't penalized for writing \\( \\).

    uv run python experiment/render_check.py --runs base            # one system
    uv run python experiment/render_check.py --runs base finetuned  # compare (paired, McNemar)

Writes outputs/<run>/render_check.jsonl (one line per output, with the reasons) and prints the
failure rate per run and set. With two runs, it also prints a paired exact McNemar test on the
proofs both runs translated.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collect"))
from latex import latex_problems  # noqa: E402

SETS = ["eval_human", "eval_llm", "test_blueprint", "val"]


def check_run(run_dir: Path) -> dict[tuple[str, str], bool]:
    """Check every output of one run; returns {(set, id): renders}."""
    renders, rows = {}, []
    for set_name in SETS:
        path = run_dir / f"{set_name}.jsonl"
        if not path.exists():
            continue
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            problems = latex_problems(r["output"])
            renders[(set_name, r["id"])] = not problems
            rows.append({"id": r["id"], "set": set_name, "renders": not problems, "problems": problems,
                         "hit_token_limit": r.get("hit_token_limit", False)})
    with (run_dir / "render_check.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return renders


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="+", required=True, help="run folder names under outputs/")
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    a = ap.parse_args()

    results = {run: check_run(Path(a.out) / run) for run in a.runs}

    print(f"{'run':16} {'set':16} {'n':>5} {'fail':>5} {'fail rate':>9}")
    for run, renders in results.items():
        for set_name in SETS:
            vals = [ok for (s, _), ok in renders.items() if s == set_name]
            if vals:
                fails = vals.count(False)
                print(f"{run:16} {set_name:16} {len(vals):5} {fails:5} {fails / len(vals):9.1%}")

    if len(a.runs) == 2:
        # paired comparison on the same proofs: only proofs where exactly one system fails carry information
        r1, r2 = (results[run] for run in a.runs)
        print(f"\npaired, exact McNemar ({a.runs[0]} vs {a.runs[1]}):")
        for set_name in SETS:
            keys = [k for k in r1 if k[0] == set_name and k in r2]
            if not keys:
                continue
            only1 = sum(1 for k in keys if not r1[k] and r2[k])  # run 1 fails, run 2 renders
            only2 = sum(1 for k in keys if r1[k] and not r2[k])
            p = binomtest(only1, only1 + only2, 0.5).pvalue if only1 + only2 else 1.0
            print(f"  {set_name:16} n={len(keys):4}  only {a.runs[0]} fails: {only1:3}  "
                  f"only {a.runs[1]} fails: {only2:3}  p = {p:.3g}")


if __name__ == "__main__":
    main()
