"""Collect each project's own LaTeX macros, so `clean_english` can expand them into standard LaTeX.

Blueprint authors define shortcuts like `\\newcommand{\\fp}{{\\mathfrak p}}` (Carleson) or
`\\newcommand{\\op}{\\diamond}` (Equational). KaTeX doesn't know them, and a model trained on them
would learn project-private notation, so we replace each by its definition.

Reads the macro/preamble files of the cloned repos (repos/<name>, see collect/clone_blueprints.sh)
and writes collect/latex_macros.json:

    {"blueprint:carleson": {"\\fp": [0, "{\\mathfrak p}"], ...}, "stacks": {...},
     "_commits": {"blueprint:carleson": "cda88b7", ...}}

Each macro is [number of arguments, body]; the body uses #1, #2, ... for arguments.
Run:  uv run python collect/latex_macros.py
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "latex_macros.json"

# record source -> (repo folder, files holding the macro definitions; later files override earlier)
SOURCES = {
    "blueprint:flt": ("flt", ["blueprint/src/macro/common.tex", "blueprint/src/macro/web.tex"]),
    "blueprint:carleson": ("carleson", ["blueprint/src/preamble/common.tex", "blueprint/src/preamble/web.tex"]),
    "blueprint:pnt": ("pnt", ["blueprint/src/blueprint.tex", "blueprint/src/web.tex"]),
    "blueprint:sphere_packing": ("sphere_packing", [
        "blueprint/src/customisation.tex", "blueprint/src/macros/common.tex", "blueprint/src/macros/web.tex"]),
    "blueprint:equational": ("equational", ["blueprint/src/macros/common.tex", "blueprint/src/macros/web.tex"]),
    "blueprint:pfr": ("pfr", ["blueprint/src/preamble/common.tex", "blueprint/src/preamble/web.tex"]),
    "stacks": ("stacks", ["preamble.tex"]),
}

# definitions we skip: author notes (colored text), hyperlinks, and TeX programming tricks
SKIP_BODY_RE = re.compile(r"\\(?:color|href|url|csname|expandafter|gdef|todo|marginpar|textcolor)\b")

# \newcommand{\name}[2]{   \newcommand*\name{   \renewcommand   \providecommand   \DeclareMathOperator*{\name}{
DEF_RE = re.compile(
    r"\\(?P<kind>newcommand|renewcommand|providecommand|DeclareMathOperator)(?P<star>\*?)\s*"
    r"\{?\s*(?P<name>\\[A-Za-z]+)\s*\}?\s*(?:\[(?P<nargs>\d)\])?(?P<default>\[)?\s*\{"
    r"|\\def\s*(?P<dname>\\[A-Za-z]+)(?P<params>(?:#\d)*)\s*\{"
)
COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")


def braced(text: str, start: int) -> tuple[str, int]:
    """`text[start-1]` is `{`. Return (contents up to the matching `}`, index after it)."""
    depth, i = 1, start
    while i < len(text) and depth:
        if text[i] == "\\":
            i += 2
            continue
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[start: i - 1], i


def parse_macros(tex: str) -> dict[str, list]:
    """All simple macro definitions in one file: {"\\name": [nargs, body]}."""
    tex = COMMENT_RE.sub("", tex)
    macros = {}
    for m in DEF_RE.finditer(tex):
        body, _ = braced(tex, m.end())
        if m.group("dname"):  # \def\name#1#2{...}
            name, nargs = m.group("dname"), len(m.group("params")) // 2
        else:
            name, nargs = m.group("name"), int(m.group("nargs") or 0)
            if m.group("default"):  # optional argument with a default value: too rare to support
                continue
            if m.group("kind") == "DeclareMathOperator":
                op = "\\operatorname*" if m.group("star") else "\\operatorname"
                body = body if body.lstrip().startswith("\\operatorname") else f"{op}{{{body}}}"
        if SKIP_BODY_RE.search(body):
            continue
        macros[name] = [nargs, body.strip()]
    return macros


def main() -> None:
    result, commits = {}, {}
    for source, (folder, files) in SOURCES.items():
        repo = ROOT / "repos" / folder
        macros = {}
        for f in files:
            path = repo / f
            if path.exists():
                macros.update(parse_macros(path.read_text(encoding="utf-8", errors="replace")))
        result[source] = dict(sorted(macros.items()))
        if repo.exists():
            commits[source] = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                                             capture_output=True, text=True).stdout.strip()
        print(f"{source:28} {len(macros):4} macros")
    result["_commits"] = commits
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
