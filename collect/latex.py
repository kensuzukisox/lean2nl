"""LaTeX in the English proofs: cleaning training targets, and checking that math renders.

Two jobs (see PROTOCOL.md, decision 4):

1. `clean_english(text)` makes every training target use the same plain-LaTeX conventions:
     - math delimiters: `$...$` inline, `$$...$$` displayed
       (Herald writes `\\(...\\)` / `\\[...\\]`; the human sources write `$...$`, so without
       this the delimiter style would give away which source a proof came from);
     - display environments (`equation`, `align`, ...) become `$$...$$`;
     - blueprint/Stacks bookkeeping (`\\lean{}`, `\\uses{}`, `\\leanok`, `\\label{}`, `\\cite{}`) is removed;
     - cross-references (`Lemma \\ref{x}`) become plain words ("an earlier lemma"), because the
       reader of a single proof can't follow a label;
     - lists and text formatting (`\\item`, `\\emph{}`, `\\medskip`, ...) become plain text.

2. `latex_problems(text)` says why a proof would NOT render on the rating page, or returns [] if it
   renders. It uses the real KaTeX 0.16.11 (the same version and delimiters as the browser pages),
   run in Python through the V8 engine (`mini-racer`). It's used to
     - drop training targets that still don't render after cleaning, and
     - measure the render-failure rate of model outputs (secondary metric in PROTOCOL.md).

A proof "renders" when:
  (a) every math delimiter is closed,
  (b) KaTeX accepts every math segment, and
  (c) no LaTeX command (`\\something`) is left in the plain-text part, where the reader would see raw source.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

KATEX_JS = Path(__file__).resolve().parent / "vendor" / "katex-0.16.11.min.js"

# The same delimiters, in the same order, as the browser pages (collect/screen.py, the rating page).
DELIMITERS = [
    ("\\[", "\\]", True),
    ("$$", "$$", True),
    ("\\(", "\\)", False),
    ("$", "$", False),
]


# ---------------------------------------------------------------------------
# Splitting text into plain-text and math pieces
# ---------------------------------------------------------------------------

def _find_end_of_math(closer: str, text: str, start: int) -> int:
    """Index where `closer` ends the math that starts at `start`, or -1 if it is never closed.

    A line-by-line copy of KaTeX auto-render's findEndOfMath: skip over `\\x` escapes and
    don't stop inside {...} braces.
    """
    i, depth = start, 0
    while i < len(text):
        if depth <= 0 and text.startswith(closer, i):
            return i
        if text[i] == "\\":
            i += 1  # skip the escaped character
        elif text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return -1


def split_math(text: str) -> tuple[list[tuple[str, str, bool]], bool]:
    """Split text the way KaTeX auto-render does.

    Returns (pieces, unclosed). Each piece is ("text", content, False) or ("math", content, display).
    `unclosed` is True if a math delimiter is opened but never closed (auto-render then shows the
    rest of the text raw, so the reader sees a stray `$`).
    """
    openers = re.compile("|".join(re.escape(left) for left, _, _ in DELIMITERS))
    pieces = []
    while True:
        m = openers.search(text)
        if m is None:
            break
        if m.start() > 0:
            pieces.append(("text", text[: m.start()], False))
            text = text[m.start():]
        # first delimiter in list order that matches here (so `$$` wins over `$`)
        left, right, display = next(d for d in DELIMITERS if text.startswith(d[0]))
        end = _find_end_of_math(right, text, len(left))
        if end == -1:
            pieces.append(("text", text, False))
            return pieces, True
        pieces.append(("math", text[len(left): end], display))
        text = text[end + len(right):]
    if text:
        pieces.append(("text", text, False))
    return pieces, False


# ---------------------------------------------------------------------------
# Rendering check with the real KaTeX
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _katex():
    """Start a JavaScript engine with KaTeX loaded (once per process)."""
    from py_mini_racer import MiniRacer

    js = MiniRacer()
    # KaTeX expects a browser-like global object and a console for its warnings.
    js.eval("var self = this; var window = this; var console = {log(){}, warn(){}, error(){}};")
    js.eval(KATEX_JS.read_text(encoding="utf-8"))
    js.eval(
        """
        function katexErrors(pieces) {           // pieces: [[tex, display], ...]
          const out = [];
          for (const [tex, display] of pieces) {
            try { katex.renderToString(tex, {throwOnError: true, displayMode: display}); out.push(""); }
            catch (e) { out.push(String(e.message)); }
          }
          return JSON.stringify(out);
        }
        """
    )
    return js


COMMAND_RE = re.compile(r"\\[A-Za-z]+")


def latex_problems(text: str) -> list[str]:
    """Reasons `text` would not render cleanly on the rating page; [] means it renders."""
    pieces, unclosed = split_math(text)
    problems = []
    if unclosed:
        problems.append("unclosed math delimiter")
    math = [[content, display] for kind, content, display in pieces if kind == "math"]
    if math:
        errors = json.loads(_katex().call("katexErrors", math))
        problems += [f"KaTeX: {e}" for e in errors if e]
    for kind, content, _ in pieces:
        if kind == "text":
            problems += [f"command outside math: {c}" for c in COMMAND_RE.findall(content)]
    return problems


# ---------------------------------------------------------------------------
# Cleaning training targets
# ---------------------------------------------------------------------------

# bookkeeping macros from blueprints/Stacks that carry no mathematics
DROP_RE = re.compile(
    r"\\(?:lean|uses|discussion|proves|mathlibok|notready)\{[^}]*\}"
    r"|\\(?:leanok|mathlibok|notready|nonumber|notag|medskip|smallskip|bigskip|noindent)\b"
)
CITE_RE = re.compile(r"\s*\\cite[pt]?(?:\[[^\]]*\])?\{[^}]*\}")
LABEL_RE = re.compile(r"\\label\{([^}]*)\}")
EQREF_RE = re.compile(r"\\eqref\{([^}]*)\}")
REF_WORDS = (
    "lemma|sublemma|theorem|proposition|corollary|definition|remark|section|subsection|chapter"
    "|claim|example|equation|exercise|situation|step|part|case|item|condition"
)
# "Lemma~\ref{x}", "Lemmas \ref{x}", or a bare "\ref{x}" / "\Cref{x}"
REF_RE = re.compile(
    r"(?:\b(?P<word>" + REF_WORDS + r")(?P<plural>s)?[~\s]*)?\\(?:[cC]ref|ref|autoref)\{[^}]*\}",
    re.I,
)
EQUAREF_RE = re.compile(r"\\Equaref\{([^}]*)\}")  # Equational Theories project: "Equation 854" is a real name
# display environments -> what to put inside $$...$$  (None = just the body)
DISPLAY_ENVS = {
    "equation": None, "equation*": None, "displaymath": None,
    "align": "aligned", "align*": "aligned", "eqnarray": "aligned", "eqnarray*": "aligned",
    "flalign": "aligned", "flalign*": "aligned",
    "gather": "gathered", "gather*": "gathered", "multline": "gathered", "multline*": "gathered",
    "alignat": "alignedat", "alignat*": "alignedat",  # body starts with the column count, e.g. {2}
}
DISPLAY_RE = re.compile(
    r"\\begin\{(?P<env>" + "|".join(re.escape(e) for e in DISPLAY_ENVS) + r")\}(?P<body>.*?)\\end\{(?P=env)\}",
    re.S,
)
# innermost list first (the body may not contain another list)
LIST_RE = re.compile(
    r"\\begin\{(?P<env>enumerate|itemize|description)\}(?:\[[^\]]*\])?"
    r"(?P<body>(?:(?!\\begin\{(?:enumerate|itemize|description)\}).)*?)\\end\{(?P=env)\}",
    re.S,
)
ITEM_RE = re.compile(r"\\item(?:\[(?P<label>[^\]]*)\])?\s*")
TEXT_FORMAT_RE = re.compile(r"\\(?:emph|textit|textbf|textup|textrm|textsl|texttt|underline)\{([^{}]*)\}")
# Stacks: bibliography notes and to-do notes are dropped; a slogan (one-line summary) keeps its text
DROP_ENV_RE = re.compile(r"\\begin\{(?P<env>reference|history)\}.*?\\end\{(?P=env)\}|\\todo\{[^{}]*\}", re.S)
KEEP_ENV_RE = re.compile(r"\\(?:begin|end)\{slogan\}")
FOOTNOTE_RE = re.compile(r"\\footnote\{([^{}]*)\}")
HREF_RE = re.compile(r"\\href\{[^{}]*\}\{([^{}]*)\}")


MACROS_JSON = Path(__file__).resolve().parent / "latex_macros.json"  # written by collect/latex_macros.py


@lru_cache(maxsize=1)
def _all_macros() -> dict:
    return json.loads(MACROS_JSON.read_text(encoding="utf-8")) if MACROS_JSON.exists() else {}


def macros_for(source: str) -> dict[str, list]:
    """The project-specific macros of a record's source ({} for Herald and unknown sources)."""
    return _all_macros().get(source, {})


