# Project log: lean2nl

A running record of what we did and decided, and why, kept during the project (updated by Claude after each request) for the report and the presentation. This copy has dates and clock times removed.
New entries go at the bottom of the timeline. `HANDOFF.md` is the working to-do list; this file is the history.

---

## Key numbers (current)

| What | Number |
|---|---|
| Lean↔English pairs collected | 45,762 (Herald 44,553 LLM-written + 1,209 human-written); 86 dropped in cleaning (30 Lean 3, 56 garbled) |
| Training set | 40,381 pairs (39,496 Herald + 885 human), after the LaTeX cleanup |
| Validation set | 582 (483 Herald + 99 human) |
| Training targets dropped because their LaTeX doesn't render (after cleaning) | 1,643 Herald (4%) + 60 human (6%) |
| Human-judged eval set | **50 proofs**: 10 each in algebra, real analysis, complex analysis, topology, linear algebra |
| LLM-judged eval set | 240 (200 Herald proofs from other areas + 40 competition problems) + 142 held-out blueprint proofs (PFR) |
| Statements screened by the student | 305 (2 rounds) |
| Train/val records removed for overlapping an eval/test proof | 211 exact + 167 near-duplicates |
| Similarity of each human-eval proof to its closest remaining training proof | median 0.16, max 0.35 (0 = unrelated, 1 = identical) |
| Raw Qwen3.5-2B speed on the MacBook (bf16, PyTorch/MPS) | ~25 tokens/s; ~11 s per proof with the 2,150-token few-shot prompt, so a full baseline (432 proofs) takes ~2–3 h |
| Baseline outputs that hit the 1,536-token limit | eval_human 5/50, eval_llm 30/240 (test_blueprint running) |
| Estimated fine-tuning time | First estimate: Colab L4 ~1 h for human / herald_matched, ~5.5–6 h for the big runs. **`--check` measured ~900 training tok/s** (from 2 steps): human ~2–2.5 h, big runs ~17–18 h each if it holds; being re-measured on the `human` run. The Mac is impractical: it swapped and halved the baseline's speed |
| Peak GPU memory (L4, micro-batch 2, longest examples) | 10.8 GB of 23 GB |
| Qwen3.5-2B architecture | 24 layers: 18 Gated DeltaNet (linear attention) + 6 full attention (every 4th), hidden size 2048, 8 query / 2 KV heads, vocab 248k |

---

## Timeline

### Project design and data collection (earlier sessions)

- **Goal:** fine-tune a small open LLM to turn Lean 4 proofs into readable English proofs. Compare the base model with the fine-tuned model on the same held-out proofs, using blinded human ratings plus an LLM judge.
- **Why the data is hard to get:** Mathlib has a huge number of Lean proofs but almost no English proofs, only short docstrings. So every English side has to come from somewhere else.
- **Collectors written** (`collect/`):
  - Blueprint projects (PFR, FLT, Carleson, PNT+, …): human-written LaTeX proofs linked to Lean.
  - Stacks Project ↔ Mathlib links.
  - Herald (an LLM-written dataset).
- **1,209 human-written pairs** collected: PNT+ 576, Stacks 283, PFR 177, Carleson 138, FLT 94, Equational 64, Sphere packing 52, Unit fractions 30.
- **Design decisions** (see the decision table below): base model Qwen3.5-2B with thinking off; LoRA fine-tuning; Colab as the main compute; evaluation protocol with blinded A/B ratings.

### Herald downloaded; eval-selection and leakage tools built

- **Herald_proofs downloaded:** 44,553 pairs, all kept.
  - Checked on every row that the Lean proof already includes the theorem statement, so the statement isn't duplicated.
  - Its English is LLM-written, step by step from the Lean proof: well aligned with the Lean, but synthetic.
