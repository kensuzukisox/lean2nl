"""Post-hoc checks for the report's Discussion (NOT pre-registered; run after the ratings were unblinded).

    uv run python experiment/posthoc.py        # prints the numbers in report Section IV-F

1. Lean vocabulary: share of proofs that use words describing Lean's mechanics ("the goal", "tactic", ...),
   for the reference English and every system. A judge-free check of "the model narrates the Lean".
2. What predicts the student's rating gap? Spearman correlation, over the rated eval_human pairs, between
   the student's understandability difference (fine-tuned - base) and the same difference in length,
   Lean vocabulary, and the LLM judge's "follows the Lean" and correctness scores.
3. The student's free-text notes, with the A/B sides unblinded.
"""
import re
import sys
from pathlib import Path
from statistics import mean

from scipy.stats import spearmanr, wilcoxon

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze import judge_table, read_jsonl  # noqa: E402
from prompt import ROOT  # noqa: E402
from view_outputs import student_view  # noqa: E402

SYSTEM = "both"  # the student-rated fine-tuned system
# Words about Lean's mechanics rather than the mathematics. Ordinary proof words ("lemma", "hypothesis") are
# deliberately left out: human-written proofs use them too.
LEAN_WORDS = re.compile(r"\b(the goal|goals?|tactics?|rewrit\w*|simp\b|simplif\w* the goal|subsingleton|finite type"
                        r"|instances?|coercions?|extensionality|introduc\w+ \w+ as a new variable|definitionally"
                        r"|by definition of the)\b", re.IGNORECASE)
FOLLOWS = {"yes": 2, "partly": 1, "no": 0}  # judge tag -> number


def lean_rate(text: str) -> float:
    """Lean-mechanics words per 100 words."""
    return 100 * len(LEAN_WORDS.findall(text)) / max(1, len(text.split()))


def has_lean_words(text: str) -> bool:
    return LEAN_WORDS.search(text) is not None


def main() -> None:
    # --- 1. Lean vocabulary ---
    print("1. Share of texts with Lean-mechanics words")
    herald_refs = [r["english"] for r in read_jsonl(ROOT / "data/eval/llm_pool.jsonl") if r["source"] == "herald"]
    print(f"   Herald reference English (eval_llm): {mean(map(has_lean_words, herald_refs)):.0%}")
    train = ROOT / "data/processed/train.jsonl"  # not on GitHub (too big): rebuild with `bash get_herald.sh`
    if train.exists():
        human_refs = [r["english"] for r in read_jsonl(train) if r["english_origin"] == "human"]
        print(f"   human reference English (train):     {mean(map(has_lean_words, human_refs)):.0%}")
    else:
        print("   human reference English (train):     skipped, data/processed/train.jsonl missing")
    for set_name in ("eval_human", "eval_llm"):
        for system in ("base", "both", "human", "herald_matched"):
            path = ROOT / "outputs" / system / f"{set_name}.jsonl"
            if path.exists():
                outs = [o["output"] for o in read_jsonl(path)]
                print(f"   {set_name:10s} {system:15s} {mean(map(has_lean_words, outs)):.0%}")
    base = {o["id"]: o for o in read_jsonl(ROOT / "outputs/base/eval_human.jsonl")}
    ft = {o["id"]: o for o in read_jsonl(ROOT / "outputs" / SYSTEM / "eval_human.jsonl")}
    p = wilcoxon([lean_rate(ft[i]["output"]) for i in base], [lean_rate(base[i]["output"]) for i in base]).pvalue
    print(f"   eval_human base vs {SYSTEM}, words per 100: paired Wilcoxon p = {p:.1e}")

    # --- 2. What goes with the student's rating gap? ---
    student = student_view(SYSTEM)
    judge = judge_table(SYSTEM, "eval_human")
    ids = [i for i, r in student.items() if not r["skip"]]
    d_under = [student[i]["ft_u"] - student[i]["base_u"] for i in ids]
    diffs = {
        "length (tokens)": [ft[i]["n_output_tokens"] - base[i]["n_output_tokens"] for i in ids],
        "Lean words per 100": [lean_rate(ft[i]["output"]) - lean_rate(base[i]["output"]) for i in ids],
        "judge follows-Lean": [mean(FOLLOWS[x] for x in judge[i]["follows"]["ft"])
                               - mean(FOLLOWS[x] for x in judge[i]["follows"]["base"]) for i in ids],
        "judge correctness": [judge[i]["ft"]["correctness"] - judge[i]["base"]["correctness"] for i in ids],
    }
    print(f"\n2. Student understandability difference vs other differences (n = {len(ids)} rated pairs)")
    for name, x in diffs.items():
        r = spearmanr(d_under, x)
        print(f"   {name:20s} Spearman rho = {r.statistic:+.2f}, p = {r.pvalue:.3f}")
    longer = [d for d, n in zip(d_under, diffs["length (tokens)"]) if n > 0]
    not_longer = [d for d, n in zip(d_under, diffs["length (tokens)"]) if n <= 0]
    print(f"   fine-tuned longer in {len(longer)} pairs: mean difference {mean(longer):+.2f}")
    print(f"   fine-tuned not longer in {len(not_longer)} pairs: mean difference {mean(not_longer):+.2f}")

    # --- 3. Notes ---
    print("\n3. Student notes (A/B replaced by the system names)")
    import json
    key = json.loads((ROOT / "data/eval/rating_key.json").read_text())["key"]
    notes = {}
    for r in read_jsonl(ROOT / "data/eval/ratings.jsonl"):  # append-only: the last note wins
        if r["item"].startswith("eval") and r.get("note"):
            notes[r["item"]] = r["note"]
    for item, note in notes.items():
        k = key[item]
        print(f"   {k['id']:14s} A={k['A']:5s} B={k['B']:5s} | {note}")


if __name__ == "__main__":
    main()