def _take_argument(text: str, i: int) -> tuple[str, int]:
    """Read one macro argument starting at text[i]: a {...} group, a \\command, or one character."""
    while i < len(text) and text[i] in " \t\n":
        i += 1
    if i >= len(text):
        return "", i
    if text[i] == "{":
        depth, j = 1, i + 1
        while j < len(text) and depth:
            if text[j] == "\\":
                j += 2
                continue
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        return text[i + 1: j - 1], j
    if text[i] == "\\":
        m = re.match(r"\\(?:[A-Za-z]+|.)", text[i:])
        return m.group(0), i + len(m.group(0))
    return text[i], i + 1


def expand_macros(text: str, macros: dict[str, list]) -> str:
    """Replace each project macro by its definition, e.g. `\\fp` -> `{\\mathfrak p}`.

    Repeated a few times because definitions can use other macros (`\\Qbar` -> `\\overline{\\Q}`).
    """
    if not macros:
        return text
    name_re = re.compile(r"\\(" + "|".join(re.escape(n[1:]) for n in macros) + r")(?![A-Za-z])")
    for _ in range(5):
        out, pos, changed = [], 0, False
        for m in name_re.finditer(text):
            if m.start() < pos:  # inside an argument we already consumed
                continue
            nargs, body = macros["\\" + m.group(1)]
            j = m.end()
            for k in range(1, nargs + 1):
                arg, j = _take_argument(text, j)
                body = body.replace(f"#{k}", arg)
            out.append(text[pos: m.start()])
            # keep a space after a zero-argument macro used before a letter (`\op x` -> `\diamond x`)
            out.append(body + (" " if nargs == 0 and text[j: j + 1].isalpha() else ""))
            pos, changed = j, True
        text = "".join(out) + text[pos:]
        if not changed:
            break
    return text


