"""Select the evaluation proofs (see PROTOCOL.md, "Test sets").

Steps, with the student's statement screening in between:

  1. candidates: pull eval candidates and write a screening sheet.
       python collect/select_eval.py candidates
     Writes data/eval/screening.csv (statements only, no proofs, no model output) and
     data/eval/candidates.jsonl (the full records behind each row).
     Screen with `python collect/screen.py` (browser page, saves into the CSV).
     Criterion the student used: "Can I look at proofs for this statement and
     reliably evaluate their quality?" (y / n).

  1b. more: append another screening round for domains short of approvals,
     continuing the same seeded order (rows already shown are skipped):
       python collect/select_eval.py more --add algebra=15 topology=20 linear_algebra=30
     Round 2 (2026-12-08) narrowed algebra and linear algebra (NARROW_ROUND2) to the
     kind of statement approved in round 1, because round 1 approved only 8 and 3.

  2. draw: randomly draw the final eval sets from the approved rows.
       python collect/select_eval.py draw
     Writes data/eval/human_pool.jsonl   10 per human-judged domain (50 total)
            data/eval/llm_pool.jsonl     200 Herald proofs from other areas + 40 competition
            data/eval/draw_log.json      seeds, counts, which rows were approved

Then rebuild the splits so these proofs (and near-duplicates) leave train/val:
       python collect/build_splits.py --heldout-blueprints pfr unit_fractions

Candidate sources:
  * Herald (Mathlib, Lean v4.11): the five course domains, chosen by declaration name
    (see DOMAIN_RULES). Its English statement (LLM-written) is shown for screening.
  * Competition: Mathlib Archive/Imo and Compfiles (both current Lean), cloned by
    collect/clone_blueprints.sh into repos/. The Lean input is the whole cleaned
    file (helper lemmas + main problem), since the helpers are part of the proof.

Every candidate has 5-40 proof lines (--min-lines/--max-lines).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blueprint import parse_lean_file  # noqa: E402
from common import (  # noqa: E402
    content_hash,
    has_sorry,
    lean_problems,
    proof_lines,
    read_jsonl,
    split_statement_proof,
    strip_lean_comments,
    write_jsonl,
)

# Round-1 screening included competition; the student then excluded the genre from
# human judgement (too slow to judge reliably), so competition proofs go to the LLM pool.
SCREEN_DOMAINS = ["algebra", "real_analysis", "complex_analysis", "topology", "linear_algebra", "competition"]
HUMAN_DOMAINS = ["algebra", "real_analysis", "complex_analysis", "topology", "linear_algebra"]

# Round-2 narrowing, chosen from the round-1 answers: approved algebra was group theory
# (ideals/ring homs were rejected); approved linear algebra was concrete matrix/dimension
# facts (general modules, bilinear forms, duals were rejected).
_LA_KEEP = re.compile(r"\b(det|inv|nonsing|transpose|trace|rank|diagonal|mulVec|adjugate|eigen|finrank|FiniteDimensional)", re.I)
_LA_DROP = re.compile(r"BilinForm|Dual|TensorProduct|charpoly|Polynomial|Finsupp|DFinsupp|Lie|Quaternion|Matroid|"
                      r"toLin'|Algebra|Module R|→ₛₗ|≃ₛₗ|CommRing|Semiring|Filter|‖")
NARROW_ROUND2 = {
    "algebra": lambda r: not re.match(r"(Ideal|RingHom|RingEquiv|Subring)\b", r.get("lean_name") or ""),
    "linear_algebra": lambda r: bool(_LA_KEEP.search(r["meta"]["lean_statement"]))
    and not _LA_DROP.search(r["meta"]["lean_statement"]),
}

# Domain rules for Herald, by declaration name. `prefixes` match a namespace
# (`Subgroup` matches `Subgroup.foo` and `Subgroup.Normal.bar`); `roots` match the
# start of a name with no namespace (`isOpen_iff` has no dot). Checked in this
# order, first hit wins. Screening removes what isn't first-semester level.
DOMAIN_RULES: dict[str, dict[str, list[str]]] = {
    "complex_analysis": {
        "prefixes": ["Complex", "circleIntegral", "DiffContOnCl", "AnalyticAt", "AnalyticOn",
                     "DifferentiableOn", "Differentiable"],
        "roots": ["circleIntegral_"],
    },
    "topology": {
        "prefixes": ["IsOpen", "IsClosed", "IsCompact", "IsConnected", "IsPreconnected", "Continuous",
                     "ContinuousOn", "ContinuousAt", "TopologicalSpace", "Homeomorph", "Dense", "IsClopen",
                     "ConnectedComponents", "connectedComponent", "IsPathConnected", "CompactSpace",
                     "T2Space", "nhds"],
        "roots": ["isOpen_", "isClosed_", "isCompact_", "isConnected_", "isPreconnected_", "continuous_",
                  "continuousOn_", "continuousAt_", "closure_", "interior_", "frontier_", "dense_",
                  "isClopen_", "nhds_", "mem_nhds"],
    },
    "linear_algebra": {
        "prefixes": ["LinearMap", "Submodule", "Matrix", "Basis", "LinearIndependent", "LinearEquiv",
                     "Module.End", "FiniteDimensional", "Module.finrank", "Module.rank", "Orthonormal"],
        "roots": ["linearIndependent_", "finrank_", "rank_", "det_", "span_", "eigen"],
    },
    "algebra": {
        "prefixes": ["Subgroup", "QuotientGroup", "MonoidHom", "MulEquiv", "Equiv.Perm", "IsCyclic", "Ideal",
                     "RingHom", "RingEquiv", "Subring", "Sylow", "MulAction", "Submonoid", "Group",
                     "CommGroup", "orderOf", "Monoid.exponent", "ConjAct"],
        "roots": ["orderOf_", "zpow_", "card_subgroup", "mul_inv", "inv_mul", "isCyclic_",
                  "isSimpleGroup_"],
    },
    "real_analysis": {
        "prefixes": ["Real", "deriv", "HasDerivAt", "HasDerivWithinAt", "intervalIntegral", "Metric",
                     "CauchySeq", "Monotone", "Antitone", "Summable", "HasSum", "Filter.Tendsto"],
        "roots": ["tendsto_", "deriv_", "hasDerivAt_", "cauchySeq_", "summable_", "exists_deriv",
                  "exists_hasDerivAt", "image_le_of"],
    },
}

APPROVE_YES = {"y", "yes", "1", "x", "true", "ok"}
CSV_FIELDS = ["row", "cand_id", "domain", "english_statement", "lean_statement", "approve", "note"]


# --------------------------------------------------------------------------- Herald

def herald_domain(name: str, lean: str) -> str | None:
    for domain, rule in DOMAIN_RULES.items():
        if any(name == p or name.startswith(p + ".") for p in rule["prefixes"]) or (
            "." not in name and any(name.startswith(r) for r in rule["roots"])
        ):
            # `Differentiable*` etc. count as complex analysis only over ℂ
            if domain == "complex_analysis" and not name.startswith("Complex") and "ℂ" not in split_statement_proof(lean)[0]:
                continue
            return domain
    return None


def herald_english_statement(english: str) -> str:
    stmt = english.split("\n\nProof. ", 1)[0]
    return stmt.removeprefix("Theorem. ").strip()


def load_herald(path: Path, min_lines: int, max_lines: int) -> list[dict]:
    """Herald records in the length range, deduplicated, tagged with domain + proof_lines."""
    out, seen = [], set()
    for r in read_jsonl(path):
        n = proof_lines(r["lean"])
        if not (min_lines <= n <= max_lines) or len(r["lean"]) > 4000:
            continue
        h = content_hash(r["lean"])
        if h in seen:
            continue
        seen.add(h)
        name = r.get("lean_name") or ""
        out.append({
            **r,
            "meta": {
                "domain": herald_domain(name, r["lean"]),
                "proof_lines": n,
                "english_statement": herald_english_statement(r["english"]),
                "lean_statement": split_statement_proof(r["lean"])[0],
                "lean_version": "v4.11.0",
            },
        })
    return out


# ---------------------------------------------------------------------- Competition

MODULE_DOC_RE = re.compile(r"/-!(.*?)-/", re.S)
PROBLEM_FILE_RE = re.compile(r"^problem_file\b(?:\s*\{.*?\}[ \t]*$)?", re.S | re.M)
DROP_LINE_RE = re.compile(
    r"^(?:module\b|(?:public\s+)?import\b|@\[expose\]|public section|noncomputable section|"
    r"snip (?:begin|end)|namespace\b|section\b|end\b|set_option linter)"
)
PROBLEM_RE = re.compile(r"^problem\s+(?P<name>[^\s:({\[]+)", re.M)


def clean_competition_file(text: str) -> tuple[str, str, str | None]:
    """Return (lean body, English problem statement, main declaration name or None).

    Removes comments, imports, namespace/section lines and Compfiles markup;
    renames Compfiles' `problem` to `theorem` and `determine` to `abbrev`.
    """
    doc_m = MODULE_DOC_RE.search(text)
    doc = doc_m.group(1).strip() if doc_m else ""
    pm = PROBLEM_RE.search(text)
    main = pm.group("name") if pm else None
    body = strip_lean_comments(text)
    body = PROBLEM_FILE_RE.sub("", body)
    lines = [ln.rstrip() for ln in body.splitlines() if not DROP_LINE_RE.match(ln)]
    body = "\n".join(lines)
    body = re.sub(r"^problem(\s)", r"theorem\1", body, flags=re.M)
    body = re.sub(r"^determine(\s)", r"abbrev\1", body, flags=re.M)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    # The English in the module doc: drop a leading "# IMO 1959 Q1" style title line
    doc_lines = doc.splitlines()
    title = doc_lines[0].lstrip("# ").strip() if doc_lines and doc_lines[0].startswith("#") else ""
    english = "\n".join(doc_lines[1:] if title else doc_lines).strip()
    if title and not title.endswith((".", "!", "?", ":")):
        title += "."
    return body, f"{title} {english}".strip(), main


def problem_key(stem: str) -> str:
    """Imo1959Q1 / Imo1959P1 -> imo1959_1, so Archive and Compfiles copies dedupe."""
    m = re.match(r"([A-Za-z]+)(\d{4})[QP](\d+)([a-z]?)$", stem)
    return f"{m.group(1).lower()}{m.group(2)}_{m.group(3)}{m.group(4)}" if m else stem.lower()


def load_competition(archive: Path, compfiles: Path, min_lines: int, max_lines: int) -> tuple[list[dict], Counter]:
    stats: Counter = Counter()
    files = []
    if archive.is_dir():
        files += [("archive", p) for p in sorted(archive.glob("*.lean"))]
    if compfiles.is_dir():
        files += [("compfiles", p) for p in sorted(compfiles.glob("*.lean"))]
    by_key: dict[str, dict] = {}
    for origin, p in files:
        stats[f"{origin}_files"] += 1
        text = p.read_text(encoding="utf-8")
        if has_sorry(text):
            stats["dropped_sorry"] += 1
            continue
        body, english, main = clean_competition_file(text)
        decls = [d for d in parse_lean_file(body) if re.match(r"(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)*(?:theorem|lemma)\b", d.source)]
        if not decls:
            stats["dropped_no_theorem"] += 1
            continue
        if main is None:  # Archive: the theorem named after the file, else the last one
            want = problem_key(p.stem).replace("_", "_q") if origin == "archive" else ""
            main = next((d.full_name for d in decls if d.full_name.lower() == want), decls[-1].full_name)
        main_decl = next((d for d in decls if d.full_name.split(".")[-1] == main.split(".")[-1]), decls[-1])
        n = sum(proof_lines(d.source) for d in decls)
        if not (min_lines <= n <= max_lines):
            stats["dropped_length"] += 1
            continue
        key = problem_key(p.stem)
        if key in by_key and by_key[key]["meta"]["origin"] == "archive":
            stats["dropped_duplicate"] += 1
            continue  # prefer the Archive copy (plain Mathlib style)
        if key in by_key:
            stats["dropped_duplicate"] += 1
        tags = re.findall(r"\.(Algebra|NumberTheory|Combinatorics|Inequality|Geometry|Logic)\b", text.split("/-!")[0])
        by_key[key] = {
            "id": f"competition:{origin}:{p.stem}",
            "source": f"competition:{origin}",
            "english_origin": "human",
            "lean": body,
            "english": f"Problem. {english}" if english else "",
            "lean_name": main,
            "meta": {
                "domain": "competition",
                "origin": origin,
                "file": p.name,
                "problem_key": key,
                "proof_lines": n,
                "n_theorems": len(decls),
                "english_statement": english,
                "lean_statement": split_statement_proof(main_decl.source)[0],
                "tags": sorted(set(tags)),
                "lean_note": "comments stripped; Compfiles `problem`->`theorem`, `determine`->`abbrev`",
            },
        }
    stats["kept"] = len(by_key)
    return sorted(by_key.values(), key=lambda r: r["id"]), stats


# ---------------------------------------------------------------------------- steps

def stable_shuffle(items: list[dict], seed: int, salt: str) -> list[dict]:
    return sorted(items, key=lambda r: hashlib.md5(f"{seed}:{salt}:{r['id']}".encode()).hexdigest())


def cmd_candidates(a: argparse.Namespace) -> None:
    out = Path(a.out)
    sheet = out / "screening.csv"
    if sheet.exists() and not a.force:
        with sheet.open(encoding="utf-8-sig", newline="") as f:
            if any((row.get("approve") or "").strip() for row in csv.DictReader(f)):
                sys.exit(f"{sheet} already has screening answers; refusing to overwrite (use --force)")

    herald = load_herald(Path(a.herald), a.min_lines, a.max_lines)
    comp, comp_stats = load_competition(Path(a.archive), Path(a.compfiles), a.min_lines, a.max_lines)
    pools: dict[str, list[dict]] = defaultdict(list)
    for r in herald + comp:
        if r["meta"]["domain"]:
            pools[r["meta"]["domain"]].append(r)

    chosen = []
    for d in SCREEN_DOMAINS:
        picked = stable_shuffle(pools[d], a.seed, d)[: a.per_domain]
        chosen.extend(picked)
        print(f"{d:17s} available {len(pools[d]):4d}  -> screening {len(picked)}")
        if len(picked) < a.per_domain:
            print(f"  warning: only {len(picked)} candidates for {d}")
    print("competition sources:", dict(comp_stats))

    # Shuffle the sheet across domains so screening order doesn't follow the source
    chosen = stable_shuffle(chosen, a.seed, "sheet")
    rows = []
    for i, r in enumerate(chosen, 1):
        r["meta"]["cand_id"] = f"c{i:03d}"
        rows.append({
            "row": i,
            "cand_id": r["meta"]["cand_id"],
            "domain": r["meta"]["domain"],
            "english_statement": r["meta"]["english_statement"],
            "lean_statement": r["meta"]["lean_statement"],
            "approve": "",
            "note": "",
        })
    out.mkdir(parents=True, exist_ok=True)
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    write_jsonl(out / "candidates.jsonl", chosen)
    print(f"wrote {len(rows)} rows to {sheet} and {out / 'candidates.jsonl'}")
    print("next: fill the `approve` column (y = first-semester level), then run `select_eval.py draw`")


def read_sheet(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def cmd_more(a: argparse.Namespace) -> None:
    out = Path(a.out)
    sheet_path = out / "screening.csv"
    sheet = read_sheet(sheet_path)
    cands = list(read_jsonl(out / "candidates.jsonl"))
    if any(r["meta"].get("round") == a.round for r in cands):
        sys.exit(f"round {a.round} rows already exist; pass a new --round")
    shown = {r["id"] for r in cands}
    wanted = {}
    for item in a.add:
        d, n = item.split("=")
        if d not in HUMAN_DOMAINS:
            sys.exit(f"unknown domain {d}; choose from {HUMAN_DOMAINS}")
        wanted[d] = int(n)

    pools: dict[str, list[dict]] = defaultdict(list)
    for r in load_herald(Path(a.herald), a.min_lines, a.max_lines):
        if r["meta"]["domain"] in wanted:
            pools[r["meta"]["domain"]].append(r)
    new = []
    for d, n in wanted.items():
        keep = NARROW_ROUND2.get(d) if a.narrow else None
        order = [r for r in stable_shuffle(pools[d], a.seed, d) if r["id"] not in shown and (keep is None or keep(r))]
        picked = order[:n]
        for r in picked:
            r["meta"]["round"] = a.round
            r["meta"]["narrowed"] = keep is not None
        new.extend(picked)
        print(f"{d:17s} remaining {len(order):4d}{' (narrowed)' if keep else ''}  -> adding {len(picked)}")

    new = stable_shuffle(new, a.seed, f"sheet{a.round}")
    start = max(int(r["meta"]["cand_id"][1:]) for r in cands) + 1
    for k, r in enumerate(new):
        r["meta"]["cand_id"] = f"c{start + k:03d}"
        sheet.append({"row": len(sheet) + 1, "cand_id": r["meta"]["cand_id"], "domain": r["meta"]["domain"],
                      "english_statement": r["meta"]["english_statement"],
                      "lean_statement": r["meta"]["lean_statement"], "approve": "", "note": ""})
    tmp = sheet_path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows({k: row.get(k, "") for k in CSV_FIELDS} for row in sheet)
    tmp.replace(sheet_path)
    write_jsonl(out / "candidates.jsonl", cands + new)
    print(f"appended {len(new)} rows to {sheet_path} (existing answers kept)")
    print("next: python collect/screen.py   (opens at the first unanswered row)")


def cmd_draw(a: argparse.Namespace) -> None:
    out = Path(a.out)
    sheet = read_sheet(out / "screening.csv")
    approved = {row["cand_id"] for row in sheet if (row.get("approve") or "").strip().lower() in APPROVE_YES}
    cands = {r["meta"]["cand_id"]: r for r in read_jsonl(out / "candidates.jsonl")}
    if not approved:
        sys.exit("no approved rows in screening.csv (put y in the `approve` column)")

    human, log = [], {"seed": a.seed, "per_domain": a.per_domain, "domains": {}}
    for d in HUMAN_DOMAINS:
        ok = [cands[c] for c in sorted(approved) if c in cands and cands[c]["meta"]["domain"] == d]
        rng = random.Random(f"{a.seed}:{d}")
        drawn = rng.sample(ok, min(a.per_domain, len(ok)))
        for r in drawn:
            r["meta"]["pool"] = "human"
        human.extend(drawn)
        screened = sum(1 for row in sheet if row["domain"] == d and (row.get("approve") or "").strip())
        log["domains"][d] = {"screened": screened, "approved": len(ok), "drawn": len(drawn),
                             "drawn_ids": [r["meta"]["cand_id"] for r in drawn]}
        flag = "" if len(drawn) == a.per_domain else f"   <-- fewer than {a.per_domain}: approve more rows"
        print(f"{d:17s} approved {len(ok):3d}  drawn {len(drawn)}{flag}")

    # LLM-judged pool: Herald proofs outside the five course domains, with at most
    # --max-per-namespace from one top-level namespace so MeasureTheory etc. don't dominate.
    herald = [r for r in load_herald(Path(a.herald), a.min_lines, a.max_lines) if r["meta"]["domain"] is None]
    taken = {r["id"] for r in human}
    per_ns: Counter = Counter()
    llm = []
    for r in random.Random(f"{a.seed}:llm").sample(herald, len(herald)):
        ns = (r.get("lean_name") or "").split(".")[0]
        # lean_problems: added 2026-12-08 after 2 garbled records were found in the drawn pool.
        # Skipping them here keeps the same seeded permutation, so the rest of the pool is unchanged.
        if r["id"] in taken or per_ns[ns] >= a.max_per_namespace or lean_problems(r["lean"]):
            continue
        per_ns[ns] += 1
        r["meta"]["pool"] = "llm"
        llm.append(r)
        if len(llm) == a.llm_pool:
            break
    log["llm_pool"] = {"size": len(llm), "namespaces": len(per_ns), "max_per_namespace": a.max_per_namespace}
    print(f"llm pool         {len(llm)} Herald proofs from {len(per_ns)} namespaces")

    # Competition problems are LLM-judged only (the student excluded them from human judgement)
    comp, _ = load_competition(Path(a.archive), Path(a.compfiles), a.min_lines, a.max_lines)
    comp = random.Random(f"{a.seed}:competition").sample(comp, min(a.llm_competition, len(comp)))
    for r in comp:
        r["meta"]["pool"] = "llm"
    llm.extend(comp)
    log["llm_pool"]["competition"] = len(comp)
    print(f"                 + {len(comp)} competition problems")

    write_jsonl(out / "human_pool.jsonl", human)
    write_jsonl(out / "llm_pool.jsonl", llm)
    (out / "draw_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(f"wrote {out / 'human_pool.jsonl'}, {out / 'llm_pool.jsonl'}, {out / 'draw_log.json'}")
    print("next: python collect/build_splits.py --heldout-blueprints pfr unit_fractions")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--herald", default="data/raw/herald.jsonl")
    ap.add_argument("--archive", default="repos/mathlib4/Archive/Imo")
    ap.add_argument("--compfiles", default="repos/compfiles/Compfiles")
    ap.add_argument("--out", default="data/eval")
    ap.add_argument("--min-lines", type=int, default=5)
    ap.add_argument("--max-lines", type=int, default=40)
    ap.add_argument("--seed", type=int, default=42)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidates", help="write the screening sheet")
    c.add_argument("--per-domain", type=int, default=40, help="statements to screen per domain")
    c.add_argument("--force", action="store_true", help="overwrite a sheet that has answers")
    d = sub.add_parser("draw", help="draw the final eval sets from approved rows")
    d.add_argument("--per-domain", type=int, default=10)
    d.add_argument("--llm-pool", type=int, default=200)
    d.add_argument("--max-per-namespace", type=int, default=10)
    d.add_argument("--llm-competition", type=int, default=40, help="competition problems in the LLM pool")
    m = sub.add_parser("more", help="append another screening round")
    m.add_argument("--add", nargs="+", required=True, metavar="DOMAIN=N")
    m.add_argument("--round", type=int, default=2)
    m.add_argument("--no-narrow", dest="narrow", action="store_false", help="don't apply NARROW_ROUND2")
    a = ap.parse_args()
    {"candidates": cmd_candidates, "draw": cmd_draw, "more": cmd_more}[a.cmd](a)


if __name__ == "__main__":
    main()
