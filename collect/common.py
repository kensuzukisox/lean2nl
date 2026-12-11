"""Shared helpers for every collector.

Every collector writes JSONL records with the same schema:

    {
      "id":          unique string, "<source>:<local id>"
      "source":      e.g. "herald", "blueprint:pfr", "manual"
      "english_origin": "llm" | "human"   (who wrote the English side)
      "lean":        Lean 4 code: theorem statement + proof
      "english":     natural-language statement + proof
      "lean_name":   declaration name if known, else null
      "meta":        dict of anything source-specific
    }
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Iterable, Iterator

SORRY_RE = re.compile(r"\bsorry\b|\badmit\b")


def normalize_ws(text: str) -> str:
    """Collapse all whitespace runs to one space (for hashing / dedup)."""
    return re.sub(r"\s+", " ", text or "").strip()


def content_hash(text: str) -> str:
    return hashlib.sha1(normalize_ws(text).encode("utf-8")).hexdigest()[:16]


def has_sorry(lean: str) -> bool:
    """True if the Lean code still contains `sorry` / `admit` (unfinished proof).

    Comments are stripped first so a docstring mentioning 'sorry' doesn't count.
    """
    return bool(SORRY_RE.search(strip_lean_comments(lean)))


def strip_lean_comments(lean: str) -> str:
    # block comments /- ... -/ (also /-- docstrings -/ and /-! module docs -/), non-nested
    no_block = re.sub(r"/-.*?-/", " ", lean, flags=re.S)
    # line comments -- ...
    return re.sub(r"--[^\n]*", " ", no_block)


_OPEN_BRACKETS, _CLOSE_BRACKETS = "([{⦃⟨", ")]}⦄⟩"


def split_statement_proof(lean: str) -> tuple[str, str]:
    """Split one declaration at its first top-level `:=` into (statement, proof).

    Comments are removed first. `:=` inside brackets (default arguments, structure
    instances) is skipped. Returns (whole text, "") if there is no top-level `:=`.
    """
    s = strip_lean_comments(lean)
    depth = 0
    for i, c in enumerate(s):
        if c in _OPEN_BRACKETS:
            depth += 1
        elif c in _CLOSE_BRACKETS:
            depth = max(0, depth - 1)
        elif c == ":" and depth == 0 and s[i + 1 : i + 2] == "=":
            return s[:i].rstrip(), s[i + 2 :].strip()
    return s.strip(), ""


def proof_lines(lean: str) -> int:
    """Number of non-blank proof lines in one declaration (`by` itself doesn't count)."""
    _, proof = split_statement_proof(lean)
    if proof.startswith("by") and (len(proof) == 2 or proof[2].isspace()):
        proof = proof[2:]
    return sum(1 for line in proof.splitlines() if line.strip())


LEAN3_RE = re.compile(r"(:=|^)\s*begin\b", re.M)
TRAILING_JUNK_RE = re.compile(r"\n\s*blueprint_comment\b.*\Z", re.S)


def clean_lean(lean: str) -> str:
    """Remove known collector artifacts: PNT+ `blueprint_comment /-- ... -/` blocks that
    the blueprint collector attached after a declaration."""
    return TRAILING_JUNK_RE.sub("", lean).rstrip()


def lean_problems(lean: str) -> list[str]:
    """Reasons this Lean text is unusable (empty list = fine).

    lean3:   Lean 3 syntax (`begin ... end`), e.g. the whole unit-fractions project.
    garbled: unbalanced block comments, i.e. docstring fragments mixed into the code
             (56 Herald records whose source text was cut in the wrong place).
    """
    out = []
    if LEAN3_RE.search(lean):
        out.append("lean3")
    if lean.count("/-") != lean.count("-/"):
        out.append("garbled")
    return out


def make_record(
    *,
    source: str,
    local_id: str,
    lean: str,
    english: str,
    english_origin: str,
    lean_name: str | None = None,
    meta: dict | None = None,
) -> dict:
    assert english_origin in {"llm", "human"}, english_origin
    return {
        "id": f"{source}:{local_id}",
        "source": source,
        "english_origin": english_origin,
        "lean": lean.strip(),
        "english": english.strip(),
        "lean_name": lean_name,
        "meta": meta or {},
    }


def write_jsonl(path: str | Path, records: Iterable[dict]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: str | Path) -> Iterator[dict]:
    with Path(path).open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}:{line_no}: bad JSON ({e})") from e