def _ref_words(m: re.Match) -> str:
    """'Lemma \\ref{x}' -> 'an earlier lemma'; 'Lemmas \\ref{x}' -> 'earlier lemmas'; '\\ref{x}' -> 'an earlier result'."""
    word = (m.group("word") or "result").lower()
    if m.group("plural"):
        return f"earlier {word}s"
    return f"an earlier {word}"


def _list_to_text(m: re.Match) -> str:
    """\\begin{enumerate}\\item A \\item B\\end{enumerate} -> '\\n(1) A\\n(2) B\\n'."""
    count = 0

    def item(im: re.Match) -> str:
        nonlocal count
        count += 1
        if im.group("label") is not None:
            return f"\n{im.group('label')} "
        return f"\n({count}) " if m.group("env") == "enumerate" else "\n• "

    return ITEM_RE.sub(item, m.group("body")) + "\n"


def _clean_text_piece(s: str) -> str:
    """Plain-text (non-math) part: turn leftover LaTeX text commands into plain characters."""
    for _ in range(3):  # nested formatting like \emph{\textbf{x}}
        s = TEXT_FORMAT_RE.sub(r"\1", s)
    s = s.replace("\\\\", "\n").replace("~", " ").replace("\\%", "%").replace("\\&", "&")
    s = s.replace("``", "“").replace("''", "”").replace("---", "—").replace("--", "–")
    s = re.sub(r"\\par\b", "\n\n", s)
    s = re.sub(r"\\S(?![A-Za-z])\s*", "§", s)
    return s


