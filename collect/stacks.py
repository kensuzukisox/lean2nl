"""Pair Mathlib theorems tagged `@[stacks TAG]` with the human-written proof of that tag
in the Stacks Project (https://stacks.math.columbia.edu, LaTeX source on GitHub, GNU FDL).

Mathlib maintainers add `@[stacks 00DV]` to a declaration when it formalizes Stacks
Project result 00DV. The Stacks source has `tags/tags` mapping each tag to a LaTeX label
(e.g. `00DV,algebra-lemma-NAK` = label `lemma-NAK` in algebra.tex).

Usage:
    git clone --depth 1 https://github.com/stacks/stacks-project repos/stacks
    git clone --depth 1 --filter=blob:none --sparse https://github.com/leanprover-community/mathlib4 repos/mathlib4
    (cd repos/mathlib4 && git sparse-checkout set Mathlib)
    python collect/stacks.py --mathlib repos/mathlib4 --stacks repos/stacks --out data/raw/stacks.jsonl

Caveats (written to meta):
  * `part`: some attributes say the Lean result is only part "(2)" of the Stacks lemma.
  * Several Lean declarations can point to the same tag (variants of one lemma).
  * Stacks proofs cite other results with \\ref{...}; those stay as LaTeX.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blueprint import DECL_HEAD_RE, TOPLEVEL_RE, LeanDecl, _attr_end, _namespace_at, clean_tex, parse_tex  # noqa: E402
from common import has_sorry, make_record, write_jsonl  # noqa: E402

STACKS_IN_ATTR_RE = re.compile(r"\bstacks\s+(?P<tag>[0-9A-Z]{4})(?:\s+\"(?P<part>[^\"]*)\")?")
ATTR_OPEN_RE = re.compile(r"@\[")
NON_PROOF_RE = re.compile(r"\b(def|abbrev|structure|class|inductive|instance|opaque)\s")


def mathlib_tagged_decls(mathlib: Path) -> list[tuple[str, str | None, LeanDecl]]:
    out = []
    for p in sorted((mathlib / "Mathlib").rglob("*.lean")):
        text = p.read_text(encoding="utf-8", errors="replace")
        if "stacks " not in text:
            continue
        starts = [m.start() for m in TOPLEVEL_RE.finditer(text)]
        for m in ATTR_OPEN_RE.finditer(text):
            end = _attr_end(text, m.start())
            attr = text[m.start() : end]
            tags = list(STACKS_IN_ATTR_RE.finditer(attr))
            if not tags:
                continue
            head = DECL_HEAD_RE.search(text, end, min(len(text), end + 400))
            if not head or text[end : head.start()].count("\n") > 3:
                continue
            if NON_PROOF_RE.search(head.group(0)):
                continue
            nxt = next((s for s in starts if s > head.start()), len(text))
            ns = _namespace_at(text, head.start())
            name = head.group("name")
            full = name.removeprefix("_root_.") if name.startswith("_root_.") else (f"{ns}.{name}" if ns else name)
            decl = LeanDecl(full, text[head.start() : nxt].rstrip(), str(p.relative_to(mathlib)),
                            text.count("\n", 0, head.start()) + 1)
            for t in tags:
                out.append((t.group("tag"), t.group("part"), decl))
    return out


def stacks_index(stacks: Path) -> tuple[dict[str, str], dict[str, dict]]:
    """tag -> 'file-label', and 'file-label' -> parsed item."""
    tag2key = {}
    for line in (stacks / "tags" / "tags").read_text(encoding="utf-8").splitlines():
        if "," in line and not line.startswith("#"):
            tag, key = line.split(",", 1)
            tag2key[tag.strip()] = key.strip()
    key2item = {}
    for tex in stacks.glob("*.tex"):
        stem = tex.stem
        for it in parse_tex(tex.read_text(encoding="utf-8", errors="replace"), tex.name):
            if it.label:
                key2item[f"{stem}-{it.label}"] = it
    return tag2key, key2item


def collect(mathlib: Path, stacks: Path, keep_sorry: bool = False) -> tuple[list[dict], dict]:
    tag2key, key2item = stacks_index(stacks)
    stats = {"lean_tagged": 0, "tag_unknown": 0, "not_a_result": 0, "no_proof": 0, "sorry_dropped": 0, "kept": 0}
    records = []
    for tag, part, decl in mathlib_tagged_decls(mathlib):
        stats["lean_tagged"] += 1
        key = tag2key.get(tag)
        if key is None:
            stats["tag_unknown"] += 1
            continue
        it = key2item.get(key)
        if it is None:  # tag is a section/definition/remark, not a lemma with a proof
            stats["not_a_result"] += 1
            continue
        if not it.proof:
            stats["no_proof"] += 1
            continue
        if has_sorry(decl.source) and not keep_sorry:
            stats["sorry_dropped"] += 1
            continue
        records.append(
            make_record(
                source="stacks",
                local_id=f"{tag}:{decl.full_name}",
                lean=decl.source,
                english=f"{it.env.capitalize()}. {it.statement}\n\nProof. {it.proof}",
                english_origin="human",
                lean_name=decl.full_name,
                meta={
                    "stacks_tag": tag,
                    "stacks_label": key,
                    "part": part,
                    "lean_file": decl.file,
                    "lean_proof_lines": decl.source.count("\n") + 1,
                    "english_is_latex": True,
                    "license_english": "GFDL-1.2 (Stacks Project)",
                },
            )
        )
        stats["kept"] += 1
    return records, stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mathlib", default="repos/mathlib4")
    ap.add_argument("--stacks", default="repos/stacks")
    ap.add_argument("--out", default="data/raw/stacks.jsonl")
    ap.add_argument("--keep-sorry", action="store_true")
    a = ap.parse_args()
    recs, stats = collect(Path(a.mathlib), Path(a.stacks), a.keep_sorry)
    n = write_jsonl(a.out, recs)
    print(f"[stacks] {stats} -> wrote {n} to {a.out}")


if __name__ == "__main__":
    main()
