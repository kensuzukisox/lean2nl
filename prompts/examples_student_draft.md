<!--
FEW-SHOT EXAMPLES: shown to both models before every proof, to show what a good translation looks like.
Chosen by the student 2026-12-08: one algebra, one analysis. The English is written by the student.

HOW TO EDIT
- Replace the TODO line under each "### English" with your English proof.
  Start with "Theorem." (the statement in ordinary math), then "Proof." (the proof), and end with ∎.
  Follow prompts/style_guide.md (that's what the model will be told to do).
- Leave the "## Example", "Source:" and "### Lean" parts as they are.
- To see the math rendered while you edit: press Cmd+Shift+V (preview), or Cmd+K then V (side by side).
- Math goes between $...$ (inline) or $$...$$ (displayed).
- Text inside these comment blocks is never sent to the model, so the notes below are just for you.
- The baseline refuses to run while a TODO is left in this file.
-->

## Example 1: abstract algebra

Source: herald:2230

### Lean

```lean
theorem isCyclic_of_orderOf_eq_card [Fintype α] (x : α) (hx : orderOf x = Fintype.card α) :
    IsCyclic α := by
  use x
  rw [← Set.range_iff_surjective, ← coe_zpowers]
  rw [← Fintype.card_congr (Equiv.Set.univ α), ← Fintype.card_zpowers] at hx
  exact Set.eq_of_subset_of_card_le (Set.subset_univ _) (ge_of_eq hx)
```

<!--
WHAT THE LEAN DOES (notes for you, not sent to the model). α is a finite group.
- Statement: if an element x has order |α|, then α is cyclic.
- `use x`: to show α is cyclic, propose x as the generator. Remaining goal: every element is an integer power of x.
- first `rw`: restate that goal as "the set of powers {x^n : n ∈ ℤ}, i.e. the subgroup ⟨x⟩, is all of α".
- second `rw ... at hx`: restate the hypothesis: the order of x is the number of elements of ⟨x⟩, and |α| is the number
  of elements of the whole set α, so hx becomes |⟨x⟩| = |α|.
- `exact Set.eq_of_subset_of_card_le ...`: a subset of a finite set that has at least as many elements as the
  whole set is the whole set. ⟨x⟩ ⊆ α and |α| ≤ |⟨x⟩| (from hx), so ⟨x⟩ = α.
-->

### English

Suppose $\left g \right = \left G \right$ for some $g \in G$. Suppose, for contradiction, that $g^s = g^t$ for some $g^s, g^t \in \langle g \rangle, 0 < s < t <= \left G \right$ without loss of generality. Then,

\begin[align*]{
  g^{t-s} &= g^t * g^{-s} \\
  &= g^t * (g^s)^{-1} \\
  &= g^t * (g^t)^{-1} \\
  &= e
}
\end[align*]

Since $t - s \lt \left G \right$, this contradicts $\left g \right = \left G \right$. Therefore, $\left \langle g \rangle \right = \left G \right$.

Since $\langle g \rangle \subseteq G$, $\langle g \rangle = G$.

## Example 2: real analysis

Source: herald:1539

### Lean

```lean
theorem Real.add_one_lt_exp {x : ℝ} (hx : x ≠ 0) : x + 1 < Real.exp x := by
  obtain hx | hx := hx.symm.lt_or_lt
  · exact add_one_lt_exp_of_pos hx
  obtain h' | h' := le_or_lt 1 (-x)
  · linarith [x.exp_pos]
  have hx' : 0 < x + 1 := by linarith
  simpa [add_comm, exp_neg, inv_lt_inv (exp_pos _) hx']
    using exp_bound_div_one_sub_of_interval' (neg_pos.2 hx) h'
```

<!--
WHAT THE LEAN DOES (notes for you, not sent to the model).
- Statement: for every real x ≠ 0, x + 1 < e^x.
- `obtain hx | hx := hx.symm.lt_or_lt`: since x ≠ 0, either 0 < x or x < 0. Two cases.
- Case 0 < x: `add_one_lt_exp_of_pos` is the already-known result x + 1 < e^x for x > 0.
- Case x < 0: `obtain h' | h' := le_or_lt 1 (-x)` splits again: either 1 ≤ -x (i.e. x ≤ -1) or -x < 1 (i.e. -1 < x).
  - Sub-case x ≤ -1: `linarith [x.exp_pos]`: then x + 1 ≤ 0 < e^x, because e^x > 0.
  - Sub-case -1 < x < 0: first `have hx'`: 0 < x + 1.
    Then `exp_bound_div_one_sub_of_interval'` is the known bound e^y < 1/(1 - y) for 0 < y < 1, used with y = -x
    (which is in (0, 1) here): e^(-x) < 1/(1 + x).
    `simpa [add_comm, exp_neg, inv_lt_inv ...]`: rewrite e^(-x) = 1/e^x, and use that for positive numbers
    1/a < 1/b ⟺ b < a. So 1/e^x < 1/(1 + x) becomes 1 + x < e^x, which is the goal.
-->

### English

Let $x \in \mathbf{R}$. Using Taylor's Theorem and Lagrange Remainder, $e^x = 1 + x + x^2 \cdot \frac{e^c}{2!}$. Then,

\begin[align*]{
  1 + x &\leq 1 + x + x^2 \cdot \frac{e^c}{2!} && \text{Since x^2, e^c \geq 0} \\
  &= e^x
}
\end[align*]