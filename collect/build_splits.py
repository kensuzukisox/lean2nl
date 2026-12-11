"""Merge every collected source, deduplicate, filter, and write train/val/test splits.

Inputs:  data/raw/*.jsonl      (herald, blueprint_*)
         data/manual/*.jsonl   (your hand-curated gold pairs, test-only)
Outputs: data/processed/
           train.jsonl, val.jsonl         Herald + blueprints not held out
           test_herald.jsonl              in-distribution, LLM-written English
           test_blueprint.jsonl           held-out blueprint projects, human English
           test_gold.jsonl                your manual set, human English
           eval_human.jsonl, eval_llm.jsonl   copies of data/eval/{human,llm}_pool.jsonl
           eval_neighbors.jsonl           nearest remaining train record for every eval/test proof
           removed_near_dups.jsonl        train/val records dropped as near-duplicates
           stats.json

Splitting rules (so test sets don't leak into training):
  * Herald is split by Lean namespace (e.g. all of `Finset.sum_*` stays together),
    so near-duplicate lemmas can't land on both sides.
  * Blueprints are split by whole project (--heldout-blueprints).
  * Manual/gold pairs are only ever test data.
  * Any training/val record whose Lean code matches a test record is removed.
  * Eval pools from collect/select_eval.py (data/eval/human_pool.jsonl, llm_pool.jsonl)
    and their near-duplicates leave train/val too. Near-duplicate = token 3-gram Jaccard
    >= --near-dup-threshold (0.4) against any eval or test proof (collect/similarity.py).

LaTeX cleanup of the training targets (train/val only; collect/latex.py):
  * one delimiter style ($...$, $$...$$), project macros expanded, blueprint bookkeeping
    (\\lean, \\uses, \\label, \\cite, ...) removed, cross-references turned into words;
  * a target that still doesn't render with KaTeX is dropped.
  Eval/test sets keep their original English: the model never trains on it.

Usage:
    python collect/build_splits.py --heldout-blueprints pfr flt3
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import clean_lean, content_hash, lean_problems, read_jsonl, write_jsonl  # noqa: E402
from latex import clean_english, latex_problems, macros_for  # noqa: E402
from similarity import max_jaccard  # noqa: E402

EVAL_POOLS = {"eval_human": "human_pool.jsonl", "eval_llm": "llm_pool.jsonl"}


def load_dir(d: Path) -> list[dict]:
    out = []
    for p in sorted(d.glob("*.jsonl")):
        out.extend(read_jsonl(p))
    return out


def length_ok(r: dict, a: argparse.Namespace) -> bool:
    return (
        0 < len(r["lean"]) <= a.max_lean_chars
        and a.min_english_chars <= len(r["english"]) <= a.max_english_chars
    )


def dedupe(records: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in records:
        h = content_hash(r["lean"])
        if h not in seen:
            seen.add(h)
            out.append(r)
    return out


def namespace_of(r: dict) -> str:
    name = r.get("lean_name") or r["id"]
    return name.rsplit(".", 1)[0] if "." in name else name


def group_split(records: list[dict], n_val: int, n_test: int, seed: int) -> tuple[list, list, list]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        groups[namespace_of(r)].append(r)
    keys = sorted(groups, key=lambda k: hashlib.md5(f"{seed}:{k}".encode()).hexdigest())
    # big namespaces (e.g. `Nat`) would dominate a small test set; keep them in train
    max_group = max(1, min(n_val, n_test) // 10)
    train, val, test = [], [], []
    for k in keys:
        g = groups[k]
        if len(g) <= max_group and len(test) < n_test:
            test.extend(g)
        elif len(g) <= max_group and len(val) < n_val:
            val.extend(g)
        else:
            train.extend(g)
    random.Random(seed).shuffle(train)
    return train, val, test


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--manual", default="data/manual")
    ap.add_argument("--eval-dir", default="data/eval", help="output of collect/select_eval.py draw")
    ap.add_argument("--prompt-examples", default="prompts/examples.md", help="few-shot examples (kept out of training)")
    ap.add_argument("--near-dup-threshold", type=float, default=0.4,
                    help="drop train/val records this similar to any eval/test proof (1.0 = exact only)")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--heldout-blueprints", nargs="*", default=[], help="blueprint names used only for testing")
    ap.add_argument("--herald-val", type=int, default=500)
    ap.add_argument("--herald-test", type=int, default=500)
    ap.add_argument("--max-lean-chars", type=int, default=4000)
    ap.add_argument("--max-english-chars", type=int, default=3000)
    ap.add_argument("--min-english-chars", type=int, default=40)
    ap.add_argument("--include-example-gold", action="store_true",
                    help="keep the two EXAMPLE records shipped in data/manual/gold.jsonl")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    raw = load_dir(Path(a.raw))
    manual = load_dir(Path(a.manual)) if Path(a.manual).is_dir() else []
    if not a.include_example_gold:
        manual = [r for r in manual if "EXAMPLE" not in str(r.get("meta", {}).get("origin_note", ""))]

    before = Counter(r["source"] for r in raw + manual)
    # data cleaning (2026-12-08): strip collector artifacts, drop Lean 3 and garbled records
    bad = Counter()
    kept = []
    for r in raw:
        r["lean"] = clean_lean(r["lean"])
        problems = lean_problems(r["lean"])
        if problems:
            bad[f'{r["source"]}:{problems[0]}'] += 1
        else:
            kept.append(r)
    raw = kept
    raw = dedupe([r for r in raw if length_ok(r, a)])
    manual = dedupe(manual)  # no length filter on gold: you chose these on purpose

    herald = [r for r in raw if r["source"] == "herald"]
    bp = [r for r in raw if r["source"].startswith("blueprint:")]
    other = [r for r in raw if r["source"] != "herald" and not r["source"].startswith("blueprint:")]

    held = {f"blueprint:{n}" for n in a.heldout_blueprints}
    test_bp = [r for r in bp if r["source"] in held]
    train_bp = [r for r in bp if r["source"] not in held]

    h_train, h_val, h_test = group_split(herald, a.herald_val, a.herald_test, a.seed)

    # blueprint/other training data: 90/10 train/val
    rest = train_bp + other
    random.Random(a.seed).shuffle(rest)
    n_rest_val = len(rest) // 10
    train = h_train + rest[n_rest_val:]
    val = h_val + rest[:n_rest_val]

    eval_sets = {}
    for name, fname in EVAL_POOLS.items():
        path = Path(a.eval_dir) / fname
        eval_sets[name] = list(read_jsonl(path)) if path.exists() else []
    # the few-shot examples in prompts/examples.md are shown in every prompt, so they stay out of training too
    ex_path = Path(a.prompt_examples)
    ex_ids = set(re.findall(r"^Source:\s*(\S+)", ex_path.read_text(encoding="utf-8"), re.M)) if ex_path.exists() else set()
    prompt_examples = [r for r in raw if r["id"] in ex_ids]
    held_out = {"test_herald": h_test, "test_blueprint": test_bp, "test_gold": manual, **eval_sets,
                "prompt_examples": prompt_examples}
    held_all = [r for recs in held_out.values() for r in recs]

    # leakage guard 1: nothing in train/val may share an id or Lean code with any held-out set
    held_hashes = {content_hash(r["lean"]) for r in held_all}
    held_ids = {r["id"] for r in held_all}
    n_before = len(train) + len(val)
    train = [r for r in train if content_hash(r["lean"]) not in held_hashes and r["id"] not in held_ids]
    val = [r for r in val if content_hash(r["lean"]) not in held_hashes and r["id"] not in held_ids]
    n_exact = n_before - len(train) - len(val)

    # leakage guard 2: near-duplicates (e.g. `range_inl` when `range_inr` is an eval proof)
    held_lean = [r["lean"] for r in held_all]
    removed = []

    def drop_near(recs: list[dict]) -> list[dict]:
        sim, idx = max_jaccard(held_lean, [r["lean"] for r in recs])
        keep = []
        for r, s_, i in zip(recs, sim, idx):
            if s_ >= a.near_dup_threshold:
                removed.append({"id": r["id"], "similarity": round(float(s_), 4), "nearest_heldout": held_all[i]["id"]})
            else:
                keep.append(r)
        return keep

    train, val = drop_near(train), drop_near(val)

    # LaTeX cleanup of the training targets (2026-12-08, see module docstring)
    latex_dropped = Counter()

    def clean_targets(recs: list[dict]) -> list[dict]:
        keep = []
        for r in recs:
            from_tex = bool((r.get("meta") or {}).get("english_is_latex"))
            r["english"] = clean_english(r["english"], macros_for(r["source"]), latex_source=from_tex)
            if latex_problems(r["english"]):
                latex_dropped[r["source"]] += 1
            else:
                keep.append(r)
        return keep

    train, val = clean_targets(train), clean_targets(val)
    random.Random(a.seed).shuffle(train)

    # similarity of every held-out proof to its nearest remaining training record (for the report)
    sim, idx = max_jaccard([r["lean"] for r in train], held_lean)
    set_of = {id(r): name for name, recs in held_out.items() for r in recs}
    neighbors = [
        {"id": r["id"], "set": set_of[id(r)], "nearest_train": train[i]["id"] if i >= 0 else None,
         "similarity": round(float(s_), 4)}
        for r, s_, i in zip(held_all, sim, idx)
    ]

    out = Path(a.out)
    splits = {"train": train, "val": val, **held_out}
    for name, recs in splits.items():
        if name in EVAL_POOLS and not recs:
            continue  # no eval draw yet
        write_jsonl(out / f"{name}.jsonl", recs)
    write_jsonl(out / "eval_neighbors.jsonl", neighbors)
    write_jsonl(out / "removed_near_dups.jsonl", sorted(removed, key=lambda d: -d["similarity"]))

    stats = {
        "collected_per_source": dict(before),
        "split_sizes": {k: len(v) for k, v in splits.items()},
        "split_by_source": {k: dict(Counter(r["source"] for r in v)) for k, v in splits.items()},
        "english_origin": {k: dict(Counter(r["english_origin"] for r in v)) for k, v in splits.items()},
        "dropped_bad_lean": dict(bad),
        "dropped_latex_does_not_render": dict(latex_dropped),
        "leakage_removed": {"exact_or_same_id": n_exact, "near_duplicates": len(removed),
                            "near_dup_threshold": a.near_dup_threshold},
        "nearest_train_similarity": {
            name: {"median": round(float(np.median(v)), 3), "max": round(float(np.max(v)), 3)}
            for name in held_out
            if (v := [n["similarity"] for n in neighbors if n["set"] == name])
        },
        "args": vars(a),
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats["split_sizes"], indent=2))
    print("leakage removed:", stats["leakage_removed"])
    if not any(eval_sets.values()):
        print("note: no eval pools yet - run collect/select_eval.py (candidates, screening, draw)")
    if not manual:
        print("note: test_gold is empty - add your own pairs to data/manual/*.jsonl")


if __name__ == "__main__":
    main()
