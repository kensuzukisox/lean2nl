"""Extract HUMAN-written English proof <-> Lean proof pairs from Lean blueprint projects.

A blueprint (leanblueprint) is a LaTeX document where each result is tagged with the
Lean declaration that formalizes it:

    \\begin{lemma}\\label{lem:foo}\\lean{Foo.bar}\\leanok \\uses{...}
      Statement in LaTeX.
    \\end{lemma}
    \\begin{proof}\\leanok \\uses{...}
      Human-written proof.
    \\end{proof}

This script pairs that LaTeX statement+proof with the Lean source of `Foo.bar`
found in the project's .lean files.

Usage (after cloning a repo, see clone_blueprints.sh):
    python collect/blueprint.py --repo repos/pfr --name pfr --out data/raw/blueprint_pfr.jsonl

Caveats, written to each record's meta:
  * Blueprint proofs are often sketches, and one LaTeX proof can correspond to a
    Lean proof that calls many helper lemmas. `lean_proof_lines` lets you filter.
  * Declarations still containing `sorry` are dropped by default.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import has_sorry, make_record, write_jsonl  # noqa: E402

THM_ENVS = ("theorem", "lemma", "proposition", "corollary", "claim")
ENV_RE = re.compile(
    r"\\begin\{(?P<env>" + "|".join(THM_ENVS) + r")\*?\}(?P<opt>\[[^\]]*\])?(?P<body>.*?)\\end\{(?P=env)\*?\}",
    re.S,
)
PROOF_RE = re.compile(r"\s*\\begin\{proof\}(?P<body>.*?)\\end\{proof\}", re.S)
LEAN_TAG_RE = re.compile(r"\\lean\{([^}]*)\}")
LABEL_RE = re.compile(r"\\label\{([^}]*)\}")
# blueprint-only macros that carry no mathematical content
DROP_MACROS_RE = re.compile(r"\\(?:lean|uses|label|discussion|mathlibok|notready)\{[^}]*\}|\\leanok\b|\\mathlibok\b")
TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")

DECL_KW = r"(?:theorem|lemma|def|abbrev|instance|example|structure|class|inductive|opaque|axiom)"
# a declaration header, possibly preceded by modifiers like `private`, `protected`, `noncomputable`
DECL_HEAD_RE = re.compile(
    r"^(?:@\[[^\]]*\][ \t]*)?(?:(?:private|protected|public|noncomputable|nonrec|partial|unsafe)\s+)*"
    + DECL_KW
    + r"\s+(?P<name>[^\s:({\[]+)",
    re.M,
)
# anything at column 0 that starts a new top-level item ends the current declaration
TOPLEVEL_RE = re.compile(
    r"^(?:@\[|/--|/-!|--|#|blueprint_comment\b|namespace\b|section\b|end\b|open\b|variable\b|universe\b|set_option\b|"
    r"attribute\b|noncomputable section|(?:(?:private|protected|public|noncomputable|nonrec|partial|unsafe)\s+)*"
    + DECL_KW
    + r"\b)",
    re.M,
)
NAMESPACE_RE = re.compile(r"^(namespace|section|end)\b[ \t]*([^\s]*)", re.M)


@dataclass
class TexItem:
    env: str
    label: str | None
    lean_names: list[str]
    statement: str
    proof: str | None
    tex_file: str


@dataclass
class LeanDecl:
    full_name: str
    source: str
    file: str
    line: int


@dataclass
class LeanIndex:
    by_full: dict[str, LeanDecl] = field(default_factory=dict)
    by_short: dict[str, list[LeanDecl]] = field(default_factory=dict)

    def lookup(self, name: str) -> LeanDecl | None:
        name = name.strip().removeprefix("_root_.")
        if name in self.by_full:
            return self.by_full[name]
        short = self.by_short.get(name.split(".")[-1], [])
        # prefer a decl whose full name ends with the requested (partial) name
        matches = [d for d in short if d.full_name.endswith(name)]
        if len(matches) == 1:
            return matches[0]
        return None  # ambiguous or missing: better to drop than mis-pair


def clean_tex(s: str) -> str:
    s = TEX_COMMENT_RE.sub("", s)
    s = DROP_MACROS_RE.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n\s*", "\n\n", s)
    return s.strip()


def parse_tex(text: str, tex_file: str = "") -> list[TexItem]:
    text = TEX_COMMENT_RE.sub("", text)
    items = []
    for m in ENV_RE.finditer(text):
        body = m.group("body")
        lean_names = [n.strip() for tag in LEAN_TAG_RE.findall(body) for n in tag.split(",") if n.strip()]
        label = (LABEL_RE.findall(body) or [None])[0]
        pm = PROOF_RE.match(text, m.end())
        proof = clean_tex(pm.group("body")) if pm else None
        items.append(
            TexItem(
                env=m.group("env"),
                label=label,
                lean_names=lean_names,
                statement=clean_tex(body),
                proof=proof or None,
                tex_file=tex_file,
            )
        )
    return items


def _namespace_at(text: str, pos: int) -> str:
    """Current namespace at character offset `pos` (sections don't add to names)."""
    stack: list[tuple[str, str]] = []
    for m in NAMESPACE_RE.finditer(text, 0, pos):
        kind, name = m.group(1), m.group(2)
        if kind in ("namespace", "section"):
            stack.append((kind, name))
        elif stack:
            stack.pop()
    return ".".join(n for k, n in stack if k == "namespace" and n)


def parse_lean_file(text: str, file: str = "") -> list[LeanDecl]:
    decls = []
    starts = [m.start() for m in TOPLEVEL_RE.finditer(text)]
    for m in DECL_HEAD_RE.finditer(text):
        name = m.group("name")
        # declaration text runs to the next top-level item after its header
        nxt = next((s for s in starts if s > m.start()), len(text))
        src = text[m.start() : nxt].rstrip()
        ns = _namespace_at(text, m.start())
        full = name[len("_root_.") :] if name.startswith("_root_.") else (f"{ns}.{name}" if ns else name)
        decls.append(LeanDecl(full_name=full, source=src, file=file, line=text.count("\n", 0, m.start()) + 1))
    return decls


def build_lean_index(repo: Path) -> LeanIndex:
    idx = LeanIndex()
    for p in repo.rglob("*.lean"):
        if any(part in {".lake", "lake-packages", "build"} for part in p.parts):
            continue  # skip dependencies such as a vendored Mathlib
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for d in parse_lean_file(text, str(p.relative_to(repo))):
            idx.by_full.setdefault(d.full_name, d)
            idx.by_short.setdefault(d.full_name.split(".")[-1], []).append(d)
    return idx


def find_tex_files(repo: Path) -> list[Path]:
    preferred = [repo / "blueprint" / "src", repo / "blueprint"]
    for root in preferred:
        if root.is_dir():
            return sorted(root.rglob("*.tex"))
    return sorted(repo.rglob("*.tex"))


ATTR_START_RE = re.compile(r"@\[blueprint\b")
ATTR_FIELD_RE = re.compile(r"\((?P<key>statement|proof|title|latexEnv)\s*:=\s*(?:/--(?P<doc>.*?)-/|\"(?P<str>[^\"]*)\")\s*\)", re.S)


def _attr_end(text: str, start: int) -> int:
    """Index just past the `]` closing the attribute opened at `start` (which points at '@[').

    Skips docstrings /-- ... -/ and string literals so brackets inside LaTeX don't count.
    """
    i, depth = start + 1, 0
    while i < len(text):
        if text.startswith("/-", i):
            j = text.find("-/", i + 2)
            i = len(text) if j < 0 else j + 2
            continue
        c = text[i]
        if c == '"':
            j = text.find('"', i + 1)
            i = len(text) if j < 0 else j + 1
            continue
        if c in "[(":
            depth += 1
        elif c in "])":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def parse_architect_file(text: str, file: str = "") -> list[tuple[dict, LeanDecl]]:
    """LeanArchitect style: `@[blueprint (statement := /-- .. -/) (proof := /-- .. -/)] lemma foo ...`.

    The human-written LaTeX lives in the attribute right above the declaration.
    """
    out = []
    starts = [m.start() for m in TOPLEVEL_RE.finditer(text)]
    for m in ATTR_START_RE.finditer(text):
        end = _attr_end(text, m.start())
        fields = {f.group("key"): (f.group("doc") if f.group("doc") is not None else f.group("str"))
                  for f in ATTR_FIELD_RE.finditer(text, m.start(), end)}
        # the declaration must follow within a few lines (other attributes/modifiers allowed)
        head = DECL_HEAD_RE.search(text, end, min(len(text), end + 400))
        if not head or text[end : head.start()].count("\n") > 3:
            continue
        nxt = next((s for s in starts if s > head.start()), len(text))
        ns = _namespace_at(text, head.start())
        name = head.group("name")
        full = name.removeprefix("_root_.") if name.startswith("_root_.") else (f"{ns}.{name}" if ns else name)
        decl = LeanDecl(full_name=full, source=text[head.start() : nxt].rstrip(), file=file,
                        line=text.count("\n", 0, head.start()) + 1)
        out.append((fields, decl))
    return out


def collect_architect(repo: Path, name: str, keep_sorry: bool, stats: dict) -> list[dict]:
    records = []
    for p in sorted(repo.rglob("*.lean")):
        if any(part in {".lake", "lake-packages", "build"} for part in p.parts):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if "@[blueprint" not in text:
            continue
        for fields, decl in parse_architect_file(text, str(p.relative_to(repo))):
            stats["arch_items"] += 1
            stmt, proof = (fields.get("statement") or "").strip(), (fields.get("proof") or "").strip()
            if not stmt or not proof:
                continue
            stats["arch_with_proof"] += 1
            head_line = DECL_HEAD_RE.match(decl.source)
            if head_line and re.search(r"\b(def|abbrev|structure|class|inductive|instance|opaque)\s", head_line.group(0)):
                continue  # definitions aren't proofs
            if has_sorry(decl.source) and not keep_sorry:
                stats["sorry_dropped"] += 1
                continue
            env = (fields.get("latexEnv") or "theorem").capitalize()
            records.append(
                make_record(
                    source=f"blueprint:{name}",
                    local_id=decl.full_name,
                    lean=decl.source,
                    english=f"{env}. {clean_tex(stmt)}\n\nProof. {clean_tex(proof)}",
                    english_origin="human",
                    lean_name=decl.full_name,
                    meta={
                        "format": "leanarchitect",
                        "title": fields.get("title"),
                        "lean_files": [decl.file],
                        "lean_proof_lines": decl.source.count("\n") + 1,
                        "english_is_latex": True,
                    },
                )
            )
            stats["kept"] += 1
    return records


def collect(repo: Path, name: str, keep_sorry: bool = False) -> tuple[list[dict], dict]:
    idx = build_lean_index(repo)
    stats = {"tex_items": 0, "with_lean_tag": 0, "with_proof": 0, "lean_found": 0, "sorry_dropped": 0,
             "arch_items": 0, "arch_with_proof": 0, "kept": 0}
    records = collect_architect(repo, name, keep_sorry, stats)
    seen_names = {r["lean_name"] for r in records}
    for tex in find_tex_files(repo):
        items = parse_tex(tex.read_text(encoding="utf-8", errors="replace"), str(tex.relative_to(repo)))
        for it in items:
            stats["tex_items"] += 1
            if not it.lean_names:
                continue
            stats["with_lean_tag"] += 1
            if not it.proof:
                continue
            stats["with_proof"] += 1
            decls = [d for d in (idx.lookup(n) for n in it.lean_names) if d is not None]
            if not decls:
                continue
            stats["lean_found"] += 1
            if decls[0].full_name in seen_names:
                continue  # already collected from an @[blueprint] attribute
            lean = "\n\n".join(d.source for d in decls)
            if has_sorry(lean) and not keep_sorry:
                stats["sorry_dropped"] += 1
                continue
            english = f"{it.env.capitalize()}. {it.statement}\n\nProof. {it.proof}"
            records.append(
                make_record(
                    source=f"blueprint:{name}",
                    local_id=it.label or decls[0].full_name,
                    lean=lean,
                    english=english,
                    english_origin="human",
                    lean_name=decls[0].full_name,
                    meta={
                        "tex_file": it.tex_file,
                        "lean_files": sorted({d.file for d in decls}),
                        "all_lean_names": it.lean_names,
                        "lean_proof_lines": lean.count("\n") + 1,
                        "english_is_latex": True,
                    },
                )
            )
            stats["kept"] += 1
    return records, stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="path to a cloned blueprint project")
    ap.add_argument("--name", required=True, help="short name, e.g. pfr")
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-sorry", action="store_true")
    args = ap.parse_args()
    records, stats = collect(Path(args.repo), args.name, args.keep_sorry)
    n = write_jsonl(args.out, records)
    print(f"[{args.name}] {stats}  -> wrote {n} to {args.out}")


if __name__ == "__main__":
    main()