- **Splits rebuilt:** Herald split by Lean namespace (so related lemmas don't straddle train and test); blueprints split by whole project (PFR and Unit fractions held out).
- **Eval candidate selection** (`collect/select_eval.py`):
  - Herald proofs sorted into five course subjects by Lean name, e.g. `Subgroup.*` → algebra, `IsCompact.*` → topology.
  - Competition problems from Mathlib `Archive/Imo` and Compfiles.
  - Only proofs with 5–40 lines kept (only ~23% of Herald qualifies; most Mathlib proofs are 1–4 lines).
- **Near-duplicate removal** (`collect/similarity.py`): any training proof too similar to an eval/test proof is removed.
  - Similarity = overlap of 3-token sequences (Jaccard index).
  - Threshold 0.4, chosen by reading example pairs: at 0.4 and above they were mirror-image lemmas (e.g. `range_inl` vs `range_inr`); between 0.3 and 0.4, related but different proofs.

### Screening page

- The student had to screen 240 statements. Editing the raw CSV isn't practical (LaTeX shown as raw source), so we built `collect/screen.py`: a local browser page that shows one statement at a time with rendered math and Yes/No buttons, and saves each click into the CSV.

### Screening, competition excluded, final eval set drawn

- **Screening criterion** (the student's own, stricter than "first-semester level"): *"Can I look at proofs for this statement and reliably evaluate their quality?"*
- **Round 1:** 240 statements (40 per subject), Yes count per subject:

  | Subject | Yes / 40 |
  |---|---|
  | Complex analysis | 26 |
  | Real analysis | 22 |
  | Abstract algebra | 8 |
  | Topology | 8 |
  | Linear algebra | 3 |
  | Competition | 0 |

  Talking point: Mathlib states theorems in great generality (modules over arbitrary rings, filters, typeclasses), so most of its linear algebra doesn't look like a linear algebra course.
- **Decision: competition problems excluded from human judgement.** Their themes are hard to gauge, so judging them reliably would take too long. They go to the LLM judge instead (40 problems).
- **Round 2:** 65 more statements for the three short subjects, continuing the same random order.
  - Narrowed to the kind of statement round 1 approved: algebra → group theory only; linear algebra → concrete matrix/determinant/rank/dimension facts.
  - Results: algebra 4/15, topology 5/20, linear algebra 8/30.
  - Totals: algebra 12, topology 13, linear algebra 11.
  - This narrowing happened after seeing round-1 answers but before any model was run. Disclose it in the report.
- **Final draw:** 10 per subject at random from the approved statements (seed 42) = **50 human-judged proofs**.
  - Median proof length 5.5–8 lines per subject.
  - LLM pool: 200 Herald proofs (max 10 per namespace, 127 namespaces) + 40 competition problems.
- **Training data rebuilt** without the eval proofs: 212 exact matches and 166 near-duplicates removed. Train 42,119 / val 604.
- **Project log started** (this file), at the student's request, for the presentation.
- **`PROTOCOL.md` drafted** (pre-registration). It awaits the student's approval and three decisions: few-shot vs zero-shot prompt, primary outcome, LLM judge model.
- **Protocol decisions (student):**
  - **Few-shot prompt for both systems**: style guide + 3 worked examples.
  - **Understandability is the primary outcome.**
  - The judge model is still open. The judge is a separate, stronger model that grades outputs; Qwen3.5-2B is the model under test.
- **Added to the protocol:** base and fine-tuned outputs must come from the same runtime and weight precision (bf16), so the LoRA adapter is the only difference.
- **`CLAUDE.md` written** (read automatically by Claude every session). It contains the standing rules: update this log after every query (the student's request), don't change the eval design silently, never overwrite the student's answers, keep the split rules.
- **Base model checked:** `Qwen/Qwen3.5-2B` on Hugging Face, Apache-2.0, 4.6 GB in bf16.
  - It's a vision-language checkpoint; we use it text-only.
  - Downloaded to the Mac for a smoke test on a few *validation* proofs (not eval proofs).
  - The real baseline run waits until the prompt is frozen, because the baseline must use the exact prompt the fine-tuned model gets.
- **Smoke test of the raw model** on 3 *validation* proofs (placeholder zero-shot prompt):
  - It runs on the Mac at ~25 tokens/s; thinking mode is properly off.
  - Quality is weak, so there's room for fine-tuning to help:
    - (1) It misstated a theorem, writing "for any δ > 0" where Lean says "for all δ close enough to 0⁺". This is a faithfulness error.
    - (2) It invented a definition and rambled until the token limit.
    - (3) It just copied the Lean code back.
  - Good examples of baseline failure modes for the presentation.
  - At this speed the full baseline (~430 proofs) would take ~3 h on the Mac. Colab with the fast kernels (`flash-linear-attention`, `causal_conv1d`, CUDA only) will be much faster.
- **Data bugs found through the smoke test, and fixed** (`common.clean_lean` / `lean_problems`, applied in `build_splits.py`):
  - **Unit-fractions blueprint is Lean 3** (`begin … end`): all 30 records dropped. test_blueprint is now PFR only: 162 → 142.
  - **41 PNT+ blueprint records** had a `blueprint_comment /-- … -/` block (English blueprint text) attached after the Lean code. It was cut off, and the collector regex was fixed for future runs.
  - **56 garbled Herald records** (docstring fragments mixed into the code, detected by unbalanced `/-` `-/`) were dropped.
  - Two of them were in the LLM-judged pool. They were replaced by the next 2 eligible proofs in the *same* seeded order, so the other 238 are unchanged.
  - **The human-judged 50 are unchanged** (verified against a backup in `data/eval/pre_cleaning/`).
  - Splits rebuilt: train 42,064 / val 604 / test_blueprint 142.

### Prompt drafted, generation script, course requirements

- **Decision (student): strip comments from the Lean input**, for training and evaluation, so the model translates code rather than English hints.
- **Style guide + 3 few-shot examples drafted by Claude for the student to edit** (`prompts/style_guide.md`, `prompts/examples.md`):
  - Algebra: `Subgroup.inf_mul_assoc` (Dedekind modular law).
  - Real analysis: `Real.sin_lt` ($\sin x < x$).
  - Topology: `IsCompact.exists_forall_le'` (extreme value theorem argument).
  - All three are statements the student approved but that weren't drawn. Their similarity to any test proof is ≤ 0.08, and they are excluded from training.
  - For contrast, Herald's English for `sin_lt` is long and bullet-heavy; the style guide asks for concise textbook prose.
- **`experiment/generate.py` written.** It applies the frozen settings (greedy, thinking off, bf16, max 1,536 tokens), resumes after interruptions, and refuses to mix outputs from different prompts or settings (prompt fingerprint).
  - Tested on 1 validation proof: 11 s.
  - The output followed the example format but invented a step about units (a faithfulness error).
- **Course requirements received** (project spec + oral-presentation rubric). Gaps they reveal in our plan:
  - experiment tracking (TensorBoard/W&B: loss curves, per-epoch metrics, hyperparameters);
  - a uv lockfile or Dockerfile (≤3 setup commands; Colab-only isn't allowed);
  - a GitHub repo with a README (codebase map, architecture diagram, AI usage log);
  - AI transcripts in `transcripts/`;
  - a ~4-page LaTeX report;
  - an oral check: core equations (attention, loss), tensor pipeline and batching, initialization, ≥2 experimental conditions, and every member explaining any code block.
- **Experimental-conditions requirement clarified** (student asked).
  - Spec: "Compare at least two meaningful experimental conditions (architecture variants, hyperparameters, data augmentation strategies, etc.)".
  - Rubric: "Comparison of conditions (baselines vs. proposed models)", and technical grading wants "meaningful experiments (not just one training run)".
  - Proposed (pending the student's decision): base vs fine-tuned, plus a training-data comparison with a size-matched pair.
- **Model question raised by the student:** Qwen3.5-2B is a hybrid (18 Gated DeltaNet + 6 attention layers). That's relevant to the "core equations" part of the oral exam, and its fast kernels are CUDA-only (slower on the Mac).

### Experimental conditions chosen; literature check

- **Architecture variants are not required.** The spec lists them as one example ("architecture variants, hyperparameters, data augmentation strategies, etc."), and the rubric accepts "baselines vs. proposed models".
- **Decision (student): compare training data.** Conditions: 0 base / 1 human-only (940) / 2 Herald-940 (size-matched) / 3 Herald-large (~15k) / 4 both (main). Recorded in PROTOCOL.md.
- **Literature check on common practice** (sources in the chat answer):
  - LoRA SFT of a pretrained decoder-only LLM is the norm.
  - "LoRA Without Regret" (Thinking Machines, 2025):
    - Put LoRA on **all** layers, especially the MLPs; attention-only LoRA underperforms.
    - The best LoRA learning rate is ~10× the full-fine-tuning one.
    - On small/medium SFT data LoRA matches full fine-tuning.
  - Related work to cite: Herald (ICLR 2025); Hattori et al. 2025 (INLG, step-wise informalization + recursive summarization); "Lean-ing on Quality Data" (2502.15795, back-translated proofs); Process-Driven Autoformalization (2406.01940).
- **Verified on our model:** the standard LoRA target list misses all 18 Gated DeltaNet layers. Targeting all linear layers = 16.8M trainable parameters (0.9% of 1.88B) at rank 16, vs 10.9M for the standard list.
- **Considerations raised for later decisions:**
  - Herald has been public since 2024, so Qwen3.5 may have seen the eval proofs' Herald English (contamination).
  - Self-preference risk if Claude is the judge, since Claude wrote the few-shot examples.
  - Verbosity bias (Herald-trained outputs may be longer, and judges favour length).
  - Train/inference prompt mismatch (few-shot at inference).
  - Normalize LaTeX delimiters in the training targets.
  - Single seed per condition.
- **Reproducible environment set up (course requirement):** uv project (`pyproject.toml` + `uv.lock`, Python 3.12) with torch 2.13.0 / transformers 5.20.2 pinned.
  - Done *before* the baseline, so base and fine-tuned outputs come from identical library versions.
  - Verified: the same validation proof gives token-for-token identical output in the uv and conda environments.
  - `.gitignore` added (excludes `.venv`, the 180 MB Herald file, `repos/`).
- **Student question: could LLM-written few-shot examples bias every output?** Answer given:
  - The examples shape *every* output (format, length, level of detail), but identically for both systems, so the base-vs-fine-tuned comparison stays fair.
  - The real risks are four:
    - (1) any subtle error or unfaithful step in an example gets imitated;
    - (2) the examples should reflect the *human rater's* idea of understandable, not an AI's;
    - (3) self-preference if a Claude judge grades outputs that imitate Claude-written examples;
    - (4) the report is stronger if the examples were written by a mathematician.
  - **Recommendation: the student writes or rewrites the three English proofs (and reviews the style guide) in their own words, checking every step against the Lean.** Decision pending.
- **Research saved** to `docs/RESEARCH_NOTES.md` at the student's request: related work table, Qwen3.5-2B architecture (official card: 6 × (3 Gated DeltaNet + 1 Gated Attention)), the Gated DeltaNet and loss equations, LoRA practice and initialization, LLM-judge biases, open considerations.

### Few-shot examples replaced; student writes the English

- **Decision (student): use simpler proofs, 2 examples (one algebra, one analysis), with the English written by the student.**
  - The motivation was the student's concern that LLM-written examples would shape every output.
- **Chosen by the student** from a shortlist of short, classic first-course proofs, none in any test set:
  - Algebra: `isCyclic_of_orderOf_eq_card` (herald:2230): if $x$ has order $|G|$ then $G$ is cyclic. 4 lines.
  - Analysis: `Real.add_one_lt_exp` (herald:1539): $x + 1 < e^x$ for $x \ne 0$. 7 lines with nested cases. The richer option was chosen over $\log x \le x - 1$.
  - Similarity to test proofs: 0.09 and 0.10.
- **Disclosed:** the $e^x$ proof *cites* the bound $e^y < 1/(1-y)$ for $0<y<1$, which is the statement of one of the 50 human-eval proofs (`Real.exp_bound_div_one_sub_of_interval'`). Judged negligible:
  - only the statement appears, which the model is given in Lean anyway when translating that item;
  - its proof is never shown;
  - both systems get the same prompt.
- `prompts/examples.md` now has the Lean plus hidden step-by-step notes for the student (HTML comments, never sent to the model). The English sections are TODO; `generate.py` refuses to run until they're written.
- The old 3 Claude-written examples went back into training; the 2 new ones are excluded (train 42,062).

### Should the English proofs be in LaTeX?

- **Student question:** is there any use in the English proof being written in LaTeX?
- **Answer: yes, keep LaTeX, but render it for the human rater and clean the training targets.** The reasons:
  - Rendered, it reads like a textbook. Plain text/Unicode gets ugly or ambiguous for fractions, sums, preimages and matrices.
  - The training data is already LaTeX, so plain text would mean rewriting 42k targets. Qwen was pretrained on large amounts of LaTeX math.
  - The LLM judge reads raw LaTeX without trouble.
- **Measured in `train.jsonl`:**
  - Herald uses `\(…\)` in 40,386 of 41,122 records (98%) and `$` in 4,388.
  - Blueprints and Stacks use `$` in 894 of 940.
  - 427 of the 940 human records contain blueprint/Stacks macros (`\lean`, `\uses`, `\leanok`, `\ref`, `\cite`, `\label`).
- **Problems this raises, and the recommendation for each (awaiting the student's OK):**
  - (1) **Delimiter style gives away the source.** Normalize everything to `$…$` / `$$…$$`. Otherwise the human-only and Herald conditions differ in a trivial formatting habit that a judge could notice.
  - (2) **Macros don't render.** Strip them, or the model learns to emit `\uses{…}` junk.
  - (3) **Broken LaTeX.** The rating page renders with KaTeX and shows failures as is; a rendering failure is a real defect and is rated as such.
  - (4) **Optional metric.** The KaTeX render-failure rate could be a cheap, objective secondary metric. It would need adding to PROTOCOL before it's frozen.

### LaTeX cleanup done; render-failure metric added

- **Decision (student): fix 1 (one delimiter style) and 2 (remove macros); implement 4 (render-failure rate as a secondary metric).**
- **`collect/latex.py`** (new) does two jobs:
  - `clean_english` normalizes a training target:
    - `\(…\)` → `$…$` and `\[…\]` → `$$…$$`; display environments (`equation`, `align`, …) → `$$…$$`.
    - Each project's own macros are expanded (e.g. Carleson `\fp` → `\mathfrak p`, Equational `\op` → `\diamond`, Stacks `\Spec`).
    - Bookkeeping is removed (`\lean`, `\uses`, `\leanok`, `\label`, `\cite`, Stacks reference notes).
    - Cross-references become words ("by Lemma \ref{x}" → "by an earlier lemma"). An equation referenced in the same proof gets a number, (1).
    - Lists become lines "(1) …", and lines wrapped in the .tex source are joined.
  - `latex_problems` runs the **real KaTeX 0.16.11** (the version the browser pages use) inside Python, through the V8 engine (`mini-racer`, added to `pyproject.toml`). The KaTeX file is vendored in `collect/vendor/`. A proof fails if a math delimiter is unclosed, KaTeX rejects a formula, or a LaTeX command is left in the plain text.
- **`collect/latex_macros.py`** (new) reads each blueprint's/Stacks' macro files and writes `collect/latex_macros.json`, with the repo commits recorded. The blueprint repos were re-cloned (sparse, preamble files only) into `repos/` for this.
- **Before vs after cleaning:**
  - Human proofs that don't render: 753 of 1,044 before, 60 after. That's 6%: mostly Stacks commutative diagrams (`\xymatrix`, which KaTeX can't draw), pasted Lean code, and a few author typos.
  - Herald: 1,643 of 41,622 (4%). These are genuine LaTeX errors by the LLM that wrote Herald, e.g. `\text{rank_top}`, Lean notation like `\bind`, and `tikzcd` diagrams. Cleaning doesn't change them; they're dropped.
- **`build_splits.py`** now cleans train/val targets and drops the ones that still don't render (`stats.json`: `dropped_latex_does_not_render`). Train 42,062 → **40,381**; human training pairs 940 → **885**; val 604 → 582.
  - **Eval and test files are byte-identical** to before (checked); their reference English is untouched.
  - All 40,963 train+val targets now render.
- **Render-failure metric:** `experiment/render_check.py --runs base [finetuned]`. It writes `outputs/<run>/render_check.jsonl` and prints the failure rate per set. With two runs it adds a paired exact McNemar test. Both delimiter styles are accepted, so the base model isn't penalized for writing `\(`.
- **PROTOCOL.md updated:**
  - LaTeX cleanup paragraph; secondary metric definition; rating page renders math with KaTeX and shows broken math as is; decision 4.
  - Conditions now use **885** human pairs, and "Herald-940" is renamed **Herald-matched (885)**.
- **Style guide:** added "use only standard LaTeX commands, and keep LaTeX commands inside the math" (for the student's review).
- **`generate.py`** now also refuses to run if the student's example English doesn't render.
- Unit tests: 11, all passing (new: `test_latex_problems`, `test_clean_english`).

### How to write the example statements

- **Student question:** what were the two example statements, and how should they be written?
- **Answer:**
  - Example 1: if $x$ in a finite group $G$ has order $|G|$, then $G$ is cyclic.
  - Example 2: $x + 1 < e^x$ for every real $x \ne 0$.
  - Write each as "Theorem. <statement in ordinary math>", then "Proof. … ∎", with math in `$…$`. Use the preview (Cmd+Shift+V) to check that it renders.
- **Guard tightened:** the student deleted the TODO line in Example 1, leaving the English empty, which the TODO check would have let through. `generate.py` now also refuses an empty example.

### Student wrote the example English; technical fixes

- **The student wrote both example proofs.** The original draft is kept in `prompts/examples_student_draft.md`.
- **Technical fixes, made at the student's request** (both now pass the KaTeX check):
  - LaTeX:
    - `\left g \right` → `|g|` (`\left` needs a delimiter).
    - `\begin[align*]{…}\end[align*]` → `$$\begin{aligned}…\end{aligned}$$`.
    - Math inside `\text{…}` moved out; `<=` → `\le`; `*` dropped; `\mathbf{R}` → `\mathbb{R}`.
  - Format: added the "Theorem." statement, "Proof." and ∎ that the style guide requires (statement wording as suggested in the previous answer).
  - Example 1: made the conclusion explicit. The contradiction shows $g^1,\dots,g^{|G|}$ are distinct, so $|\langle g\rangle| \ge |G|$, and with $\langle g\rangle \subseteq G$, $\langle g\rangle = G$, so $G$ is cyclic.
  - Example 2: **math error fixed.** The theorem is the *strict* inequality for $x \ne 0$, but the draft proved $\le$ for all $x$. Now it assumes $x \ne 0$, so $x^2 > 0$ and $e^c > 0$ give $<$. Also added "$c$ between $0$ and $x$".
- **Raised with the student (not changed): faithfulness to the Lean.**
  - Example 2 uses Taylor's theorem, while the Lean proof splits into the cases $x>0$, $x \le -1$ and $-1<x<0$ and uses the bound $e^y < 1/(1-y)$. The style guide says "follow its structure … do not invent steps", and the Faithfulness rubric scores exactly this, so the example as written teaches the model to ignore the Lean.
  - Example 1 re-proves "order of $g$ = $|\langle g\rangle|$", which the Lean cites as a known fact; otherwise it follows the Lean's structure.
  - Decision pending.
- **Student edited Example 2 again** (still the Taylor proof). Two problems were pointed out, not changed (the student's deliberate edit):
  - "for some $0 \le c \le x$" holds only for $x > 0$. For $x < 0$, $c$ lies between $x$ and $0$, so "between $0$ and $x$" is needed.
  - The step "$1 + x \ge 1 + x + x^2 e^c/2$" has the wrong direction. Since $x^2 e^c/2 > 0$, it must be $<$; as written, the chain concludes $x + 1 \ge e^x$, the opposite of the theorem.

### Faithfulness → Correctness

- **Example 2 fixed at the student's request:**
  - "$c$ strictly between $0$ and $x$" (was $0 \le c \le x$);
  - "$1 + x < 1 + x + x^2 e^c/2!$" (was $\ge$).
  - Both examples render.
- **Decision (student): English proofs need not follow the Lean step by step.** In the student's words: it's okay for the output not to match exactly what Lean does, since Lean proofs are sometimes not helpful for discovering helpful lemmas or insights into new research topics, connections to other areas, etc.
- **Consequences, agreed with the student (they chose "Correctness"):**
  - Rubric: **Faithfulness (1–5) → Correctness (1–5)**. Is this a correct proof of exactly the Lean statement, by any method? H2 is now "Correctness is not lower for fine-tuned".
  - Style guide: "Be faithful to the Lean proof … do not invent steps" → "Be correct, and prove the same statement … use the Lean proof as your guide … you may take a clearer or more insightful route".
  - The PROTOCOL question is reworded: "more understandable without becoming less correct".
  - LLM judge only: an extra exploratory tag, "follows the Lean's structure: yes/partly/no".
  - New limitations in PROTOCOL:
    - correctness of a different route rests on the rater, not Lean;
    - Herald's training English follows the Lean closely, so fine-tuning may pull the model toward the Lean's route.
- The examples now match the instructions: Ex. 1 mostly follows the Lean; Ex. 2 takes a different route (Taylor).

### Protocol approved, prompt frozen

- **The student approved the style guide and PROTOCOL.md.** The protocol is now **frozen**, with prompt fingerprint **`5b85ba407e11`**.
- Smoke test on one validation proof (herald:27247) with the frozen prompt:
  - 178 tokens in 9.0 s on MPS; it renders.
  - The format was followed (Theorem./Proof./∎), but the math was weak: it claimed two primes are "associated" with no justification. The test output was deleted; it isn't part of any result.
- Next: the student runs the baseline, `caffeinate -i uv run python experiment/generate.py --run base`.

### Baseline started; training script written

- **Baseline started by the student** (`--run base`,), running in the project's uv environment. The student asked whether to switch to `dl_env`; the answer was no, because `uv run` always uses `.venv`. After ~45 minutes, 45 of 50 human-set proofs were done (~11–14 s each).
- **Decision (student): the training prompt is the exact test-time prompt** (style guide + 2 examples + Lean), so there's no train/test mismatch.
  - Cost: about 1,800 tokens per example, vs ~1,060 with the style guide only and ~600 with the bare instruction.
  - The few-shot prefix is now 1,210 tokens, because the student's examples are short.
- **`experiment/train.py`** (new): a plain PyTorch loop, commented for the oral exam.
  - Data: conditions human / herald_matched / herald_large / both, selected from one seeded Herald shuffle. Each example is encoded with the test prompt; labels are −100 on the prompt.
  - Batching: right padding; micro-batch 2 × 8 accumulation.
  - Model: LoRA r16/α32 on all 186 linear layers; bf16 frozen base; gradient checkpointing.
  - Loss: computed by hand, applying `lm_head` only at answer positions (saves ~1 GB per example).
  - Optimization: AdamW at 2e-4, warmup + cosine, clipping at 1.0, 2 epochs.
  - Logging: TensorBoard plus `runs/<run>/log.jsonl`. Validation loss (all / human / Herald) is logged at step 0 and 4× per epoch.
  - Saving: an adapter per epoch in `checkpoints/<run>/epochK/`; the final epoch is evaluated.
- **Verified on the CPU** with a tiny random model of the same architecture (`--smoke`, ~40 s):
  - The starting loss is 12.43 ≈ ln(248,320), as expected for a random model.
  - The trained part of each example is exactly the English + `<|im_end|>`.
  - LoRA reaches every layer type.
  - Our loss equals Hugging Face's built-in loss (12.460493 for both).
  - These checks are now `tests/test_train.py` (5 tests, ~12 s).
- **Length limit raised** from 3,300 to 4,608 tokens: at 3,300 it would have dropped 8 human examples and broken the 885 = 885 size match. The longest example is 4,169 tokens.
- **Training tokens per epoch:** human 1.6M, herald_matched 1.6M, herald_large 27.1M, both 28.7M, so ~118M tokens for 2 epochs over all conditions.
  - Rough estimate: ~7–11 h on a Colab L4. The first real run will give the true speed. If time runs short, PROTOCOL says to drop herald_large first.
- **GPU kernels:** added the optional extra `cuda` (`flash-linear-attention`, Linux only) to `pyproject.toml`. Install with `uv sync --extra cuda` on the GPU machine; the Mac environment is unchanged.
- `.gitignore`: `checkpoints/` (adapters ~67 MB each) and the smoke-test logs.
- **Open issue:** `data/processed/train.jsonl` is 148 MB, over GitHub's 100 MB file limit. It needs compressing, Git LFS, or rebuilding on the GPU machine before the Colab run.
- PROTOCOL: training details filled in (they add detail and change nothing above). RESEARCH_NOTES: the tensor pipeline written up for the oral exam.

### Training logs checked against the spec

- **Student question:** is TensorBoard (no W&B login) appropriate for the assignment?
- **Checked against the spec PDF** (§2): "Log all runs with MLflow, Weights & Biases, or TensorBoard. Submitted training logs must include loss curves, evaluation metrics per epoch, and hyperparameter configurations." The deliverables checklist asks for "TensorBoard exports, in repo or linked".
  - TensorBoard is explicitly allowed.
  - Loss curves and hyperparameters were already logged (config text, `add_hparams`, `config.json`).
  - **Gap:** validation loss was the only per-epoch metric.
- **Added to `train.py`:**
  - Validation **perplexity** and **next-token accuracy** (alongside the loss, split human/Herald).
  - At epoch 0, 1 and 2, the model translates **16 fixed validation proofs** (8 human, 8 Herald) greedily with the real settings. Logged: `gen/render_failure_rate`, `gen/mean_output_tokens`, `gen/hit_token_limit_rate`, 2 sample outputs (TensorBoard text) and all 16 in `runs/<run>/samples.jsonl`.
  - Epoch 0 = the base model, so every curve starts from the baseline.
  - Cost: roughly 15 minutes per condition on an L4 (estimate).
- These are monitoring metrics, not outcomes (added to PROTOCOL's training details). `runs/` stays in git, so the logs are part of the repo. Smoke test and the 5 unit tests pass.

### Baseline "hit limit" outputs

- **Student question:** what does "(hit limit)" in the baseline progress mean?
- **Answer:** the output reached the 1,536-token cap set in PROTOCOL without the model finishing, so it was cut off.
- **Human set finished: 5 of 50 hit the limit (10%):** herald:17455, herald:15854, herald:10525 and 2 others.
  - Reading them: thinking mode is off, yet the base model starts *thinking aloud* ("Wait, … No.", "Let's re-read the target", checking cases) instead of writing a proof, and goes in circles.
  - herald:10525 repeats `$$` 24 times.
- No change: the cap is pre-registered. Cut-off outputs are rated as they are (an unfinished proof) and counted separately.
  - They are probably also render failures, because the math is cut off mid-formula.
  - Good material for the report: one thing fine-tuning may fix is this rambling.
- **Student question: why is the limit there?** Answer given:
  - Time: a looping model could otherwise run to the 262k-token context. Each limit hit already took 62–81 s on the Mac.
  - A common budget for both systems.
  - Rateable length.
  - Room above normal lengths:
    - human-set reference proofs: median 726 tokens, max 1,205;
    - base outputs that finished: median 379, max 1,148.
  - **Caveat found:** 3 of the 240 eval_llm reference proofs are longer than 1,536 tokens (herald:9016 at 1,931, herald:41312 at 1,627, herald:41461 at 1,538). A faithful translation of those could be cut off. That's a known, small limitation (LLM-judged set only); mention it in the report.

### Ready to fine-tune? Time estimates

- **Student question:** once the baseline finishes, can fine-tuning start? Architecture recap, and how long it takes on the Mac vs Colab.
- **Baseline progress:**
  - eval_human done: 5/50 hit the limit, 20.9 tok/s.
  - eval_llm done: **30/240 hit the limit (12.5%)**, 18.2 tok/s, mean 35 s per proof.
  - test_blueprint started (142 proofs, ~70 min left). The Mac runs slower than the 25 tok/s measured at first (fanless throttling).
- **Cost model:**
  - Training with LoRA + gradient checkpointing ≈ 6 × (1.37B non-embedding params) ≈ 8–10 GFLOP per token: forward, recomputed forward and backward to the inputs. The LoRA weight gradients are negligible.
  - Validation (forward only) costs about ⅓ as much per token. There are 9 validation passes per run (step 0 + 3 per epoch + end of each epoch) over ~1.05M tokens, plus the 16-proof translation check 3 times.
- **Colab L4 estimate** (121 TFLOPS bf16 peak; assume 20–35% utilization, so ~2,000–4,500 training tok/s, ~3,000 central):

  | Condition | Training | Val + translation check | Total |
  |---|---|---|---|
  | human | ~20 min | ~35 min | **~1 h** |
  | herald_matched | ~20 min | ~35 min | **~1 h** |
  | herald_large | ~5 h | ~35 min | **~5.5 h** |
  | both | ~5.3 h | ~35 min | **~6 h** |

  All four: **~13 h** (range ~9–20 h). This replaces the earlier "7–11 h", which left out validation and generation. For the small conditions, validation costs as much as training.
- **Mac estimate** (M5 GPU through PyTorch MPS, no fast GDN kernels, fanless): guessed at 200–500 training tok/s.
  - human alone: ~5–8 h.
  - herald_large / both: ~1.5–3 days each, not practical.
  - Memory (24 GB shared) is probably fine but untested at 4,608-token sequences.
  - The Mac is only realistic for a short real-model check.
- **Not ready yet** (gaps found):
  1. The real model has never gone through `train.py`; only the tiny random model has. Do a few real steps before paying for Colab.
  2. Code + data still need to get to Colab (no git repo yet; `train.jsonl` 148 MB).
  3. Colab can disconnect. A 5–6 h run with no mid-run resume could be lost. Save to Google Drive and/or add a resume option.
  4. Run `render_check.py --runs base` when the baseline finishes.

### Real-model check, resume, Colab bundle

- **Student request:** run the real-model check now, alongside the baseline, to get the Colab training going as fast as possible.
- **`train.py --check`** (new): the real model, the 2 longest + 30 random examples, 1 epoch, 4 validation examples, 2 translations capped at 64 tokens. Every part of the script runs once.
- **Mac result** (run alongside the baseline):
  - The real model loaded, LoRA attached, and the step-0 numbers are sensible:
    - val loss 0.82 (perplexity 2.3), next-token accuracy 79%;
    - human references are harder (loss 1.47) than Herald ones (0.61).
  - **Stopped after ~20 min inside the first optimizer step**, for two reasons:
    - The Mac was swapping (34.5 GB of swap).
    - It **halved the baseline's speed** (~18 → ~8 tok/s). The baseline outputs are unaffected (greedy decoding), only its time.
  - The backward pass, memory and GPU kernels are tested instead by the same `--check` on Colab, in minutes, on the hardware the real runs use.
  - So the Mac is no use for training this model, even for a check, while the baseline runs.
- **`--resume` + `--save-every 100`** (new):
  - Every 100 steps (~15 min on an L4) and at each epoch end, `checkpoints/<run>/resume.pt` is saved. It holds the LoRA weights, AdamW state, step and RNG state, and the save is atomic.
  - `--resume` continues from it, rebuilds the data order from the seed, and trims `log.jsonl`, `samples.jsonl` and TensorBoard (`purge_step`) back to the saved step.
  - **Tested:** a tiny-model run killed after step 2 and resumed gives byte-identical losses, validation metrics and samples to an uninterrupted run.
- **`experiment/colab_bundle.sh`** (new) → `dist/lean2nl_colab.zip`: 28 MB with code, prompt, environment files and train/val (no eval/test data).
  - Tested: the unzipped bundle runs the smoke test with prompt fingerprint `5b85ba407e11`.
  - `dist/` is git-ignored.
- **`docs/COLAB.md`** (new): copy-paste Colab cells. The project folder lives in Google Drive, so logs and checkpoints survive disconnects. The steps:
  - L4 runtime;
  - `uv sync --frozen --extra cuda` into `/content/venv`;
  - `--check`, then `human`, `both`, `herald_matched`, `herald_large`, each with `--resume`.
- This partly answers the "how does train.jsonl get to the GPU" question (via Drive, not GitHub). The repo question (git init vs Classroom) is still open.
- **Student had never used Colab** (only logged in so far). They were given beginner step-by-step instructions: upload the zip to Drive, buy pay-as-you-go units if L4 is locked, select the L4 runtime, connect, how cells run, Cells 1–3, and to paste back the `--check` output. Next: review that output, then start `--condition human`.
- Student asked whether `/content/drive` must be changed to their own folder name. No: it is the mount point on the Colab machine, the same for everyone. The account comes from the permission pop-up, and My Drive is always `/content/drive/MyDrive`. The paths only change if the zip isn't at the top level of My Drive.
- The student's Colab is in Japanese. While connecting it showed 接続中 ("connecting"). Advice: normally 10–60 s, up to 2–3 min for a GPU; reload and reconnect after ~3 min; report any pop-up. The student was given a table of the Japanese menu names.
- Colab replied "選択した GPU タイプは使用できませんでした。現在 T4 に接続しています" (L4 unavailable, connected to a T4).
  - **Don't train on a T4:** no hardware bf16, so it's several times slower, and its 16 GB may be too small.
  - Likely cause: no pay-as-you-go units yet (free tier = T4 only). Fix: buy the $9.99 / 100-unit pack, then select L4.
  - If units are already bought, L4s are busy: retry in 5–10 min, or use an A100 (faster but more units per hour; check the budget first).
- The student asked where the runtime-type window is. Answer: menu ランタイム → ランタイムのタイプを変更, or the ▼ next to 接続; choose L4 GPU → 保存. Corrected an earlier claim: that window may not show the cost per hour. The resources panel (click RAM / ディスク) shows the units left and the usage rate.
- "Nothing is connecting." Troubleshooting sent:
  - disconnect, reload, reconnect;
  - test with a CPU runtime, to tell a GPU / units problem from a browser problem;
  - try Chrome instead of Safari, and turn off ad blockers;
  - waiting for the student's answers: corner status, whether CPU connects, browser, whether units were bought.
- **Connected to an L4.** The student was given the steps again (Japanese UI labels): check the zip is in My Drive, Cell 1 (mount), Cell 2 (install), Cell 3 (`--check`), then paste the output.
- Cell 2 failed: `unzip: cannot find or open ../lean2nl_colab.zip` (the zip isn't at the top level of My Drive). The student was sent a cell that lists My Drive and searches for the zip, and told how to upload or move it, then rerun Cell 2.
  - Side note: Colab's Python is 3.13 but the project needs ≤3.12; `uv sync` downloads Python 3.12 itself, so no action is needed.
- The zip was in `MyDrive/COMP 395 Deep Learning Final Project/`. Kept there; Cell 2's unzip now points at that path, in quotes. The project still unpacks into `MyDrive/lean2nl`, so the other cells are unchanged. `docs/COLAB.md` has a note about this.
- **Cell 2 succeeded on Colab:**
  - NVIDIA L4 (23,034 MiB), system CPython 3.12.3, 84 packages from `uv.lock`;
  - torch 2.13.0, transformers 5.20.2, peft 0.22.0, flash-linear-attention 0.6.1, triton 3.7.1.
  - The Linux torch wheel pulls in CUDA 13 libraries, which need a recent NVIDIA driver. Before `--check`, the student runs a quick cell (`nvidia-smi` + `torch.cuda.is_available()`) to confirm the GPU is usable. Otherwise `train.py` would fall back to `mps` and fail with a confusing error.
- The student asked what to do with the old "find the zip" cell. Answer: reuse it for the GPU test (or delete it); cells only run when run, so it does no harm.
- GPU test on Colab passed: driver 580.82.07 (CUDA 13.0), `torch 2.13.0+cu130`, `torch.cuda.is_available()` = True. Next: `--check`.
- **`--check` passed on the Colab L4** (2.9 min):
  - fla kernels in use (only `causal_conv1d` falls back, which is cheap);
  - **peak memory 10.8 GB** of 23 GB, with the 2 longest examples in one micro-batch, so the worst case;
  - 16,819,200 trainable parameters (0.89%), prompt fingerprint `5b85ba407e11`;
  - on 4 val proofs, after 2 steps: val loss 0.82 → 0.75, token accuracy 79% → 81%.
- **Speed lower than estimated:**
  - Step 1 printed 225 tok/s, but it includes one-time Triton kernel compilation. Step 1 had 28,388 tokens (recomputed on the Mac), so it took ~126 s.
  - Step 2 (32,307 tokens) + the epoch-end metrics took ~48 s, so **~900 training tok/s**, not the 2,000–4,500 estimated.
  - If that holds: human ~2–2.5 h with validation; herald_large / both ~17–18 h each, which doesn't fit.
  - To be measured on the real `human` run (cumulative tok/s at steps 10–30). Then decide how to handle the big runs. Options: a larger micro-batch (the effective batch stays 16, so the same loss), fewer validation passes, or a smaller `--n-large`; the last needs the student's agreement and a deviation entry.
- The student started `--condition human --resume` on Colab and will paste the `step` lines after ~30 min. They were told not to run other cells meanwhile and to keep the tab open and the Mac awake.
- **OOM warnings in the first minutes** of the `human` run: `CUDACachingAllocator … memory allocation failed with OOM … trying to allocate 1459617792 bytes (free: 751960064)`, twice, during step-0 validation. There was no crash: PyTorch freed its cache and retried.
  - Cause: the fp32 vocabulary logits for one long validation answer (~1,470 answer tokens × 248,320 × 4 B ≈ 1.46 GB) need one contiguous block, and the cached memory was fragmented. Real use peaked at 10.8 GB in `--check`.
  - Fix: stop the run, delete `runs/human` and `checkpoints/human` (nothing had been logged yet), and restart with `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`. This is a standard PyTorch allocator setting that doesn't change any numbers. It's now in every training command in `docs/COLAB.md`.
  - The student was told to delete the `rm` cell after using it, so a later resume can't wipe progress.
- Student asked what `trainable params: 16,819,200 || all params: 1,898,644,288 || trainable%: 0.8859` means. They were given the LoRA formula, the per-layer count r(d_in + d_out) summed over 186 layers (computed exactly from the config), the base count 1,881,825,088 (508.6M of it embeddings), and why it matters (memory, a 67 MB adapter, B = 0 start). The table was added to `docs/RESEARCH_NOTES.md` for the oral.
- Student asked about the `causal_conv1d_fn is falling back` message.
  - Answer: it's the 4-tap short convolution in each GDN layer, computed with plain PyTorch. Same result; its compute is tiny compared with the matrix multiplications. The important kernel (`chunk_gated_delta_rule`) is fast.
  - Not installing `causal_conv1d`: it needs a CUDA build on Colab, which is fragile with torch 2.13 / CUDA 13, and the run would have to stop. It's on the list of things to profile if the speed is too low for the big runs.
- Student asked why no `step` lines had appeared yet. Answer: the step-0 measurements run first: validation loss on 582 proofs (~5–10 min) and 16 full translations (~5–15 min), so ~15–25 min before step 1. Liveness: the spinning cell icon and GPU RAM in the resources panel. Escalate after ~35 min.
- Restarted `human` run, at 7.5 min:
  - 885 train (0 too long) and 582 val; fingerprint OK;
  - **no OOM warnings** (expandable_segments works);
  - the `causal_conv1d_update` message shows it has reached generation, so the step-0 validation pass over 582 proofs took < ~7 min.
- Known gap: a fresh start (no `resume.pt`) *appends* to an existing `log.jsonl`. To redo a run from scratch, delete its folders first (documented in COLAB.md). The code is left unchanged for now, so the zip on Drive doesn't need re-uploading.

### Baseline finished; automatic metrics

- **The baseline finished on the Mac:** 432 outputs (eval_human 50, eval_llm 240, test_blueprint 142). `run_info.json`: mps, bf16, torch 2.13.0, transformers 5.20.2, fingerprint `5b85ba407e11`, greedy, 1,536 max new tokens.
- **`render_check.py --runs base`:**

  | | eval_human | eval_llm | test_blueprint |
  |---|---|---|---|
  | hit the 1,536 limit | 5 (10%) | 30 (12.5%) | 37 (26%) |
  | render failures | 4 (8.0%) | 16 (6.7%) | 34 (23.9%) |
  | failures that hit the limit | 3 | 15 | 34 |
  | median tokens (finished) | 379 | 455 | 549 |
  | starts with the theorem | 50/50 | 240/240 | 142/142 |
  | "thinking aloud" words (Wait / Let me / Hmm) | 5 | 24 | 13 |

- **Finding:** finished base outputs almost always render (2 failures out of 360 finished). Render failures are nearly all runaway outputs cut off mid-formula; in test_blueprint, Greek letters (`\mu`, `\nu`, …) end up outside math once a `$` is left unclosed. So the base model's main weakness is rambling and not stopping, not LaTeX. This gives a concrete prediction for fine-tuning: fewer limit hits, hence fewer render failures.
- **Blinding:** the student was asked not to read `outputs/base/eval_human.jsonl` before the blinded rating (they could recognize outputs). The other sets are LLM-judged only.
- **Next:** build the rating page, `judge.py` and `analyze.py` while training runs. Asked the student which LLM should be the judge (pending).

### LLM judge = Claude Opus 5.5 via the student's subscription

- **Student request:** use their Claude subscription, not a paid API, for the LLM judge. Asked: plan = **Pro**; judge = **Opus 5.5** (recommended over Sonnet 5.5 for checking proofs, despite using more of the allowance).
- **How:** `experiment/judge.py` calls the Claude Code CLI in print mode (`claude -p`) once per judgment, logged in with the subscription.
  - `--bare` can't be used: it only accepts an API key.
  - Flags: `--model claude-opus-5-5 --effort medium --system-prompt <rubric> --tools "" --strict-mcp-config --disable-slash-commands --no-session-persistence --output-format json --json-schema <verdict schema>`.
  - It runs in an empty temporary folder, so the project's `CLAUDE.md` and files (which say which system is which) never reach the judge. A test call confirmed no project context; `ANTHROPIC_API_KEY` is unset, so the subscription is used.
  - The CLI is found on the PATH or in the VS Code extension; the `~/.local/bin/claude` symlink is broken.
- **Design:**
  - Rubric text exactly as in PROTOCOL, plus notes: rate math that wouldn't render as it appears; rate cut-off proofs as they are; order and length shouldn't matter.
  - Structured verdict per proof: correctness 1–5, understandability 1–5, follows_lean yes/partly/no; preference A/B/tie, plus a ≤3-sentence reason.
  - Both orders (`1A`, `2A`).
  - Saves after every judgment and skips finished ones on rerun. On a usage-limit error it stops cleanly, and the same command continues later.
  - **Priority queue:**
    1. both vs base on eval_human (the judge's validation, 100 calls);
    2. both vs base on eval_llm (480) and test_blueprint (284);
    3. then human / herald_matched / herald_large vs base on eval_llm and test_blueprint.
  - ~3,150 calls if all conditions finish; the first 864 are the essential ones.
- **Test** (2 calls, base vs base, identical texts): both orders "tie" with equal A/B scores. ~8 s per call, ~6.3k input + ~0.7k output tokens. Between the two calls understandability was 1 vs 2, so **the judge is a bit noisy across calls**; averaging the orders helps. The test output was deleted.
- **Pro usage is limited and shared with this Claude Code conversation:** run the judge when not working with Claude (e.g. overnight), and measure how many calls fit per 5-hour window on the first run.
- **Blinding:** the student must not look at `outputs/judge/both_vs_base/eval_human.jsonl` before finishing their own ratings.
- PROTOCOL Decision 3 filled in (it was left open at the freeze; this is not a deviation).
- Student asked whether everything waits for fine-tuning.
  - Answer: the student's ratings and the judge need the **`both`** model (0 vs 4), not `human`. Order: human run → both run → generate both on the Mac → rate + judge, while Colab trains herald_matched / herald_large.
  - Meanwhile:
    - Claude builds the rating page and `analyze.py`, and does a full rehearsal with the `human` adapter (generate, render check, a few judge calls).
    - The student pastes the Colab speed, and can start the report (Intro, Related Work, Methods) and oral prep.
  - Asked about the GitHub Classroom link.
- Student asked again how long fine-tuning takes. Updated estimate, including ~1.5 h of fixed checks per run (9 validation passes + 3 translation checks):

  | | at ~900 tok/s | at ~3,000 tok/s |
  |---|---|---|
  | human | ~2.5 h | ~1.5 h |
  | both | ~19 h | ~7 h |
  | herald_matched | ~2.5 h | ~1.5 h |
  | herald_large | ~18 h | ~6.5 h |
  | all four | ~42 h | ~16 h |

  - At ~42 h, the $10 of compute units may not suffice; the student will check units left and the burn rate.
  - Options if slow: a larger micro-batch (effective batch unchanged), fewer validation passes, or drop herald_large (allowed by PROTOCOL). Changing the data size would be a deviation.
  - Waiting for the `human` run's measured tok/s.
- **`human` run, step 1** (after 18.5 min of step-0 checks): `loss 1.2067, lr 6.67e-05, 1284 tok/s`.
  - The LR is right: warmup is 3 steps, so step 1 = peak/3.
  - The speed is likely near-real: the Triton kernels were compiled during `--check` in the same Colab session and cached.
  - Step-0 checks (validation + 16 translations) took ~18.5 min.
  - **New estimate at ~1,300 tok/s:** human ~2–2.5 h, both ~14 h, herald_matched ~2–2.5 h, herald_large ~13 h, **all four ~31 h**.
  - To be confirmed with steps 10–20. The student was asked for their compute units left and the burn rate per hour.
- **Colab budget:** 97.97 compute units left, the **L4 uses ~2.73 units/h**, so ~36 h of L4 time. All four runs need ~31 h (~85 units), so it fits with ~12 units (~4–5 h) to spare.
  - Plan: human → both → herald_matched → herald_large (last, so it is the one at risk, as PROTOCOL allows). The student may buy another pack if needed.
  - Advice:
    - Disconnect the runtime whenever nothing is running: units are charged while connected.
    - **Queue the `both` cell now** so it starts automatically after `human`.
    - Keep the Mac awake overnight (`caffeinate -dims`, plugged in, lid open, Colab tab open). After a disconnect: Cells 1–2, then the same command with `--resume`.
  - GPU RAM in use during training: 8.9 / 22.5 GB.
  - Not changing the micro-batch for speed: it would differ from the `human` run's recipe, and the budget fits without it.

### Deadline replanning (**agreed by the student**; PROTOCOL Deviation 1)

- **Student:** the project is due the next day, with a **presentation** earlier the same day.
- **Problem:** `both` alone needs ~14 h on the L4 (it would finish after the presentation), plus ~3 h of Mac generation, rating, the judge, analysis and the report. That doesn't fit, and `herald_large` (~13 h) certainly doesn't.
- **Proposed deviation:**
  - Train only `human` (running) and `herald_matched` (queued after it).
  - **`human` becomes the main fine-tuned model:** the student rates 0 vs 1 on eval_human with the same H1–H3 and tests.
  - The 1 vs 2 comparison ("who wrote the English, at equal size") is the data ablation.
  - Drop `both` and `herald_large`. PROTOCOL allowed dropping herald_large; dropping `both` is the real deviation.
  - Reason: the deadline. Alternatives offered: `both` with far fewer Herald pairs.
- **Proposed plan for the next day:**
  - download the adapters from Drive and disconnect Colab;
  - generate `human` on eval_human (~25 min), then the other sets in the background;
  - the student rates 50 pairs;
  - analysis + judge on eval_human + slides; then the presentation;
  - afterwards: the judge on the larger sets (within the Pro limit), the herald_matched comparison, report, README, transcripts, repo.
- Student asked whether to train human and herald_matched at the same time.
  - Answer: on the same GPU each runs at about half speed (the GPU is already saturated), so there's no gain, and a risk of running out of memory (~11 GB peak each, 22.5 GB total).
  - A second Colab runtime would finish herald_matched ~2 h sooner for ~6 extra units. It isn't worth it: the student is asleep then, and herald_matched is only needed after the presentation.
  - Recommendation: queue it in the same notebook.
- **Student agreed to the plan.** It was recorded as PROTOCOL "Deviations" item 1 (dated, with reasons and alternatives).
- Student asked whether it still meets the course's comparison requirement. The spec says: "Train at least one deep learning model … Compare at least two meaningful experimental conditions (architecture variants, hyperparameters, data augmentation strategies, etc.)", and the grading asks for more than "just one training run".
  - Answer: yes. There are **two trained conditions** (Human-only and Herald-matched, whose training data differ in who wrote the English, at equal size) plus the base model. The comparisons are 0 vs 1 (does fine-tuning help; human-rated) and 1 vs 2 (data source; LLM-judged).

- Student asked whether a cell with `--condition human` had queued `both`. No: that cell is the running `human` run. Delete any separate `--condition both` cell, and queue `herald_matched`.
- Student asked whether Colab logs the loss and LR through Hugging Face or W&B. No: `train.py` writes TensorBoard event files itself, plus `log.jsonl`, `config.json` and `samples.jsonl`, to `MyDrive/lean2nl/runs/<condition>/`. That meets the spec's logging requirement.
- **`human` run, step 20** (29 min after the start): `loss 0.9646, lr 1.90e-04, 863 tok/s`.
  - The loss is falling (1.21 → 0.96). The LR matches the cosine schedule at step 20.
  - The cumulative tok/s includes the step-14 validation pass, so the training speed is higher than 863.
  - Steps 1 → 20 took ~10.5 min. Expected: `human` done first, then `herald_matched` ~2 h later.
- **Rating page built:** `experiment/rate.py` (port 8766).
  - `calibration` picks 5 approved-but-not-drawn statements, one per subject, seed 42 → `data/eval/calibration.jsonl`: herald:16885 (algebra), 11372 (real analysis), 23437 (complex analysis), 23073 (topology), 31801 (linear algebra).
  - `setup --system human` builds `data/eval/rating_items.json` (no system names) and `rating_key.json` (blinding key; the student must not open it): 5 calibration pairs first, then the 50 eval_human pairs shuffled, with A/B random (seed 42).
  - Serving: the Lean proof (comments stripped, as the models saw it) and Proof A | Proof B side by side with KaTeX 0.16.11 (all 4 delimiters). Correctness and Understandability 1–5 for each, preference A/tie/B, an optional note, and the rubric on the page.
  - Every click is appended to `data/eval/ratings.jsonl` (never overwritten; the last entry per item counts). `setup` refuses to run once ratings exist.
  - Smoke-tested (base vs base, then deleted): 55 items, no system names in the API, invalid values rejected.
- `generate.py` gained the set `calibration`. The base calibration proofs were generated (5, ~2 min, same settings and fingerprint as the baseline).

- **`experiment/analyze.py` written:** one command for all PROTOCOL results, writing `outputs/analysis/results.md` + `.json`.
  - **Student:** unblinded with the key; calibration excluded; the last entry per item counts.
    - H1: Wilcoxon on understandability differences.
    - H2: median correctness difference with a bootstrap 95% CI (10,000 resamples, seed 42), plus Wilcoxon.
    - H3: win/tie/loss and win rate = (wins + ties/2)/n with a bootstrap CI.
    - Per-subject table.
  - **Judge:** the two orders are combined (scores averaged; a preference that changes with the order → tie). Per set: means, CIs, exploratory Wilcoxon, follows-the-Lean counts.
    - Validation vs the student: Spearman ρ per scale over all 100 rated outputs, and Cohen's κ on preference (ft/tie/base). PASS if ρ ≥ 0.5 and κ ≥ 0.4.
    - Ablation: human vs herald_matched via their judge scores on the same proofs.
  - **Automatic:** render failures and limit hits per set; exact McNemar vs base.
  - Tested in a scratch copy with synthetic ratings and judge files (deleted afterwards): unblinding, corrected clicks, order-combining and validation all behave as intended. With only the baseline present, it reproduces the render-check numbers.
  - Win-rate definition (ties count half) and Wilcoxon zero handling (`zero_method="wilcox"`, zero differences dropped) were chosen here, because PROTOCOL didn't specify them. Mention both in the report.
- Still to do: a training-curve figure script (needs matplotlib) once `runs/` is downloaded.

- Student asked how long training would take on stronger GPUs. Rough estimates, scaled from the L4 (A100 ~2.5–3.5×, H100 ~5–7×):

  | | L4 | A100 | H100 |
  |---|---|---|---|
  | human / herald_matched | ~2 h | ~45 min | ~25 min |
  | both | ~14 h | ~4.5–5 h | ~2.5 h |
  | herald_large | ~13 h | ~4.5 h | ~2.5 h |

  - Colab's panel said premium GPUs need Google AI Ultra, so A100/H100 may be locked on pay-as-you-go; the student will check the runtime-type dialog.
  - If available: train `both` in a second notebook on the A100/H100 overnight. That would restore the original primary comparison (0 vs 4) with human / herald_matched as ablations, partly reverting Deviation 1, with the student's agreement.
  - If not: keep the current plan.
- Student asked what `both` / `herald_large` would cost on an H100.
  - Known: units cost $0.10; the student's L4 uses 2.73 units/h. In public March 2026 measurements an A100 used ~3× an L4's rate (5.4 vs 1.71 units/h); no measured H100 rate is published (mccormickml.com; flaviocopes.com).
  - Estimate: H100 ~13–17 units/h, so ~35–65 units (~$3.50–6.50) per big run (~2.5–4 h each); both runs together ~70–130 units.
  - With ~86 units left after human + herald_matched, `both` fits; `herald_large` as well probably needs another $9.99 pack. H100 access may need Google AI Ultra.
  - Advice: if available, run only `both` in a second notebook, read the real 使用率 rate and tok/s after ~10 steps, then decide.
- Colab's runtime list shows G4, A100, L4, T4, H100 (and TPUs), but the **H100 is greyed out** (locked).
  - Proposed instead: `both` on an **A100** in a second notebook (~4.5–5 h, est. ~40–45 units at ~8–9 units/h). Cell 2 there skips the unzip, because the project is already in Drive and in use by the L4 notebook.
  - Not the G4: fla kernels are less tested on that GPU.
  - **Pre-specified rule, proposed before any results:** if `both` has finished by the morning, the student rates base vs `both` (original primary, 0 vs 4); otherwise base vs `human` (Deviation 1). `herald_large` stays dropped. Waiting for the student's OK and for A100 availability.
- Student asked whether "4.5–5 h" covered one run or two. It covers one: `both` is a single model trained on Herald-large + human (15,885 pairs).
- Student asked whether to also train `herald_large` on a second A100. Recommended no:
  - The bottleneck is Mac generation (~2.5 h per model for eval_llm alone) plus Pro-limited judging. Generating `both`, `human` and `herald_matched` already fills the day, so `herald_large` would be trained but never evaluated.
  - Two A100s plus the L4 (~95–100 units) would exceed the ~95 units left.
  - Its validation-loss curve alone isn't worth the cost.
- Student asked about generating the fine-tuned outputs on Colab. Recommended against:
  1. PROTOCOL requires the same runtime as the base outputs (Mac, MPS). Colab outputs would need all base outputs regenerated there too (more units, plus a deviation).
  2. Sequential generation isn't faster there: the L4 took ~40 s/proof in the step-0 checks vs ~27–35 s on the Mac. Only batched generation would be faster, which means new code at midnight.
  3. Generation isn't the bottleneck. On the Mac, in order: `both` cal+eval_human (~30 min), `both` eval_llm (~2 h), `human` eval_human+eval_llm (~2.5 h), `herald_matched` (~2.5 h). The Pro-limited judge (~500+ calls per model) is the real limit.
  - Fallback: move test_blueprint generation to Colab, with base regenerated there, only if the Mac falls behind.
- Student got a Claude usage reset, and asked whether the judge can now cover all models, and whether to generate on Colab in parallel notebooks.
  - Judge: 3 models × (100 + 480 + 284) ≈ 2,600 calls. Pro capacity is unknown, though each call (~7k tokens) is far smaller than a conversation turn.
    - Realistic order: both/eval_human (100) and both/eval_llm (480) for certain; human and herald_matched on eval_llm partly; test_blueprint probably not.
    - The queue already follows this order. Measure the rate on the first batch. Claude keeps its own replies short while the judge runs, because the usage is shared.
  - Colab generation: not recommended. It would mainly speed up test_blueprint, which the judge likely can't reach. It needs base regenerated on Colab plus a new bundle with the eval data, and would exceed the units without another pack. The Mac covers what the judge can use (both for rating; all three eval_llm).
- Clarified: the A100 notebook trains only `both`, and herald_large isn't trained (no time to evaluate it; over budget). One training run can't be split across two notebooks. Training on different GPUs is fine: PROTOCOL's same-runtime rule is for generation; noted as a caveat.
- **`both` started on an A100** in a second notebook. The Colab usage rate now shows **12.32 units/h**, most likely the total (L4 2.73 + A100 ~9.6).
  - Estimate: A100 ~4.5–5 h ≈ 45–50 units; L4 remainder ≈ 8 units; total ≈ 55 of ~94 left.
  - **Idle-billing risk:** connected runtimes keep billing after training ends (herald_matched, both), wasting ~40 units.
  - Fix: queue `from google.colab import runtime; runtime.unassign()` as the last cell in both notebooks, so each disconnects itself after its training cell. Outputs are safe in Drive.
  - Add this to docs/COLAB.md.
- A100 notebook set up: NVIDIA A100-SXM4-40GB, the same 84 locked packages (torch 2.13.0+cu130, transformers 5.20.2, fla 0.6.1). `both` and the auto-disconnect cell queued.
- **`human` run, steps 1–50:**
  - tok/s 1284, 1271, 863, 784, 859, 811. Loss 1.21, 0.87, 0.96, 0.64, 0.75, 1.14. LR follows the cosine schedule.
  - The student asked whether the tok/s drop is GPU heat. No: the printed tok/s is a cumulative average that includes the validation passes at steps 14, 28 and 42 (~4–5 min each). Pure training speed ≈ 1,270 tok/s (steps 1–10).
  - The per-batch loss is noisy (batches of 16 differ in difficulty); the validation loss is the reliable curve.
- **`human` end of epoch 1:**
  - Validation: val/loss 0.6818 (human refs 0.7794, Herald refs 0.6710), perplexity 1.98, token accuracy 0.8156.
  - On the 16 fixed val proofs: render failure 1/16, mean output 230 tokens, limit hits 1/16 (base: median ~400 tokens, 10–26% limit hits on the eval sets).
  - Early sign that fine-tuning cuts rambling and length. The epoch-0 values are in `runs/human/log.jsonl` on Drive.
  - The HF_TOKEN warning (during `save_pretrained`) is harmless.
- State at this point:
  - Notebook 1 (L4): `human` in epoch 2, then `herald_matched`, then auto-disconnect.
  - Notebook 2 (A100): `both`, then auto-disconnect.
  - Optional step offered to the student: once `human` finishes, download `checkpoints/human/epoch2` from Drive, unzip it into the project, and run `generate.py --run human --adapter checkpoints/human/epoch2 --sets calibration eval_human eval_llm test_blueprint` overnight on the Mac (~5 h). This frees the Mac for `both` in the morning.
  - The student was told not to read `outputs/human/` (blinding).

### Presentation planning

- The student asked to start the presentation.
- **Found the course's oral presentation rubric** (`~/Downloads/COMP 395 Oral Presentation Rubric-1.pdf`, 40 pts):
  - Mathematical formalism 8 (core equations + loss, "using LaTeX/Beamer");
  - Data & tensor pipeline 6 (raw → tensor, batching, variable sizes);
  - Architecture & training 6 (structure, output representation, task type, initialization);
  - Experimental rigor 4 (≥2 conditions + rationale, reference TensorBoard/W&B/MLflow);
  - Individual mastery 6 (explain random code / figures);
  - Q&A 10 (clarity, precision, evidence, rationale).
- The spec itself says only that the oral check happens "during or after the final presentation".
- **Proposed 14-slide outline:**
  1. Title
  2. Problem
  3. Data
  4. Architecture
  5. Equations I (attention, GDN)
  6. Equations II (LoRA, initialization, loss, AdamW/schedule)
  7. Tensor pipeline
  8. Conditions & rationale (+ deviation)
  9. Evaluation design
  10. Baseline finding (rambling)
  11. Training curves
  12. Results (filled in)
  13. Limitations / future work
  14. Summary
  - Plus Q&A and code-walkthrough prep.
- No LaTeX on the Mac. Offered `brew install tectonic` (also for the report) or Overleaf. Asked about talk length, group size and format.
- Student asked what happens after an accidental disconnect mid-run.
  - Browser-only disconnect: the Colab VM often keeps running. If the cell is still spinning, don't restart it (two copies would corrupt the logs).
  - VM shut down: reconnect (same GPU), run Cells 1–2, then the same command with `--resume`, and re-queue the queued cells.
  - Worst-case loss: `both` ~15 min (saves every 100 steps plus epoch ends); human / herald_matched up to one epoch (~40 min), since 56 steps per epoch is fewer than `--save-every 100`.
- Student asked if reloading the page is OK when reconnecting is slow. Yes: reloading the tab doesn't stop the VM. Avoid "disconnect and delete runtime" and "restart runtime". If the cell is still spinning, leave it; progress can be checked in `runs/<model>/log.jsonl` on Drive.
- Student couldn't reconnect to an L4 and asked whether to train human / herald_matched on the A100. Recommended yes, in a **new** A100 notebook (the `both` notebook's cell is busy for hours).
  - First confirm the L4 session is gone (Runtime → Manage sessions) and check `checkpoints/human/` for epoch1/epoch2.
  - Then run `--condition human --resume` (should print "resuming after step 56"), queue herald_matched, then `runtime.unassign()`.
  - Cost: ~1 h of A100 (~10 units); ~19 units/h while both notebooks overlap.
  - Caveat: human epoch 1 on the L4 and epoch 2 on the A100. Same hyperparameters, data order and optimizer state (exact resume); only floating-point differences between GPU kernels.
- Reconnecting got a **T4** instead of an L4, which means the L4 VM was gone and the human run had stopped. Advised against training on the T4 (~6–8× slower, no native bf16, 16 GB). Switch this notebook's runtime type to an A100 and resume there. If no A100 is available, delete the T4 runtime (it still costs units) and decide between queuing after `both` and retrying for an L4.
- Student asked how many sessions pay-as-you-go allows at once. Google publishes no number (an anecdotal report says up to ~3 on paid accounts); 2 at once already worked here (L4 + A100). Recommended 2: `both`, plus human → herald_matched in sequence. Every connected session bills units even when idle, so end unused ones via Runtime → Manage sessions.
- Switching the second notebook to an A100 gave "too many active sessions". It looks like only one A100 is allowed at a time; L4 + A100 together worked before. The student is retrying for an L4.
  - Backup if no L4 within ~30–45 min: queue human --resume and herald_matched after `both` in the A100 notebook (about +1 h). The already-queued `runtime.unassign()` cell must be removed and re-added at the end.
  - If `both` finishes, it's the rated system, so human and herald_matched are only needed for the ablation.
- Student asked how to continue the interrupted run instead of starting over. Explained that re-running the same training cell **is** the resume: `--resume` loads `checkpoints/human/resume.pt` from Drive and skips finished steps.
  - On a new VM, run Cell 1 (mount) and Cell 2 (install) individually, not Run all. Skip the unzip and `rm` cells.
  - Expect "resuming after step 56" and then step 57/112.
- **`both` on the A100, first steps:** step 1/1986 `loss 0.6343, lr 3.39e-06, 147 tok/s`; step 10 `loss 0.5305, lr 3.39e-05, 1141 tok/s`.
  - 1,986 steps = 993 per epoch.
  - Step 1 includes the one-time Triton compilation (~28.9k tokens per step at 147 tok/s, so ~3 min). Steps 2–10 work out to **~4,500 training tok/s, ~3.5× the L4**.
  - New estimate: 57.4M training tokens / 4,500 ≈ 3.5 h, plus ~20 min of validation and generation checks, so **~4 h, ~40 units**. `both` should finish by morning, so the pre-specified rule makes it the rated system.
  - The student also stopped and deleted a re-run `--check` cell in the L4 notebook. It isn't needed: the check passed, and it writes only to `*_check`.
- **Progress check.**
  - `human` resumed properly after the disconnect (epoch 2, step 60/112, loss 0.7165); herald_matched next.
  - `both` steps 20–40: loss 0.487 → 0.451; cumulative tok/s 1847 → 2662. Excluding step 1, steps 11–40 ran at **~4,800 tok/s**.
- **Presentation:**
  - Talk length isn't stated in the rubric, the spec or the student's course files; planning ~10 min with skippable slides.
  - The student chose Beamer compiled locally: installed **tectonic 0.17.0** via Homebrew.
  - The 14-slide plan was restated, updated so `both` is the main fine-tuned model and human vs herald_matched the ablation, plus backup slides for Q&A.
- **Slides v1 built:** `presentation/slides.tex` → `presentation/slides.pdf` (Beamer, 16:9, built with `tectonic slides.tex`). 14 main slides + 3 backup.
  - Equations were checked against the installed `transformers` Qwen3.5 code:
    - GDN: $\alpha_t=\exp(-e^{A}\,\mathrm{softplus}(a_t+c))$, $\beta_t=\sigma(b_t)$, L2-normalized $q,k$, output RMSNorm gated by SiLU($z$);
    - gated attention: output $\odot\,\sigma(G)$, with the gate taken from `q_proj`;
    - MLP: SwiGLU;
    - pre-norm residual blocks.
  - Added the "delta rule = one gradient step on $\tfrac12\|Sk-v\|^2$" interpretation, which a math audience can follow.
  - **Blinding kept:** the deck shows only aggregate baseline numbers. The base-vs-fine-tuned example is a placeholder until the rating is done.
  - Yellow "TO FILL IN" boxes and ?? marks: the training-curve figure, epoch-0/2 val losses, the results table, the ablation and judge validation, and the headline result.
- Student wants a **thesis** answering the research question.
  - Advised: the final thesis must come after the ratings (the answer depends on them, and the Q&A rubric rewards evidence). Until then, slide 2 states the pre-registered hypothesis (H1–H3).
  - Drafted thesis versions for each likely outcome: yes on both / more readable but less correct / no detectable difference / mixed.
  - Part of it can be claimed now: the base model rambles (10–26% limit hits).
  - Asked for the student's own prediction (to record before the results) and whether to add the hypothesis line and thesis placeholders to slides 2 and 14.
- **Student's point (accepted):** the thesis should be stated *before* the results and stay fixed; the results then test it, and the conclusion gives a verdict (supported / partly / not supported). This is the pre-registration logic PROTOCOL already follows. My earlier "write the thesis after the results" was wrong.
  - Added slide 3, **"Thesis and predictions (stated before any results)"**. Draft thesis = H1–H3 plus the reason: the pairs teach (a) how Lean's tactics and names map to ordinary math, and (b) to write a complete proof instead of rambling.
  - Honest note for the talk: reason (b) was motivated by the baseline outputs. H1–H3 themselves were fixed before training.
  - The ablation (human vs LLM-written English) stays exploratory, with no direction predicted, as in PROTOCOL.
  - The results and summary slides now have a "Verdict on the thesis" line to fill in. Deck: 18 pages.
- **`both` at step 160/1986:**
  - Loss 0.63 → ~0.33–0.40 (noisy).
  - LR peaked at 2.00e-4 at step 60 (3% warmup = 60 steps); cosine decay visible from step 130.
  - Steps 100–160 took ~6.05 s/step (~4,800 tok/s); the cumulative figure of 3,975 is still converging.
  - Remaining ~1,826 steps ≈ 3.1 h, plus ~25 min of validation/generation.
  - Validation pauses at steps 248/496/744 and a longer one at the epoch end, step 993. The first resume save was at step 100.
- **`human` epoch 2:** steps 60→110 with loss 0.72 → 0.57; LR decayed to 3.7e-7 by step 110. Then the end-of-epoch 16-proof generation (the `causal_conv1d` fallback warning appears only in generation).
- Student proposed generating everything, baseline included, on Colab to be faster. **Recommended against; generation stays on the Mac:**
  1. Unbatched decoding is memory-bound: L4 ~40 s/proof vs the Mac's 27–35 s; the A100 is also on the slow `causal_conv1d` fallback. A real speed-up needs batched generation in `generate.py`: an untested change at 1 a.m., and risky with GDN padding.
  2. The same-runtime rule means all 432 base proofs would be regenerated on Colab (~4–5 h unbatched), which costs more than it saves, and is another protocol deviation.
  3. The bottleneck is the student's rating plus the Pro-limited judge, not generation. Rating needs only 55 `both` proofs on the Mac (~25 min).
  - Instead: use the idle Mac overnight. When the human adapter is ready, the Mac generates human `eval_llm` (ablation). When `both` is done, `both` calibration + eval_human first.
  - The student downloads `checkpoints/human/epoch2` from Drive as a zip.
- Student asked how long generation and evaluation take.
  - **Measured base on the Mac:** calibration 5 × 22 s; eval_human 50 × 26.8 s (0.37 h); eval_llm 240 × 35.2 s (2.35 h); test_blueprint 142 × 55.0 s (2.17 h). That's ~4.9 h per model.
  - Fine-tuned estimate: ~3–5 h per model (shorter outputs, plus the unmerged-LoRA overhead).
  - Judge: ~8–15 s per call, 2 orders. Per model vs base: eval_human 100 calls (~20 min), eval_llm 480 (~1.5 h), test_blueprint 284 (~1 h). The real limit is the Pro cap (unknown, shared with this conversation).
  - Student rating: 55 pairs, ~1.5–2 h.
  - Schedule:
    - overnight: human eval_llm, then herald_matched eval_llm on the Mac;
    - morning: download `both`; both cal+eval_human (~25 min); student rates while the Mac does both eval_llm and the judge runs both/eval_human, then both/eval_llm, then the ablation;
    - analyze.py.
  - Blueprint sets and the rest of the ablation are after the presentation (report due at end of day).
- **`human` finished** (48.9 min for the resumed part on the L4; peak GPU memory 12.3 GB). Adapter: `checkpoints/human/epoch2`.
  - Epoch 2: val/loss **0.7085** (epoch 1: 0.6818); human refs 0.7724 (0.7794); Herald refs 0.7014 (0.6710); perplexity 2.03; token accuracy 0.8113.
  - Generation check on the 16 fixed val proofs: render failures 1/16, **limit hits 3/16 (epoch 1: 1/16)**, **mean 524 tokens (epoch 1: 230)**.
  - **Interpretation: overfitting in epoch 2** (885 examples): training loss falls while val loss rises, mostly on Herald refs, and outputs get longer.
  - Per PROTOCOL the final-epoch adapter is still the one evaluated; switching to epoch 1 would tune on validation. Report it as a finding; `both` (18× the data) is the comparison.
  - Unclear whether the student's deleted cell was herald_matched (L4) or something in the `both` notebook; asked. Next: the student downloads `checkpoints/human/epoch2` and `runs/human` from Drive.
- **human adapter and logs downloaded** and copied to `checkpoints/human/epoch2` (r=16, α=32, base Qwen/Qwen3.5-2B) and `runs/human` (121 log rows, last step 112; 3 TensorBoard event files from the original run plus the resume).
  - **Mac generation started:** `caffeinate -i uv run python experiment/generate.py --run human --adapter checkpoints/human/epoch2 --sets calibration eval_human eval_llm`, log in `outputs/logs/gen_human.log`.
  - First proof: 206 tokens in 10.7 s; same prompt fingerprint 5b85ba407e11; adapter loads fine.
  - Order: calibration + eval_human first (the fallback rated set, in case `both` fails), then eval_llm (ablation). Estimate ~2–2.5 h in total.
- **The student asked to stop the generation**. Stopped; no generate.py process is left. Saved: human calibration 5/5, eval_human 2/50. Re-running the same command resumes from there.
- The student runs the human generation in their own Terminal to watch progress. Gave the exact commands; progress lines show only id/tokens/time, so watching is safe for blinding. Ctrl+C is safe (resumable). Reminded not to open `outputs/human/`.
- **`both` at step 580/1986:** loss ~0.27–0.35, still falling; LR 1.66e-4 (cosine). The val passes at 248/496 show as dips in the cumulative tok/s. 6.4 s/step including the checks since step 160, so done. The `both` training cell wasn't the deleted one; still need to confirm herald_matched is running on the L4.
- Student asked whether every model's outputs must exist before judging. No: `judge.py` judges each (system vs base, set) pair independently, only on ids present in both output files; missing pairs are skipped and reruns resume. So judging can overlap with generation. The real limit is the Pro cap, shared with this conversation, so judge while we aren't chatting. Offered to start human-vs-base judging overnight, which also measures calls per usage window.
- Student asked how `both` and herald_matched will be evaluated.
  - **`both`** (rated system): the student's blinded rating on eval_human (H1–H3); the judge on eval_human (validation: ρ, κ), then eval_llm and test_blueprint; automatic metrics.
  - **herald_matched:** LLM judge only, vs base on eval_llm. The ablation human vs herald_matched compares their judge scores per proof against the same base (exploratory Wilcoxon).
  - **`analyze.py` updated to the current plan:** `--system` now defaults to `both`; `--ablation` takes two systems (default `human herald_matched`); judge tables and automatic metrics cover every fine-tuned system. `--system human` is the fallback. Runs fine on the current data.
  - **`judge.py` QUEUE reordered:** both/eval_human → both/eval_llm → human/eval_llm → herald_matched/eval_llm → both/test_blueprint → … (the ablation before the blueprint set). The fingerprint is unchanged; the queue isn't part of it.
  - Blinding: an attempt to print `outputs/human` proof text into the conversation was blocked by the permission check. Correct: the student can see tool output. Don't print any generated text until the rating is done.
- Student asked to see the human model's eval_human outputs. **Advised waiting until after rating:**
  - eval_human holds the same 50 proofs the student will rate (content memory);
  - `human` and `both` likely share a style, so seeing it would let the student identify the fine-tuned output in A/B (unblinding by style).
  - Disclosed that an aggregate length number for human/eval_human appeared in an earlier tool output.
  - Offered: side-by-side examples after rating (for the slide example). If the student still wants to look now, it's their call and gets a protocol deviation entry.
- Student asked whether anything in the outputs is alarming enough to change the experiment. Ran a **blind-safe health check** (counts only, no text; scratchpad script) on calibration + eval_human:
  - base: 5/50 with a problem sign (5 limit hits; 1 Lean code instead of English);
  - human: 2/50 (2 limit hits, which never reached the "Proof" part);
  - 0 empty, 0 think tags, 0 Chinese, 0 loops, 0 template tokens for either; calibration clean for both.
  - **Verdict: nothing broken; no reason to change the experiment.** Changes are justified only by bugs, not by how outputs look (that would be tuning on test data).
  - Human eval_human is now complete (50/50) from the student's Terminal run.
- **status check** (asked "has anything gravely wrong occurred?"): nothing wrong.
  - The human generation process is alive and writing: cal 5/5, eval_human 50/50, eval_llm 9/240.
  - Speed: human 10.1 s/proof on eval_human, 18.3 on eval_llm (base: 26.8 / 35.2).
  - Health (counts only): human eval_llm 1/9 limit hit, no other flags. Base eval_llm: 30 limit hits, 9 looping, 3 Lean-code.
  - Mac: 33% memory free; the swap usage is high but left over from earlier runs.
  - Colab can't be checked from the Mac; asked the student to confirm `both` is progressing and herald_matched is running on the L4.
- **both Colab runs confirmed.**
  - **herald_matched** on the L4: step 1/112 after ~21 min of step-0 checks; loss **0.6774** (human's step 1: 1.2067). LLM-written Herald English is far more predictable, consistent with `both` starting at 0.63.
  - **`both`:** step 690/1986, loss 0.2461, LR 1.52e-4. The epoch-1 checks come at step 993.
  - Morning checklist given: download `checkpoints/{both,herald_matched}/epoch2` + `runs/{both,herald_matched}`, confirm no Colab sessions remain, then both cal+eval_human generation and the rating page.
- Student asked whether `both`'s low training loss (0.25) means overfitting rather than accuracy. Answer (good Q&A material):
  1. Overfitting = a train/val gap (val rising while train falls), not a low number.
  2. In epoch 1 every batch is unseen (step 690 < 993), so the epoch-1 training loss is effectively a held-out loss on the training distribution; overfitting can only appear in epoch 2.
  3. Most of the low value is the data: `both` started at 0.63 (human 1.21) because Herald's LLM-written step-by-step English is predictable from the Lean. 0.25 means p(correct token) ≈ e^-0.25 ≈ 0.78.
  - The real check is the epoch-1 vs epoch-2 val loss (`val/loss_human`, `val/loss_herald`).
  - Also: cross-entropy measures prediction of the reference text, not correctness or understandability, which is why the human/judge evaluation exists.
- **`human` run timeline** (from the TensorBoard wall times):
  - step-0 checks: 17.7 min;
  - epoch 1: 41.2 min, including the epoch-end val+gen;
  - steps 57–84 (14.7 min), then the **disconnect**: 15 min of training lost (no resume save inside the 56-step epoch) plus ~30 min of downtime;
  - after the resume: steps 57–112 took 32.5 min; final val+gen 15.5 min.
  - **Totals:** wall clock ~2 h 40 min; useful GPU time ~1 h 50 min (pure training ~75 min, checks ~35 min, setup); the disconnect cost ~45 min.
  - The TensorBoard purge removed the duplicated steps 57–84.
- Student asked whether to start evaluating the human outputs. **Recommended: start the LLM judge on human vs base, eval_llm, before sleeping.**
  - Reasons: it uses the overnight Pro window (resets every 5 h, so it should be fresh by morning for `both`); it measures calls per window; the ablation needs it anyway; it doesn't touch the student's blinding (they rate `both`).
  - Command in a second Terminal: a 10-round loop of `judge.py --pair base human --set eval_llm` with a 10-min sleep between rounds, to pick up proofs as generation finishes. Stops cleanly at the usage limit; resumable.
  - Don't open `outputs/judge/` (the reasons describe the proofs). Start it right before sleeping, since the chat shares the cap.
- Student asked whether to start *rating* base vs human on eval_human. **Advised no:**
  - The base outputs are identical in base-vs-human and base-vs-both on the same 50 proofs. Rating one comparison unblinds the other (the student would recognize the base text), so only one fine-tuned system can be student-rated.
  - The pre-set rule makes it `both` (on track to finish overnight).
  - Rating human tonight would be a post-hoc deviation and would rule out rating `both` blind; advised against.
  - The judge on human/eval_human isn't needed (validation uses `both`; the ablation uses eval_llm).
- **LLM judge started, human vs base on eval_llm**, at the student's request; it runs alongside the human generation.
  - Background loop: up to 14 rounds of `judge.py --pair base human --set eval_llm` with 10-min sleeps; it stops when generation has ended and 480 judgments exist. Log: `outputs/logs/judge_human.log`.
  - First call: 13 s, fingerprint 40e198770fb7, via the VS Code extension's claude binary (2.1.339). The first round has 160 to do (80 proofs generated so far).
  - It will also show how many calls fit in one Pro window.
- **judge progress:** 40 judgments, 0 failures, no usage limit yet; ~7 s/call (duration_ms), ~10 s of wall time. Generation at 104/240. Expected done in about an hour if the cap allows. Verdicts deliberately not shown to the student before rating (expectation bias).
- judge 124 calls, 0 failures, no limit; generation 137/240.
- **`both` epoch 1 (step 993):**
  - val/loss **0.3478**; herald refs 0.2973; human refs 0.8033; perplexity 1.416; token accuracy 0.8907;
  - gen (16 val proofs): render failures 1/16, limit hits 1/16, mean 538 tokens.
  - **Base (epoch 0, from runs/human):** val 0.6984 (human refs 1.1303, Herald 0.6505), accuracy 0.8173; gen render 2/16, limit 2/16, mean 634.
  - Reading: val loss halved, mostly on Herald-style refs (94% of the data). On human-written refs `both` (0.803) is close to human-only (0.779 / 0.772), so the Herald bulk didn't crowd out the human data.
  - Gen numbers are n=16 (noise). The overfitting check is the epoch-2 val loss.
  - For the slides: epoch-0/1/2 val-loss table for human and both.
- **herald_matched epoch 1:**
  - val/loss **0.4626**; human refs **1.2133** (worse than base 1.1303); Herald refs 0.3794; perplexity 1.588; accuracy 0.8671;
  - gen: render failures 1/16, limit hits 3/16, mean **790 tokens** (base 634, human 230).
  - **Reading (same size, 885 each):** each model learns its target author's style. Human-only improves on human refs (1.13 → 0.78) and is flat on Herald; Herald-matched improves on Herald (0.65 → 0.38) and gets worse on human refs.
  - Overall val loss favours Herald-style models because val is 83% Herald (483/582), so val loss measures resemblance to the reference style, not quality. A key argument for human/judge evaluation, and good material for the talk.
- **`both` epoch 2 started:** steps 1000–1070, train loss ~0.20–0.27 (down from ~0.27–0.35, as expected on a second pass with a lower LR); LR passed half its peak near step 1020; done.
- **Human generation finished.** Generation time: calibration 0.8 min (9.0 s/proof), eval_human 8.4 min (10.1 s), eval_llm 69.5 min (17.4 s); **total 78.7 min for 295 proofs**, vs 2.75 h for the base model on the same sets (~2× faster thanks to shorter outputs).
  - Morning estimate for `both`: ~10 min for cal+eval_human, ~70 min for eval_llm.
  - Judge at 309/480, 0 failures, no usage limit hit yet.
- **Judge finished human vs base on eval_llm** (loop ended "ALL DONE"):
  - 480 unique (proof, order) judgments over 240 proofs; 0 failures; **no usage limit hit** in ~80 min of continuous Opus calls; fingerprint 40e198770fb7 throughout.
  - **Check:** `models_used` lists claude-haiku-5-5 as well as opus on 479/480 rows. Reproduced with a tiny test: with `--json-schema`, the CLI makes a small Haiku side call (~1,180 tokens in, 16 out), while **Opus writes the answer** (here 78 output tokens). So the verdicts are Opus's; Haiku is CLI overhead. Mention in the report.
  - `judge.py` now also saves the per-model token counts (`model_usage`) as evidence. The fingerprint is unchanged.
  - Results not shown to the student until after rating.
- Gave the steps for when herald_matched finishes: paste the epoch-2 line; confirm the L4 notebook is off; download `checkpoints/herald_matched/epoch2` + `runs/herald_matched`; Claude places the files; then one Terminal command runs generation (eval_llm) followed by the judge (base vs herald_matched), ~1.5–2 h. If done in the morning, `both` comes first.
- **herald_matched finished** (104.8 min on the L4, no disconnect; peak GPU memory 10.5 GB). Adapter: `checkpoints/herald_matched/epoch2`.
  - Epoch 2: val/loss **0.4652** (epoch 1: 0.4626); human refs **1.2736** (1.2133); Herald refs 0.3755 (0.3794); perplexity 1.592; accuracy 0.8686.
  - Gen: render failures 0/16, limit hits 2/16, mean 790 tokens.
  - Reading: almost no overall overfitting (val flat; Herald refs still improving), but it drifts further from human-written style. Compare human (same size), which overfit (0.682 → 0.709).
  - Hypothesis (untested): Herald's uniform, predictable English leaves less to memorize.
- **herald_matched files installed:** `checkpoints/herald_matched/epoch2` (from Downloads/epoch2-2; its hash differs from the human adapter) and `runs/herald_matched` (config condition herald_matched; 121 rows; last val 0.4652).
  - The student runs in Terminal: `generate.py --run herald_matched --adapter checkpoints/herald_matched/epoch2 --sets eval_llm && judge.py --pair base herald_matched --set eval_llm` (~3 h,).
  - When `both` is downloaded, pause this (Ctrl+C; resumable) so `both` cal+eval_human goes first.
- **`both` at step 1580/1986:** epoch-2 train loss flat at ~0.20–0.29; LR 2.12e-5; 6.2 s/step since step 1070. Val dips at 1250 and 1490 as expected.
- Student asked why only `both` is rated:
  1. the base text is identical across comparisons, so only one fine-tuned system can be rated blind;
  2. 0 vs 4 is PROTOCOL's primary comparison, while the data ablation is exploratory and judge-only;
  3. time, plus the rule fixed in advance.
  - A three-way blinded design (base/human/both) was possible only if planned before the freeze.
- Confirmed that the herald_matched generation running is the student's own Terminal process (one copy); Claude started nothing. Its command covers eval_llm only, which is all herald_matched needs.
- **judge started for herald_matched vs base on eval_llm**, at the student's request, as a background loop (up to 20 rounds, 10-min sleeps; stops when generation has ended and 480 judgments exist). Log: `outputs/logs/judge_herald_matched.log`. First call OK (8 s); 99 proofs already generated.
  - Asked the student to Ctrl+C their chained `generate && judge` command and rerun generation only, so two judges don't run at once.
  - If duplicates happen anyway, `analyze.judge_table` keeps one row per (id, order): only wasted calls.
- Student asked how to resume `both` without erasing progress (apparently interrupted after ~step 1580). Gave the `--resume` steps: same A100 notebook; Cells 1–2 only if the VM was reset; expect "resuming after step 1500/1600" (saves every 100 steps); re-queue the unassign cell; never run the `rm` or unzip cells. At most ~99 steps (~10 min) are redone; the logs are trimmed to the save point.
  - Student asked whether it can go in a new cell: yes. The command matters, not the cell; first make sure the old cell has stopped and the runtime is an A100.
- **Claude's herald_matched judge loop ended.** herald_matched generation is complete (240/240).
  - Judge file: 484 rows, 464 unique (id, order), 232/240 proofs; 0 errors in the log.
  - The 20 duplicates came from the student's chained `generate && judge` command: it wasn't Ctrl+C'd, so its judge started and ran alongside Claude's loop for a while. That process is now the only judge running, and it fills the last 8 proofs.
  - Duplicates cost only calls; `analyze.judge_table` keeps one row per (id, order).
- **herald_matched vs base judge complete:** 500 rows, 480 unique (id, order), 240/240 proofs.
- **`both` training finished** (A100; resumed once after an interruption around step 1580). The student downloaded it.
  - Check: log.jsonl has all 1986 train steps, each once, so the resume trimmed correctly.
  - Hashes: epoch2 adapter sha1 fe5cd0e7…, epoch1 26bc5048…
  - Installed `checkpoints/both/{epoch1,epoch2}` and `runs/both` (4 event files, log.jsonl, samples.jsonl). resume.pt left in Downloads (not needed).
  - Val curve: step 0: 0.6983; step 248: 0.3926; 496: 0.3731; 744: 0.3581; 993 (epoch 1): 0.3478; 1240: 0.3480; 1488: 0.3428; 1736: 0.3400; **1986 (epoch 2): 0.3393**.
  - Epoch 2: human refs **0.7876**; Herald refs 0.2896; perplexity 1.404; accuracy 0.8943; gen render 1/16, limit 1/16, mean 460 tokens.
  - Reading: no overfitting (val still falling a little in epoch 2), unlike human-only (0.682 → 0.709). On human refs, both (0.788) ≈ human-only (0.772).
- Gave the student one Terminal command: `generate.py --run both --adapter checkpoints/both/epoch2 --sets calibration eval_human eval_llm`.
  - Sets run in that order, so the rating can be set up after eval_human (~10 min) while eval_llm continues (~70 min).
- `both` generation running (calibration done; eval_human ~20 s/proof, ETA ~17 min). Student asked again whether the herald_matched judge was done: yes, 480/480.
- **Student saw a "usage limit reached" message while asleep, after the judges had finished.** Checked:
  - The judge never hit the limit: no limit or failure lines in any judge log, both files complete, last judgment.
  - The ~10-min timestamp gaps are the loop's planned sleeps while waiting for generation.
  - Most likely this Claude Code session hit the shared Pro allowance: it woke on the loop-finished notification, after ~960 overnight Opus judge calls.
  - No data lost.
  - Risk for today: `both` judging needs ~580 calls. judge.py stops cleanly at the limit and resumes; eval_human is judged first.
- Student pasted the final `both` Colab output: the resumed segment took 25.8 min (peak GPU 9.9 GB), and the epoch-2 metrics match the installed log exactly.
  - The rising tok/s after resume (867 → 3056) is the running average recovering from the slow first steps (load/compile), not a real speed change.
- **health check across all outputs** (blind-safe: counts only, `scratchpad/health_check.py`, now taking system names as arguments).
  - No pipeline problems: no duplicates, no template tokens, no think tags, no Chinese.
  - eval_llm limit hits: base 30, human 20, herald_matched 19.
  - Runaway loops (8+ repeats and limit hit): base 0, human 5, herald_matched 13.
  - herald_matched has 37 repeated-line outputs, 19 of them ending normally (likely Herald's step-by-step style).
  - human eval_llm: 3 near-empty outputs (13–15 words).
  - Reading: model weaknesses, not bugs; judged as-is per PROTOCOL. Possible talk point: small or single-style data trades fewer limit hits for new failure modes (loops, near-empty answers).
  - The per-system breakdown for **both/base eval_human (the rated set)** was computed but **withheld from the student until after rating**, so loop or limit cues can't unblind pairs. Reveal it after rating.
- **rating set up for base vs `both`** (the rated system, per the rule fixed in advance). `both` calibration (5) and eval_human (50) are complete.
  - `rate.py setup --system both` wrote `data/eval/rating_items.json` (55 pairs: 5 calibration + 50 eval) and `rating_key.json` (seed 42). No ratings existed before.
  - Gave the student the command for the rating page, to run in a second Terminal window, since generation of `both` eval_llm is running in the first.
  - Judge for `both` not started yet: waiting for the student's go-ahead.
  - The student asked whether the judge can follow generation automatically: yes, as a background loop with ~3-min sleeps, eval_human first.
- **PROTOCOL Deviation 2 (agreed by the student).** The student asked whether correctness for the 50 pairs could be rated by the LLM, with understandability only by hand.
  - Claude laid out the trade-offs:
    - time: ~1–1.5 h instead of 3+ h;
    - H2 would become judge-only;
    - judge correctness can't be validated, so by PROTOCOL's own rule it's exploratory;
    - LLM judges can be lenient on proof correctness.
  - Claude recommended a middle path: hand-rate correctness on the first 15 shuffled pairs.
  - **The student chose "LLM only".**
  - Done:
    - `rate.py`: correctness scales removed from the page; required fields = understandability A/B + preference; the server still accepts correctness values, so the old rows stay valid.
    - `analyze.py`: `STUDENT_SCALES = ["understandability"]` for the student's ratings and the validation; the judge still scores both scales; the validation line notes that correctness can't be validated. Tested on fake data, and the served page checked on a test port. Backup: `scratchpad/analyze_before_dev2.py`.
    - PROTOCOL: Deviation 2, plus an update under Deviation 1 recording that `both` is rated.
  - The student had saved 6 rows, all for calibration-01 (practice, not analyzed). They stay in the append-only file.
  - The student must restart the rating page (Ctrl+C, then rerun) to get the new version.
  - The student asked whether the other judge runs rate understandability (yes: every run scores correctness, understandability, preference and follows-Lean), and whether it makes sense that only the 50 base-vs-`both` pairs are hand-rated.
    - Answer: the hand ratings are both the H1 test and the judge's validation, which extends the human standard to the ~1,000 other judged outputs.
    - Caveat: the validation is on `both` outputs, and carrying it over to human / herald_matched is an assumption.
- **judge started for `both` vs base** (the student said "start").
  - Background loop `scratchpad/judge_both_loop.sh`: runs the default QUEUE (both/eval_human, 100 judgments, then both/eval_llm as it's generated; finished comparisons skipped) every 3 min until generation ends; stops at once on the usage limit.
  - Log: `outputs/logs/judge_both.log`. First 2 judgments OK, 0 errors.
- **"Can't judge this pair (skip)" button added** to the rating page, at the student's request.
  - Claude drew the line: skip only when the math can't be assessed; a hard-to-follow proof gets understandability 1, since skipping those would drop failures and bias H1 upward.
  - The skip saves `skip: true` (append-only; undo saves `skip: false`). `analyze.py` excludes skipped pairs and reports `n_skipped`.
  - Tested on throwaway copies (save, undo, bad value rejected, excluded from analysis); the real ratings file was untouched.
  - Recorded as a bullet in PROTOCOL Deviation 2. Backups: `scratchpad/rate_before_skip.py`, `analyze_before_skip.py`.
- **all judging done.** The `both` loop ended "ALL DONE" (13 rounds), with no usage limit hit.
  - both vs base: eval_human 100/100 (50 proofs), eval_llm 480/480 (240 proofs); 0 errors.
  - `both` eval_llm generation also finished (240/240).
  - Every planned judge comparison except test_blueprint is complete: human, herald_matched and both vs base on eval_llm, and both vs base on eval_human.
  - The only thing left before `analyze.py`: the student's ratings.
- **the student finished rating** (50 eval pairs: 39 rated, 11 skipped as "can't judge": complex analysis 4, topology 3, linear algebra 2, real analysis 1, algebra 1; notes on 16 pairs).
- **`analyze.py` run** (fixed a bug: the `"ablation"` key in results was used for both the system list and the results; the list is now `ablation_systems`). Output: `outputs/analysis/results.{md,json}`. **Unblinded results:**
  - **H1, student understandability (n = 39): base 4.54 vs both 3.85; mean diff −0.69 [−1.13, −0.26]; Wilcoxon p = 0.0047. Reversed: base is more understandable.** Lower in every subject (real analysis 4.67 → 3.56, topology 4.86 → 3.57).
  - **H3, student preference: both 4 / tie 12 / base 23; win rate 0.26 [0.15, 0.36].**
  - H2, judge correctness on eval_human: base 1.71 → both 2.32 (+0.61 [0.23, 0.98], p = 0.003); eval_llm: 1.36 → 2.12.
  - Judge understandability on eval_human: 2.57 → 2.55 (no change); eval_llm: 2.13 → 2.41.
  - Judge preference: eval_human both 31 / 4 / 15; eval_llm 174 / 21 / 45.
  - "Follows the Lean: yes": base 6 → both 53 (of 100) on eval_human; 18 → 218 (of 480) on eval_llm.
  - **Judge validation FAIL:** ρ understandability 0.41 (< 0.5), κ preference 0.12 (< 0.4), so judge results are exploratory only, per PROTOCOL.
  - Ablation (judge, eval_llm): human-only is worse than base (correctness 1.55 → 1.29, understandability 2.22 → 1.89; win rate 0.30); herald_matched beats base on correctness (+0.27, win rate 0.65); herald_matched > human on both scales (p < 0.001).
  - Automatic: render failures eval_llm base 6.7%, both 2.9% (McNemar p = 0.093), human 5.4%, herald_matched 4.2%. Limit hits base 30, both 9, human 20, herald_matched 19. Median tokens base 494, both 654, human 158.
  - **Claude's reading:** fine-tuning (both is ~94% Herald) taught step-by-step Lean tracking (follows-Lean yes: 6 → 53). The judge rewards this as correctness and faithfulness; the student, rating readability, prefers base's freer textbook style, and both is also longer (642 vs 410 tokens). The judge's understandability scale is far harsher than the student's (≈2.5 vs ≈4.5): it measures something different.
  - Suggested verdict: H1 not supported, reversed. **The final wording is the student's.**
- **figures, slides and speaker notes** (the student: "start what you have to do", plus presentation notes).
  - `experiment/plot_curves.py` (new) → `outputs/analysis/val_curves.{png,pdf}` and `train_curves.{png,pdf}`.
    - Two panels (overall val loss; val loss on human-written refs), epoch on the x-axis so the 1986- and 112-step runs share a scale.
    - Fixed categorical colours (blue both / orange human / aqua herald_matched); legend below; end-value labels de-overlapped.
  - **matplotlib 3.11.2 added** to `pyproject.toml` / `uv.lock` (`uv add`); torch 2.13.0 and transformers 5.20.2 unchanged. Backup of the old files in the scratchpad.
  - `presentation/slides.tex` filled in, 21 pages, builds cleanly:
    - training-curves slide with the figure;
    - results slide (H1/H3 student, H2 judge, automatic) and verdict block "not supported (the reverse)";
    - **new slide "Why? The judge and the student see different things"** (judge tables, follows-Lean 6% → 53%, validation FAIL, interpretation);
    - **new ablation slide** (Δ correctness / Δ understandability / win rate / median tokens / limit hits);
    - Deviation 2 on the evaluation-design and conditions slides;
    - limitations and future work rewritten; summary with the verdict;
    - backup training-loss slide.
    - Verdict wording is Claude's draft; the student should confirm it or reword it.
  - `presentation/speaker_notes.md` (new): per-slide script with timings (~13 min, ⏩ marks slides to shorten), the numbers to say, Q&A answers (stats, training, architecture), and a code map for `train.py` functions.
  - Not done: a concrete example output slide (the student hasn't said yet whether Claude may use their 16 notes to pick one).
- **`docs/FINETUNING_RATIONALE.md` (new)**, at the student's request: a study guide for the oral.
  - Covers why each part of the recipe fits the project: model choice, task framing, same prompt at training and test time, tokenization and masking and padding and batching, answer-only cross-entropy (as MLE/KL), LoRA (memory, low-rank hypothesis, init $B = 0$, $\alpha/r$, rank, all 186 layers incl. GDN, dropout), AdamW (bias correction, weight decay 0, clipping), warmup + cosine, bf16, checkpointing, LM head at answer positions, epochs and the fixed final adapter, the data mixture, greedy decoding.
  - Section 13 ties the theory to the result: MLE imitates the targets; 94% Herald targets → Lean-following outputs; there is no "understandable" term in the objective. Future work: better targets, DPO on the student's preferences, Herald-large.
  - Ends with a quick-fire Q&A.
  - All numbers checked against `train.py` and the logs: AdamW defaults (0.9, 0.999, 1e-8), weight decay 0, clip 1.0, warmup 59/1986 and 3/112, LR 6.5e-9 at step 1980.
  - **For the talk:** RESEARCH_NOTES flagged the "style conflict" risk (Herald pulling outputs toward the Lean's route and lowering understandability) *before* training.
- **`docs/DL_ARCHITECTURES_GUIDE.md` (new)**, at the student's request: a study guide to standard DL architectures, for interview- and exam-style questions.
  - Parts:
    0. foundations: MLP, backprop, vanishing gradients, activations, normalization, regularization, embeddings/tokenization;
    1. CNNs;
    2. RNN/LSTM/GRU/seq2seq;
    3. attention;
    4. the Transformer and its 3 families;
    5. BERT, GPT/LLMs (scaling, SFT, RLHF, DPO), T5, ViT, CLIP, VLMs;
    6. VAE, GAN, diffusion, flows;
    7. GNNs;
    8. linear attention / SSMs / Gated DeltaNet / hybrids, MoE;
    9. comparison tables and a timeline;
    10. a 38-question bank with short answers.
  - Each architecture: what it was built for, the core idea with its equation, inductive bias, weaknesses, what replaced it.
  - ★ marks links to our project (Qwen = decoder-only hybrid; our SFT = step 2 of the LLM pipeline; DPO on the student's preferences as future work).
- **unblinded viewer** for the student (now that rating is done): `experiment/view_outputs.py` → `outputs/analysis/pairs_both.html`.
  - Per pair: Lean, human reference, base and both outputs with KaTeX rendering, the student's unblinded ratings, preference and note, and the judge's scores.
  - Filters (notes / preferred base / FT / ties / skipped) and a sort by understandability gap.
  - Sanity check: 50 rows, 11 skipped, preferences 23/4/12, matching `analyze.py`.
- Student asked what Herald is (whether it's a Mathlib library). Explained:
  - a dataset built *from* Mathlib (Gao et al., ICLR 2025), with LLM-written English for each proof, step by step from the Lean and its proof states;
  - built mainly for autoformalization (English → Lean); we use it in reverse;
  - Lean v4.11.
  - Gave a one-sentence version for the talk.
- Student said they didn't understand the core-equations slide. Explained slide I step by step:
  - attention: q/k/v, scores, mask, softmax, weighted average, √d, gate, T² cost;
  - Gated DeltaNet: memory matrix as a key→value store, why pure adding clutters, delta rule as "replace" (verified $S_t k_t = (1-\beta)$ old $+ \beta$ new), the gradient-step view, α forgetting, why α, β ∈ (0,1), why 18 GDN + 6 attention;
  - gave a 60-second script. Offered slide II.
- Student said they didn't understand the tensor-pipeline slide after the prompt. Explained it with a toy 8-token example:
  - tokenize → ids; labels −100 on the prompt (end token kept);
  - right padding to a (2, T) rectangle; pads get label −100 and mask 0; why right padding is safe;
  - 2 × 8 accumulation;
  - shapes (B,T) → (B,T,2048) → 24 layers → shift by one → keep answer positions → LM head (N_ans, 248320) → cross-entropy (and the 9 GB reason);
  - backward only to LoRA; gradient checkpointing.
  - Gave a 60-second script and mapped the steps to `encode()`, `collate()` and `answer_loss_sum()`.
- Student said they didn't understand Core equations II. Explained:
  - LoRA: frozen W0 + rank-16 BA; parameter count example; B = 0 / A random; α/r = 2;
  - loss as −log p of the correct token (with a table of values; val 0.34 ≈ geometric-mean p 0.71);
  - AdamW: momentum, per-parameter scaling, bias correction with a worked s = 1 example, weight decay 0, clipping;
  - warmup + cosine, with an ASCII plot and the endpoint check.
  - Gave a 60-second script and the code locations.
- Speaker notes, sections 6–8 (Core equations I, II, tensor pipeline): replaced the bullets with the 60-second "Say:" scripts, at the student's request. Each section now also has a short "If asked:" line of key numbers.
- Answered the student's questions on SwiGLU pronunciation, hidden size, "186 linear layers", "same ids" and what a batch is, plus a per-variable glossary of slides 6–8.
  - Then, at their request, added "Symbols" lists to speaker notes sections 5–8: every variable, hidden size, SwiGLU, the 186-matrix count, the labels-copy example, batch terms, and a "same letter, different meaning" list (α, β, A, B, v, T, s/t).
  - Re-sent the notes to the student's phone (SendUserFile).
- **two example-output backup slides** (pages 18–19, after the summary), at the student's request.
  - Chosen as the shortest rated pairs with a clear base preference: herald:31355 (topology, `continuousAt_const_cpow`, base 5 / FT 4) and herald:2248 (algebra, `isCyclic_of_card_dvd_prime`, base 5 / FT 4).
  - Full outputs shown verbatim, typeset as LaTeX. Sentences narrating Lean tactics are in orange ("we apply a single extensionality lemma", "subsingleton", "finite type"), with the Lean tactic names beneath.
  - Noted honestly that base 2248 is not flawless (mixes α and G; Case 2 is muddled).
  - Deck now 23 pages; re-sent to the student's phone.
- Speaker notes reformatted at the student's request ("60-second script should be changed, or the formatting modified"):
  - the slide 6–8 scripts are now numbered one-sentence lines with key words in bold, instead of blockquote paragraphs;
  - all LaTeX was replaced by plain Unicode math (0 `$` left), so the notes read cleanly on a phone;
  - the content is unchanged. Re-sent to the phone.
- Answered (no edits): "Is Adam the optimizer?" (AdamW, decoupled weight decay set to 0); "Is the analysis deep enough?" (critique: H1 solid, the causal story weakly evidenced; proposed per-pair checks); "Have similar projects been done?" (Hattori et al. INLG 2025 is the same task via prompting; Herald / TheoremLlama informalize for data; our recipe is standard LoRA SFT; the blinded human evaluation and the who-wrote-the-English ablation are less common).
- **report written** (`report/report.tex` → `report/report.pdf`, IEEEtran conference, ~4.5 pages incl. references; build `cd report && tectonic report.tex`). Sections: Intro, Related Work (Herald, TheoremLlama, Hattori, LoRA, LoRA Without Regret, Gated DeltaNet, MT-Bench judge), Methods (data, model equations, LoRA/loss/pipeline/optimizer, conditions, evaluation, deviations), Results (curves figure, main table, judge + validation, ablation table, post-hoc), Discussion, Conclusion, Reproducibility and AI use.
  - **New post-hoc analysis** (`experiment/posthoc.py`, labelled "not pre-registered" in the report):
    - Lean-mechanics vocabulary ("the goal", "tactic", "rewrite", "subsingleton", "finite type", …): in 64% of Herald references vs 2% of human references; outputs: base 8%, both 50% (eval_human, paired Wilcoxon p = 9e-5); eval_llm: both 51%, herald_matched 48%, human-only 2%. A judge-free confirmation that each model takes on its training source's vocabulary.
    - Per pair (n = 39), the student's understandability difference correlates with the **length difference** (Spearman ρ = −0.56, p < 0.001), but **not** with the judge's follows-Lean difference (ρ = 0.07), the Lean-vocabulary difference (ρ = −0.24, p = 0.15) or the judge's correctness difference (ρ = 0.22). FT longer in 28/39 pairs (mean diff −1.04); not longer in 11 (+0.18).
    - Student notes: circular proofs noted 4× for each system; visible LaTeX errors 6× FT vs 2× base (opposite of the automatic render check: LaTeX that compiles can still display wrong math).
  - **Consequence for the story:** the report says fine-tuning imitated the targets' style (longer, Lean-narrating), and that *length/verbosity* is the strongest per-pair predictor of the drop, not Lean-following as such. That is softer than the slides' "taught to follow the Lean, not to explain". The slides were not changed.
- **repo cleaned for GitHub submission** (student's request).
  - Deleted: all `__pycache__/`, `dist/` (Colab zip, re-creatable with `experiment/colab_bundle.sh`), `requirements.txt` (pre-uv, superseded by `pyproject.toml` + `uv.lock`).
  - `get_herald.sh` rewritten for uv: downloads Herald, then rebuilds the splits.
  - `.gitignore`: also ignores `data/processed/train.jsonl` (142 MB, over GitHub's 100 MB limit) and LaTeX leftovers. It already ignored `herald.jsonl`, `repos/`, `checkpoints/` and `dist/`.
  - **Checked:** `build_splits.py` run from `data/raw` into a scratch folder gives byte-identical train/val/eval/test files, so leaving train.jsonl out loses nothing. Alternative if wanted: commit `train.jsonl.gz` (29 MB).
  - Would-be commit: 133 files, 25 MB, largest 2 MB; no secrets found. Both test suites pass.
  - Kept: the student's screening/rating files and backups, the pre-cleaning pool copies, `outputs/` (incl. judge verdicts and logs), `runs/` (TensorBoard logs, a course requirement), slides, report, docs.
- **PROJECT_LOG.md and HANDOFF.md kept out of the submission** (student: "I'd rather keep it out"). Both are git-ignored and stay on the Mac as working notes. Code comments in `train.py`, `latex.py` and `select_eval.py`, and PROTOCOL.md's header, now point to PROTOCOL.md or docs/ instead. CLAUDE.md (still committed) mentions both files.
- **README rewritten** for submission:
  - summary, results table and curve figure;
  - two Mermaid architecture diagrams (pipeline, model);
  - setup in 3 commands (clone, `uv sync`, `analyze.py`);
  - a full re-run section, codebase map and hyperparameters;
  - AI usage log (what Claude did vs what the student did), data licenses.
  - **Checked on a clean copy of only the committed files:** `analyze.py` reproduces `results.md` exactly. `posthoc.py` now skips the one line that needs the git-ignored `train.jsonl`, instead of crashing.
- **transcripts/ created** (student's request):
  - `claude_code_session.md`: the Claude Code session exported to Markdown. Student and Claude messages in order; tool calls as one-line summaries; no tool outputs, internal reasoning, timestamps or email. Compaction summaries are marked, not reproduced.
  - `PROJECT_LOG.md`: a copy of this log with **dates and clock times removed** (student's request). Headings undated, the decision register's Date column dropped, and time-dependent sentences reworded (e.g. the `human` run timeline as durations).
  - The root log and HANDOFF stay git-ignored (anchored as `/PROJECT_LOG.md` so the copy in transcripts/ is included).
  - Renamed the two dated backup files to `data/eval/pre_cleaning/` and `prompts/examples_student_draft.md`; nothing in the code referred to them.
- **Git:** local repo initialized on `main` and the submission committed (134 files, ~24 MB).
  - The final project has no GitHub Classroom repo (the student confirmed), so it was pushed to a new **private** repo under the student's account: `https://github.com/kensuzukisox/lean2nl`. The student shares it with the instructor (collaborator or public). The README's clone command now uses this URL.
- **Blinding slip (minor):** Claude's log-tail command showed per-proof judge preference lines for herald_matched vs base (the ablation, not the rated comparison) in a tool result. Disclosed; asked the student not to expand it. Future checks print counts only.

---

## Decision register

| Decision | Why | Alternatives considered |
|---|---|---|
| Base model **Qwen3.5-2B, thinking off** | Small enough for Colab/Mac; the training targets have no reasoning traces | Qwen3.5-4B if 2B is too weak; Qwen3-1.7B/4B if tooling lacks support |
| **LoRA**, 1 epoch, a 10–20k Herald subset + all human pairs | Cheap; the full Herald set isn't needed | Full fine-tuning (too expensive) |
| Ablation: Herald-only vs human-only vs both (LLM judge only) | Shows which data source helps | n/a |
| Compute: Colab pay-as-you-go (L4, ~$10); Kaggle as backup; Mac (MLX) for small runs | Budget | School cluster |
| Human-written test sets (blueprint, gold) in addition to Herald test | Testing only on Herald would reward imitating its LLM writing style | Herald-only testing |
| Herald split by namespace; blueprints split by project; gold is test-only | Prevent near-identical lemmas on both sides of the split | Random split |
| Eval proofs limited to 5–40 proof lines | 1–4 line proofs give the model nothing to explain; very long ones are impractical to rate | n/a |
| Near-duplicate threshold **0.4** | Read example pairs: ≥0.4 were mirror lemmas, 0.3–0.4 were genuinely different | 0.3 (removes related-but-different proofs), 0.5 (misses mirror lemmas) |
| Remove near-duplicates of **every** eval/test proof, not only the human set | Cleaner, and costs little data (~166 records) | Only the human set |
| Screening criterion: "can I reliably evaluate proofs of this?" | Measures whether the human ratings can be trusted | "first-semester level" |
| **Competition excluded from human judgement** → LLM-judged only | Themes hard to gauge; judging too slow | Easier contest sources; cleaning up the display |
| Human set = **5 subjects × 10 = 50** | Competition dropped; kept subjects balanced | Unbalanced 60 using what round 1 approved |
| Round-2 screening narrowed algebra/linear algebra | Round 1 approved only 8 and 3; narrowing matches what the student can judge | Screening ~90 more unnarrowed linear algebra rows |
| **Few-shot prompt** (style guide + 3 examples) for base and fine-tuned | A zero-shot base model doesn't know the target format, so fine-tuning could "win" on format alone | Zero-shot for both |
| **Primary outcome = Understandability** (1–5, Wilcoxon signed-rank, n = 50) | It's the project's goal; a 1–5 scale carries more information than A/B | Preference (A/B/tie) as primary |
| Base and fine-tuned generated with the same runtime and precision | Otherwise quantization/runtime differences could explain part of the gap | Baseline on the Mac (4-bit MLX) and fine-tuned on Colab (bf16) |
| Drop Lean 3 records (unit-fractions) and garbled Herald records; strip `blueprint_comment` blocks | Data bugs: the project translates Lean 4, and garbled inputs would test the collector, not the model | Keep them and flag in meta |
| Replace the 2 garbled LLM-pool proofs by skipping them in the same seeded order | Minimal change; everything else stays as drawn | Redraw the whole pool (changes ~all 200) |
| Strip comments from the Lean input (train and eval) | The model should translate code, not English hints in comments; competition data was already comment-free | Keep comments as part of "real" Lean |
| Few-shot examples from approved-but-undrawn statements, one each in algebra / real analysis / topology, excluded from training | Statements the student can judge; not near any test proof (≤0.08) | Examples from the training set or the test set |
| Experimental conditions = training-data comparison (5 conditions incl. size-matched Herald-940) | Answers a real question (does human vs AI-written English teach better?); the size match removes the "less data" explanation; architecture variants aren't required | LoRA rank or target-module variants; architecture variants |
| LoRA on all linear layers, incl. Gated DeltaNet projections | The standard list leaves 18 of 24 token-mixing layers untrained; "LoRA Without Regret" finds all-layer LoRA best | Standard q/k/v/o + MLP list |
| 2 simple few-shot examples (algebra: order = \|G\| ⇒ cyclic; analysis: x+1 < eˣ), English written by the student | Avoid AI-written examples steering every output and self-preference by a Claude judge; the human rater defines "understandable"; simpler proofs are easier to write correctly | 3 Claude-drafted examples edited by the student |
| **Keep LaTeX** in the English; normalize training targets to `$…$`/`$$…$$`, expand project macros, remove bookkeeping, drop targets that still don't render | Rendered LaTeX is the most readable math; the delimiter style would otherwise give away the data source; private macros don't render and would be learned as junk | Plain text/Unicode math; leaving targets as collected |
| **Render-failure rate** as an automatic secondary metric (real KaTeX check, McNemar) | Cheap, objective, and directly affects what the reader sees | No automatic metric |
| Human-only condition = 885 pairs; size-matched Herald condition renamed Herald-matched (885) | 55 human pairs dropped by the LaTeX check | Keep 940 by leaving non-rendering targets in |
| **Second scale = Correctness (any route), not Faithfulness to the Lean**; style guide allows a clearer route than the Lean | The student: Lean proofs are often not the most insightful route, and a different argument can show useful lemmas, ideas, connections | Keep strict Faithfulness; Correctness plus a human-rated structure tag |
| **Protocol approved and frozen**; prompt fingerprint `5b85ba407e11` | The student reviewed the style guide and the protocol | — |
| Baseline run only after the prompt is frozen |
| **Training prompt = exact test-time prompt** (style guide + 2 examples) | No train/test mismatch, so no confound to explain | Style guide only (~40% cheaper); bare instruction |
| Evaluate the **final-epoch** adapter, not the best-val-loss one | Chosen in advance, so test results aren't tuned on validation data | Best validation loss checkpoint |
| **Drop `both` and `herald_large`; Human-only is the rated fine-tuned model; 1 vs 2 is the ablation** (PROTOCOL Deviation 1) | Due the next day, with a presentation the same day; `both` ~14 h and `herald_large` ~13 h on the L4 | `both` with far fewer Herald pairs; parallel training on one GPU (no faster) |
| LLM judge = Claude Opus 5.5 (effort medium) via the student's Pro subscription (`claude -p`), every condition vs base, both orders, priority queue | The student wants to use their subscription, not pay for an API; Opus is the strongest standard model for checking proofs | Sonnet 5.5 (half the usage); paid API (batch, cheaper per call, but costs money); a local open model (weaker) |
| Train on Colab from a Google Drive folder (zip bundle), with `--resume` checkpoints every 100 steps | 5–6 h runs must survive a disconnect; train.jsonl is over GitHub's 100 MB limit; fastest path to training | Git LFS / GitHub; no resume (lose up to 6 h); Kaggle |
| Real-model check on Colab (`--check`), not the Mac | On the Mac, run alongside the baseline, it swapped and halved the baseline's speed; it doesn't test the CUDA kernels the real runs use | Wait for the baseline, then check on the Mac (~hours) |
| **The rated system is `both` (0 vs 4)**, by the rule set in advance | `both` finished overnight on the A100; 0 vs 4 is PROTOCOL's original primary comparison | `human` (the Deviation 1 fallback) |
| **Correctness is rated by the LLM judge only; the student rates understandability + preference** (PROTOCOL Deviation 2; the student's choice) | Checking every step of 100 proofs won't fit before the talk; understandability-only takes ~1–1.5 h. Cost: H2 becomes judge-only and can't be human-validated → reported as exploratory | Student rates correctness on the first 15 of the 50 shuffled pairs to validate the judge (Claude's recommendation); no change (~3+ h) |
| Hand-written PyTorch training loop (not HF Trainer); loss computed only at answer positions | The student must be able to explain every line in the oral; less memory | HF `Trainer` / TRL `SFTTrainer` | The baseline must use exactly the fine-tuned model's prompt | Running the baseline now with a placeholder prompt |

---

## Caveats to mention in the presentation

- **Training hardware differs:** `both` was trained on a Colab A100, while `human` and `herald_matched` were trained on an L4, with identical code, hyperparameters, seed and bf16. GPU differences only cause small numerical noise (similar to a different seed). All generation, base and fine-tuned, is on the same Mac (MPS), as PROTOCOL requires. (Update: the L4 couldn't be reconnected, so human epoch 2 and probably herald_matched move to an A100. The human run is then mixed L4/A100 via an exact resume. Record the final GPU of each run in the report.)
- **Contamination:** Mathlib and the blueprint projects are public on GitHub, so the base model has probably seen the Lean during pretraining. A hand-made gold set (none yet) would be the only clean test.
- **Synthetic training English:** most training targets (Herald) were written by an LLM, not a person.
- **Version drift:** Herald is Lean v4.11; current Mathlib names differ in places.
- **Selection:** the human set covers only statements the student could judge reliably, which skews toward concrete, course-like results. Results may not carry over to more abstract Mathlib.
- **LaTeX filtering:** training targets whose LaTeX doesn't render were dropped (4% of Herald, 6% of human). The fine-tuned model may render better partly because of this filter: that's an intended effect of the data cleaning, but say so.
- **Small n:** 50 human-rated proofs detects only moderate-to-large improvements.
- **Correctness is judge-only (Deviation 2):** "not less correct" (H2) rests on Claude Opus 5.5's correctness scores, which no human checked. LLM judges can miss gaps in proofs. The judge's agreement with the student is measured on understandability and preference only.