def clean_english(text: str, macros: dict[str, list] | None = None, latex_source: bool = False) -> str:
    """Normalize the LaTeX of one English proof (see module docstring).

    `macros`: the project's own macro definitions (from `macros_for(record["source"])`).
    `latex_source`: True for English taken from .tex files (blueprints, Stacks). There a single
    line break is just a space (authors wrap lines at ~80 characters), so we join those lines;
    a blank line still separates paragraphs.
    """
    s = text
    if latex_source:
        s = re.sub(r"(?<!\n)[ \t]*\n[ \t]*(?!\n)", " ", s)
    s = DROP_RE.sub("", s)
    s = re.sub(r"\\Equareffull\{([^}]*)\}", r"Equation \1", s)  # before expansion: we skip \Equaref's link body
    s = expand_macros(s, macros or {})
    s = CITE_RE.sub("", s)
    s = DROP_ENV_RE.sub("", s)
    s = KEEP_ENV_RE.sub("", s)
    s = FOOTNOTE_RE.sub(r" (\1)", s)
    s = HREF_RE.sub(r"\1", s)

    # equation labels that the same proof refers to get numbers (1), (2), ...; other labels vanish
    referenced = set(EQREF_RE.findall(s))
    numbers: dict[str, int] = {}
    for label in LABEL_RE.findall(s):
        if label in referenced and label not in numbers:
            numbers[label] = len(numbers) + 1
    s = EQREF_RE.sub(lambda m: f"({numbers[m.group(1)]})" if m.group(1) in numbers else "an earlier equation", s)
    s = EQUAREF_RE.sub(r"Equation \1", s)
    s = REF_RE.sub(_ref_words, s)

    def number_rows(body: str) -> str:
        """Move each referenced label's number to the end of its row, where LaTeX prints it."""
        rows = re.split(r"(\\\\)", body)  # keep the `\\` row separators
        for k, row in enumerate(rows):
            tags = [str(numbers[label]) for label in LABEL_RE.findall(row) if label in numbers]
            row = LABEL_RE.sub("", row).rstrip()
            rows[k] = row + (f" \\qquad ({', '.join(tags)})" if tags else "")
        return "".join(rows)

    # display environments -> $$...$$
    def display(m: re.Match) -> str:
        inner = DISPLAY_ENVS[m.group("env")]
        body = number_rows(m.group("body")).strip()
        if inner:
            body = f"\\begin{{{inner}}}{body}\\end{{{inner}}}"
        return f"\\[{body}\\]"  # becomes $$...$$ below

    s = DISPLAY_RE.sub(display, s)
    s = LABEL_RE.sub(lambda m: f"({numbers[m.group(1)]})" if m.group(1) in numbers else "", s)  # labels elsewhere

    # lists -> plain lines (innermost first)
    while True:
        new = LIST_RE.sub(_list_to_text, s)
        if new == s:
            break
        s = new

    # one delimiter style: rebuild the text from its pieces with $...$ and $$...$$
    pieces, _ = split_math(s)
    out = []
    for kind, content, is_display in pieces:
        if kind == "text":
            out.append(_clean_text_piece(content))
        elif is_display:
            out.append(f"\n$${content.strip()}$$\n")
        else:
            # a space between two adjacent inline formulas, so `$a$$b$` can't be misread as `$$`
            if out and out[-1].endswith("$"):
                out.append(" ")
            out.append(f"${content.strip()}$")
    s = "".join(out)

    # tidy whitespace
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = re.sub(r" +([.,;:])", r"\1", s)
    return s.strip()
