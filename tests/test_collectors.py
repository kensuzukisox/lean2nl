"""Offline tests for the collectors (no network, no `datasets` needed).

Run:  python -m pytest tests/      or     python tests/test_collectors.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collect"))

import blueprint  # noqa: E402
import herald  # noqa: E402
from common import has_sorry  # noqa: E402

TEX = r"""
\chapter{Test}
\begin{lemma}[Key bound]\label{lem:bound}\lean{Foo.two_mul_le}\leanok
  For real $a,b$ we have $2ab \le a^2+b^2$.
\end{lemma}
\begin{proof}\leanok
  % a comment that should vanish
  Since $(a-b)^2 \ge 0$, expanding gives the claim.
\end{proof}

\begin{theorem}\label{thm:nolean}
  A theorem with no Lean tag.
\end{theorem}
\begin{proof} trivial \end{proof}

\begin{lemma}\label{lem:sorried}\lean{Foo.unfinished}
  Something hard.
\end{lemma}
\begin{proof} Hard argument. \end{proof}

\begin{lemma}\label{lem:noproof}\lean{Foo.two_mul_le}
  Statement only.
\end{lemma}
"""

LEAN = """import Mathlib

namespace Foo

/-- docstring mentioning sorry should not count -/
@[simp] theorem two_mul_le (a b : ℝ) : 2 * a * b ≤ a ^ 2 + b ^ 2 := by
  nlinarith [sq_nonneg (a - b)]

lemma unfinished : 1 + 1 = 3 := by
  sorry

end Foo
"""


def test_blueprint_end_to_end():
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d)
        (repo / "blueprint" / "src").mkdir(parents=True)
        (repo / "blueprint" / "src" / "content.tex").write_text(TEX, encoding="utf-8")
        (repo / "Foo").mkdir()
        (repo / "Foo" / "Basic.lean").write_text(LEAN, encoding="utf-8")
        recs, stats = blueprint.collect(repo, "test")

    assert stats["tex_items"] == 4, stats
    assert stats["with_lean_tag"] == 3, stats
    assert stats["with_proof"] == 2, stats
    assert stats["sorry_dropped"] == 1, stats
    assert len(recs) == 1, recs
    r = recs[0]
    assert r["id"] == "blueprint:test:lem:bound"
    assert r["english_origin"] == "human"
    assert r["lean_name"] == "Foo.two_mul_le"
    assert "nlinarith" in r["lean"] and "unfinished" not in r["lean"]
    assert "\\leanok" not in r["english"] and "comment" not in r["english"]
    assert r["english"].startswith("Lemma.") and "Proof. Since" in r["english"]


ARCH = '''import Mathlib

namespace Bar

@[blueprint
  (title := "Sq")
  (statement := /-- For real $x$, $x^2 \\ge 0$ [sic]. -/)
  (proof := /-- Squares are nonnegative. -/)
  (latexEnv := "lemma")]
theorem sq_nn (x : ℝ) : 0 ≤ x ^ 2 := by
  positivity

@[blueprint (statement := /-- A definition. -/) (proof := /-- n/a -/)]
def myDef : ℕ := 3

@[blueprint (statement := /-- No proof given. -/)]
theorem noproof : True := trivial

end Bar
'''


def test_architect_format():
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d)
        (repo / "Bar.lean").write_text(ARCH, encoding="utf-8")
        recs, stats = blueprint.collect(repo, "arch")
    assert stats["arch_items"] == 3 and stats["arch_with_proof"] == 2, stats
    assert len(recs) == 1, recs
    r = recs[0]
    assert r["lean_name"] == "Bar.sq_nn"
    assert r["lean"].startswith("theorem sq_nn") and "positivity" in r["lean"] and "myDef" not in r["lean"]
    assert r["english"] == "Lemma. For real $x$, $x^2 \\ge 0$ [sic].\n\nProof. Squares are nonnegative."


def test_has_sorry_ignores_comments():
    assert not has_sorry("-- sorry\n/-- sorry -/ theorem x : True := trivial")
    assert has_sorry("theorem x : True := by sorry")


def test_herald_build_lean():
    row = {
        "id": 1,
        "name": "Nat.foo",
        "formal_theorem": "theorem Nat.foo (n : ℕ) : n + 0 = n := by sorry",
        "informal_theorem": "Adding zero does nothing.",
        "formal_proof": "by simp",
        "informal_proof": "By the definition of addition.",
    }
    rec = herald.convert(row)
    assert rec["lean"] == "theorem Nat.foo (n : ℕ) : n + 0 = n :=\nby simp", rec["lean"]
    assert rec["english"] == "Theorem. Adding zero does nothing.\n\nProof. By the definition of addition."
    # proof that already repeats the statement is used as-is
    row2 = dict(row, formal_proof="theorem Nat.foo (n : ℕ) : n + 0 = n := by simp")
    assert herald.convert(row2)["lean"] == "theorem Nat.foo (n : ℕ) : n + 0 = n := by simp"
    # missing English proof -> dropped
    assert herald.convert(dict(row, informal_proof="")) is None


def test_split_statement_and_proof_lines():
    from common import proof_lines, split_statement_proof

    lean = "theorem foo (h : x := 3) : P := by\n  -- comment line\n  intro a\n\n  exact a"
    stmt, proof = split_statement_proof(lean)
    assert stmt == "theorem foo (h : x := 3) : P", stmt  # `:=` inside brackets is skipped
    assert proof_lines(lean) == 2  # `by`, blank and comment lines don't count
    assert proof_lines("theorem t : True := trivial") == 1
    assert proof_lines("theorem t : True := by simp") == 1


COMPFILE = """/-
Copyright (c) 2020 Someone. All rights reserved.
-/
module

public import Mathlib.Tactic
public import ProblemExtraction

