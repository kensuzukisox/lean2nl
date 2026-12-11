"""Collect Lean/English proof pairs from FrenzyMath/Herald_proofs (Hugging Face).

~44.5k Mathlib-based pairs, Lean v4.11.0. The English side was written by an LLM,
so records are tagged english_origin="llm".

Columns (from the dataset card): id, name, formal_theorem, informal_theorem,
formal_proof, informal_proof, commented_proof, header.

Usage:
    python collect/herald.py --inspect 3        # print raw rows first; check the format!
    python collect/herald.py --out data/raw/herald.jsonl
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import has_sorry, make_record, normalize_ws, write_jsonl  # noqa: E402

HF_ID = "FrenzyMath/Herald_proofs"


def strip_trailing_sorry(stmt: str) -> str:
    """'theorem foo : P := by sorry' -> 'theorem foo : P :='"""
    s = stmt.rstrip()
    for tail in (":= by sorry", ":=by sorry", ":= sorry", "by sorry", "sorry"):
        if s.endswith(tail):
            s = s[: -len(tail)].rstrip()
            if tail in ("by sorry", "sorry") and not s.endswith(":="):
                s += " :="
            return s
    return s


def build_lean(row: dict) -> str:
    """Return statement + proof as one Lean snippet.

    The dataset card doesn't say whether `formal_proof` already repeats the theorem
    statement. If the start of the statement appears in the proof we use the proof
    alone; otherwise we prepend the statement (minus any `sorry`).
    """
    stmt = (row.get("formal_theorem") or "").strip()
    proof = (row.get("formal_proof") or "").strip()
    if not stmt:
        return proof
    stmt = strip_trailing_sorry(stmt)
    probe = normalize_ws(stmt.removesuffix(":="))[:60]
    if probe and probe in normalize_ws(proof):
        return proof
    if proof.startswith(":="):
        proof = proof[2:].lstrip()
    if not stmt.endswith(":="):
        stmt += " :="
    return f"{stmt}\n{proof}" if proof.startswith("by") else f"{stmt} by\n{proof}"


def build_english(row: dict) -> str:
    thm = (row.get("informal_theorem") or "").strip()
    prf = (row.get("informal_proof") or "").strip()
    parts = []
    if thm:
        parts.append(f"Theorem. {thm}")
    if prf:
        parts.append(f"Proof. {prf}")
    return "\n\n".join(parts)


def convert(row: dict) -> dict | None:
    lean = build_lean(row)
    english = build_english(row)
    if not lean or not (row.get("informal_proof") or "").strip():
        return None
    if has_sorry(lean):
        return None
    return make_record(
        source="herald",
        local_id=str(row.get("id")),
        lean=lean,
        english=english,
        english_origin="llm",
        lean_name=row.get("name"),
        meta={
            "header": row.get("header"),
            "commented_proof": row.get("commented_proof"),
            "lean_version": "v4.11.0",
        },
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw/herald.jsonl")
    ap.add_argument("--inspect", type=int, default=0, help="print N raw rows and exit")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    from datasets import load_dataset  # imported here so tests don't need it

    ds = load_dataset(HF_ID, split="train")
    print(f"loaded {len(ds)} rows; columns = {ds.column_names}")

    if args.inspect:
        for row in ds.select(range(args.inspect)):
            print("=" * 80)
            for k, v in row.items():
                print(f"--- {k}:\n{str(v)[:800]}")
            print("--- built lean:\n" + build_lean(row)[:800])
        return

    rows = ds if args.limit is None else ds.select(range(min(args.limit, len(ds))))
    kept, dropped = [], 0
    for row in rows:
        rec = convert(row)
        if rec is None:
            dropped += 1
        else:
            kept.append(rec)
    n = write_jsonl(args.out, kept)
    print(f"wrote {n} records to {args.out} (dropped {dropped}: empty or contains sorry)")


if __name__ == "__main__":
    main()