@[expose] public section

problem_file {
  tags := [.NumberTheory],
  solutionImportedFrom := "https://example.org"
}

/-!
# International Mathematical Olympiad 1959, Problem 1.

Prove that the fraction `(21n+4)/(14n+3)` is irreducible.
-/

namespace Imo1959P1

snip begin

lemma calc1 (n k : ℕ) : k ∣ 1 := by
  exact helper -- a comment

snip end

determine answer : ℕ := 3

problem imo1959_p1 : ∀ n : ℕ, Nat.Coprime (21 * n + 4) (14 * n + 3) :=
  fun n => foo

end Imo1959P1
"""


def test_clean_competition_file():
    import select_eval

    body, english, main = select_eval.clean_competition_file(COMPFILE)
    assert main == "imo1959_p1"
    assert english.startswith("International Mathematical Olympiad 1959, Problem 1. Prove"), english
    for junk in ("snip", "problem_file", "import", "namespace", "Copyright", "comment", "module"):
        assert junk not in body, (junk, body)
    assert "theorem imo1959_p1" in body and "abbrev answer" in body and "lemma calc1" in body
    assert select_eval.problem_key("Imo1959Q1") == select_eval.problem_key("Imo1959P1") == "imo1959_1"


def test_herald_domain():
    import select_eval

    d = select_eval.herald_domain
    assert d("Subgroup.mul_mem", "theorem x : P := p") == "algebra"
    assert d("isOpen_iff", "theorem x : P := p") == "topology"
    assert d("Complex.exp_add", "theorem x : P := p") == "complex_analysis"
    # Differentiable* is complex analysis only over ℂ
    assert d("DifferentiableOn.foo", "theorem x : DifferentiableOn ℝ f s := p") is None
    assert d("DifferentiableOn.foo", "theorem x : DifferentiableOn ℂ f s := p") == "complex_analysis"
    assert d("MeasureTheory.foo", "theorem x : P := p") is None


def test_max_jaccard():
    from similarity import max_jaccard

    q = ["theorem a : x + y = y + x := by ring", "theorem b (s : Set α) : IsOpen s := by simp"]
    corpus = [q[0], "theorem c : x + y = y + x := by ring", "example : 1 = 1 := rfl"]
    sim, idx = max_jaccard(q, corpus)
    assert sim[0] == 1.0 and idx[0] == 0
    assert 0.5 < sim[1] < 1.0 and idx[1] == 0  # renamed copy: near-duplicate
    assert sim[2] < 0.2
    assert max_jaccard([], corpus)[0].tolist() == [0, 0, 0]


def test_clean_lean_and_problems():
    from common import clean_lean, lean_problems

    lean = "theorem t : True := by\n  trivial\n\n\nblueprint_comment /--\n\\section{X}\n-/"
    assert clean_lean(lean) == "theorem t : True := by\n  trivial"
    assert lean_problems("theorem t : True := by trivial") == []
    assert lean_problems("lemma t : true :=\nbegin\n  trivial\nend") == ["lean3"]
    assert lean_problems("theorem t : True := by\nused to define X.\n-/\nirreducible_def y := 1") == ["garbled"]
    assert lean_problems("theorem t : True := by\n  /- ok -/ trivial") == []


def test_latex_problems():
    from latex import latex_problems, split_math

    assert latex_problems(r"Since $x^2 \ge 0$ and \(\frac{1}{2} < 1\), done. $$a = b$$") == []
    assert latex_problems(r"Let $x$ be real, so $x^{2 \ge 0$.")  # unbalanced brace -> KaTeX error
    assert latex_problems(r"Let $x$ be real and $y") == ["unclosed math delimiter"]
    assert latex_problems(r"By \textbf{this} we win.") == [r"command outside math: \textbf"]
    assert latex_problems(r"$\notacommand x$")  # undefined control sequence
    pieces, unclosed = split_math(r"a $x$ b $$y$$ c")
    assert [p[0] for p in pieces] == ["text", "math", "text", "math", "text"] and not unclosed
    assert pieces[3] == ("math", "y", True)


def test_clean_english():
    from latex import clean_english, latex_problems

    # Herald style delimiters -> $...$ and $$...$$
    assert clean_english(r"Let \( x \) satisfy \[ x^2 = 1 \]. Then") == "Let $x$ satisfy\n$$x^2 = 1$$\n. Then"
    # adjacent inline formulas stay separate
    assert clean_english(r"\(a\)\(b\)") == "$a$ $b$"
    # project macros, bookkeeping, references, citations
    macros = {"\\fp": [0, "{\\mathfrak p}"], "\\abs": [1, "\\left| #1 \\right|"]}
    text = "Lemma.\\label{l1}\\uses{a,b}\\leanok For $\\fp$ we have $\\abs{x} \\le 1$ by Lemma~\\ref{foo} \\cite[p. 3]{Bar}."
    out = clean_english(text, macros)
    assert out == "Lemma. For ${\\mathfrak p}$ we have $\\left| x \\right| \\le 1$ by an earlier lemma.", out
    # an equation referenced inside the same proof gets a number
    text = "\\begin{equation}\\label{e1} a = b \\end{equation} By \\eqref{e1} and \\eqref{other}, done."
    out = clean_english(text)
    assert out == "$$a = b \\qquad (1)$$\nBy (1) and an earlier equation, done.", out
    # lists and wrapped lines from .tex files
    text = "Then\n\\begin{enumerate}\n\\item $a$ holds,\n\\item $b$\nholds.\n\\end{enumerate}"
    out = clean_english(text, latex_source=True)
    assert out == "Then\n(1) $a$ holds,\n(2) $b$ holds.", out
    assert latex_problems(clean_english(r"\begin{align*} a &= b \\ &= c \end{align*}")) == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
