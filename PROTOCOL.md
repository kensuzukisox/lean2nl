# Evaluation protocol (pre-registration)

**Status: APPROVED by the student and FROZEN on 2026-12-08, before any model was run.** Prompt fingerprint `5b85ba407e11` (style guide + 2 student-written examples + user template; `experiment/generate.py --dry-run`). Every output records it. Any later change is listed under Deviations at the end, with the reason.

## Question

Does LoRA fine-tuning on Lean↔English proof pairs make a small model (Qwen3.5-2B, thinking off) write English proofs of Lean theorems that a student finds **more understandable**, without becoming **less correct**? The English proof should prove exactly the Lean statement. It may follow the Lean proof or take a clearer route (student's decision, 2026-12-08).

## Systems compared

- **Base:** Qwen3.5-2B, no fine-tuning.
- **Fine-tuned:** the same model plus LoRA, trained on `data/processed/train.jsonl`.

**Experimental conditions** (training-data comparison; chosen by the student 2026-12-08):

| # | Condition | Training data | Question it answers |
|---|---|---|---|
| 0 | Base | none | — |
| 1 | Human-only | the 885 human-written training pairs | 1 vs 2: does *who wrote* the English matter (size held equal)? |
| 2 | Herald-matched | 885 random Herald pairs (seeded), same size as condition 1 | 2 vs 3: does *more* data help? |
| 3 | Herald-large | ~15,000 Herald pairs (seeded) | 3 vs 4: does adding a little human writing help? |
| 4 | Both (main) | Herald-large + the 885 human pairs | 0 vs 4: does fine-tuning help at all (primary, human-rated) |

- The student rates **0 vs 4** on the 50 human-eval proofs. The LLM judge compares all conditions on `eval_llm`.
- If compute runs short, condition 3 is dropped first.
- **Training targets' LaTeX is cleaned first** (student, 2026-12-08; `collect/latex.py`). All math uses `$…$` / `$$…$$`; Herald wrote `\(…\)`, the human sources `$…$`, so otherwise the delimiters would give away the source. Project macros are expanded (e.g. `\fp` → `\mathfrak p`), and blueprint bookkeeping (`\lean`, `\uses`, `\label`, `\cite`) is removed. Cross-references become words ("an earlier lemma"). Targets that still don't render with KaTeX are dropped: 1,643 Herald and 60 human. The eval/test reference English is not changed.
- Every training run logs train/val loss and per-epoch validation metrics to TensorBoard.
- **Same training recipe for every condition:** LoRA on **all linear layers**, including the Gated DeltaNet projections (`in_proj_qkv`, `in_proj_z`, `in_proj_a`, `in_proj_b`, `out_proj`), which a standard `q/k/v/o`+MLP target list would skip. Loss on answer tokens only. Same hyperparameters and seed.
- **Training details** (filled in 2026-12-08 after the freeze; they add detail and change nothing above; `experiment/train.py`):
  - **Training prompt = the exact test-time prompt** (style guide + the 2 examples + Lean; student's choice), so training and testing don't differ. About 1,800 tokens per example.
  - LoRA rank 16, α = 32, dropout 0.05, on all 186 linear layers of the language model (16.8M trainable parameters).
  - AdamW, peak LR 2e-4, 3% linear warmup then cosine decay to 0, weight decay 0, gradient clipping at 1.0.
  - Effective batch 16 (micro-batch 2 × 8 accumulation), **2 epochs**, bf16 base weights (frozen), seed 42.
  - Loss = mean cross-entropy over all answer tokens of the effective batch.
  - Herald subsets come from one seeded shuffle: Herald-matched is the first 885 and Herald-large the first 15,000, so Herald-matched ⊂ Herald-large.
  - Validation loss is computed on all 582 val pairs, and separately on the human and Herald ones, 4 times per epoch; it's logged to TensorBoard (`runs/<condition>/`).
  - Per-epoch monitoring, for the training logs only and not an outcome of this study:
    - validation perplexity and next-token accuracy;
    - on 16 fixed validation proofs (8 human, 8 Herald), translated greedily at epoch 0, 1 and 2: the render-failure rate, the mean output length and sample outputs.
  - **The adapter evaluated is the one after the final epoch**, fixed in advance; it isn't picked by best validation loss, so the test results aren't tuned on validation data.

Both get the identical **few-shot** prompt: `prompts/style_guide.md` as the system message, then **2 worked examples** in `prompts/examples.md` as earlier chat turns: algebra `isCyclic_of_orderOf_eq_card` (order of $x$ = $|G|$ ⇒ $G$ cyclic) and analysis `Real.add_one_lt_exp` ($x+1 < e^x$ for $x \ne 0$). Chosen by the student for simplicity; **English written by the student**; excluded from training (and their near-duplicates). Built by `experiment/prompt.py`, frozen before the baseline run, and identified by a fingerprint recorded with every output. Greedy decoding, thinking off, max 1,536 new tokens. Both systems are generated with the **same runtime and weight precision** (bf16, same machine/library), so the only difference is the LoRA adapter. The 99th percentile of training targets is ~2,900 characters, about 1,000 tokens. Outputs that hit the limit are counted and reported.

## Test sets (all fixed on 2026-12-08)

| Set | Size | Judged by |
|---|---|---|
| `eval_human`: 10 each in algebra, real analysis, complex analysis, topology, linear algebra | 50 | student + LLM judge |
| `eval_llm`: Herald proofs from other areas (200) + competition problems (40) | 240 | LLM judge |
| `test_blueprint`: held-out PFR project, human-written references (Unit-fractions dropped: it is Lean 3) | 142 | LLM judge |

- **Selection:** Herald proofs with 5–40 proof lines. The student screened statements only (no proofs, no model output) with the question *"Can I look at proofs for this statement and reliably evaluate their quality?"* Then 10 per subject were drawn at random (seed 42) from the approved ones.
- **Lean input:** comments are stripped from the Lean code before it goes into the prompt, so the model translates code, not English hints in comments (same for training). *Confirmed by the student 2026-12-08.*
- **Leakage:** eval proofs and near-duplicates (token 3-gram Jaccard ≥ 0.4) were removed from training. The nearest-neighbor similarity of each eval proof is saved for analysis.

## Rubric (same for the student and the LLM judge)

- **Correctness (1–5):** is this a correct proof of exactly the Lean statement, by any method? It may follow the Lean proof or use a different argument.
  - 5 = it states the same theorem, and every step is correct and justified.
  - 3 = the main idea works, but a step is wrong, missing or unjustified, or the statement is slightly off (e.g. a hypothesis missing).
  - 1 = wrong, unrelated, or proves a different statement.
  - Only the Lean proof is machine-checked. An English proof that takes another route has to be checked by the rater, and the Lean proof is shown alongside for reference.
- **Understandability (1–5):** could a student who has finished the first semester of this subject follow it?
  - 5 = could follow it and explain it back.
  - 3 = could follow it with effort, or it has gaps.
  - 1 = can't follow it.
- **Preference:** A, B or tie.

## Human rating procedure

1. **Blinding:** for each proof, which system is A vs B is randomized (seeded). The key is kept in a file the student doesn't open until all ratings are in. Proofs are shown in shuffled order across subjects. Ratings are made on a local page like the screening page.
2. **Calibration:** 5 calibration pairs first, one per subject, drawn from approved statements that weren't selected. They aren't analyzed.
3. **Shown per proof:** the Lean proof and both English versions. Rate both versions on the two scales, then give a preference.
4. **Math is rendered** with KaTeX 0.16.11 (the version used by the screening page), accepting both `$…$`/`$$…$$` and `\(…\)`/`\[…\]`. Math that fails to render is shown as written, and is rated as it appears: a proof the reader can't read is less understandable.

## LLM judge

- Same rubric and the same blinded A/B format.
- **Extra tag (LLM judge only, exploratory):** "follows the Lean proof's structure: yes / partly / no" for each output. Used to see how often each system leaves the Lean's route, and whether that goes with understandability.
- Each pair is judged in **both orders**. If the preference flips with the order, it counts as a tie, and the 1–5 scores are averaged over the two orders.
- **Validation:** before its results are trusted, the judge is compared with the student's 50 ratings.
  - Pass = Spearman ρ ≥ 0.5 on each scale and Cohen's κ ≥ 0.4 on preference.
  - If it fails, LLM-judge results are reported as exploratory only.

## Hypotheses and analysis (on `eval_human`, n = 50 pairs)

- **H1 (primary):** Understandability is higher for fine-tuned than base.
  - Test: Wilcoxon signed-rank on the 50 per-proof differences, two-sided, α = 0.05.
- **H2 (secondary):** Correctness is not lower for fine-tuned.
  - Report: median difference with a bootstrap 95% CI, plus Wilcoxon.
- **H3 (secondary):** the fine-tuned model is preferred.
  - Report: win/tie/loss counts and win rate with a bootstrap 95% CI.
- **Secondary, automatic: render-failure rate** (student, 2026-12-08). Share of outputs that would not render cleanly on the rating page: an unclosed math delimiter, a formula KaTeX rejects, or a LaTeX command left in plain text. Same check as the training-data cleanup (`collect/latex.py:latex_problems`); both delimiter styles count as fine. `experiment/render_check.py` reports it for every system and set. Base vs fine-tuned: exact McNemar test on `eval_human` (n = 50) and `eval_llm` (n = 240). Outputs that hit the token limit count as they are (usually unclosed), and the limit hits are reported alongside.
- **Exploratory (descriptive, no claims of significance):**
  - Per subject.
  - In-distribution (Herald) vs out-of-distribution (blueprint, competition), using the LLM judge.
  - By proof length.
  - By nearest-training-neighbor similarity.
  - Data ablation (Herald-only / human-only / both), using the LLM judge.
- **Power:** with 50 pairs, only moderate or larger effects can be detected. A null result is reported as "no detectable difference", not "no difference".

## Known limitations (stated up front)

- Public Lean (possible pretraining contamination).
- Mostly LLM-written training English.
- The human set skews toward concrete, course-like statements the student can judge.
- A single human rater (an optional second rater on 10–15 pairs, if available).
- Correctness of English proofs that leave the Lean's route rests on the rater's checking, not on Lean. Herald's training English follows the Lean closely, so fine-tuning may pull the model toward the Lean's route.

---

## Decisions

1. **Prompt: few-shot for both systems** (student, 2026-12-08). 2 examples (algebra + analysis), written by the student. Without examples, the fine-tuned model could "win" just by learning the format.
2. **Primary outcome: Understandability** (student, 2026-12-08).
3. **LLM judge model: Claude Opus 5.5** (`claude-opus-5-5`, effort `medium`; student, 2026-12-08; this fills in the item left open at the freeze). The judge is a separate, stronger model that grades the outputs, not the model under test; Qwen3.5-2B can't grade its own outputs reliably.
   - It runs through the student's Claude Pro subscription, as one Claude Code CLI call (`claude -p`) per judgment. Each call has no tools, the system prompt in `experiment/judge.py`, and an empty working folder, so the judge sees only the Lean (comments stripped, as the models saw it) and the two English proofs.
   - Judge fingerprint `40e198770fb7` (model + effort + instructions + answer schema).
   - Every fine-tuned condition is judged against the base model, in both orders. The data ablation compares conditions through these judgments.
   - The judge can't be made deterministic (no temperature control), so repeated judgments of the same pair can differ by a point; averaging the two orders reduces this.
4. **LaTeX** (student, 2026-12-08): the English stays in LaTeX, rendered for every human reader. Training targets are cleaned and normalized as above, and the render-failure rate is a secondary metric.
5. **Second scale = Correctness, not Faithfulness** (student, 2026-12-08). English proofs need not follow the Lean step by step. Lean proofs are often not the most insightful route, and a different argument can show helpful lemmas, ideas, or connections to other areas. The style guide was changed to match. The LLM judge also tags "follows the Lean: yes/partly/no" (exploratory).

---

## Deviations (dated; each agreed by the student)

1. **2026-12-08 (~23:30): conditions 3 (Herald-large) and 4 (Both) dropped; condition 1 (Human-only) is the fine-tuned system the student rates.**
   - **Why:** the project is due at the end of 2026-12-09, with a presentation at 13:00 that day. On the Colab L4 (measured ~1,300 training tok/s), `both` needs ~14 h and `herald_large` ~13 h, so neither could be trained, generated, rated and written up in time. PROTOCOL already allowed dropping condition 3 first.
   - **What changes:**
     - The student rates **0 vs 1** (base vs Human-only) on the 50 `eval_human` proofs, with the same blinding, rubric, H1–H3 and tests ("fine-tuned" = condition 1).
     - The LLM judge compares conditions 1 and 2 with the base model (both orders), as far as the Pro usage limit allows, in the order eval_human, eval_llm, test_blueprint.
     - The data ablation is **1 vs 2** (who wrote the English, at equal size: 885 pairs each).
     - Nothing else changes: the recipe, prompt, decoding, eval sets and analysis.
   - **What is lost:** the effect of more data (2 vs 3) and of combining data (3 vs 4). These are reported as future work.
   - **Alternatives considered:** keeping `both` with far fewer Herald pairs (a bigger design change, and still ~4 h of training); running human and herald_matched at the same time on one GPU (no faster).

   - **Update 2026-12-09 (morning):** `both` (condition 4) was also trained on a Colab A100 and finished overnight. Under the rule set beforehand ("rate `both` if it is done by morning, otherwise `human`"), the student rates **0 vs 4**, PROTOCOL's original primary comparison. Conditions 1 and 2 are still trained and judged by the LLM as the data ablation (1 vs 2). Only `herald_large` (condition 3) stays dropped.

2. **2026-12-09 (~08:20): correctness is rated by the LLM judge only; the student rates understandability and preference.**
   - **Why:** checking every step of 100 proofs (50 pairs × 2) takes too long before the 13:00 presentation. Understandability and preference can be rated in about 1–1.5 h. The student chose this over two other options, after hearing the trade-offs.
   - **What changes:**
     - The rating page asks for understandability (A, B) and preference only. One practice pair (calibration-01) had been rated on both scales before the change; calibration pairs aren't analyzed.
     - **H1 and H3** are tested on the student's ratings, as planned.
     - **H2 (correctness not lower)** comes from the LLM judge's correctness scores on `eval_human` (and `eval_llm`), with the same statistics (median difference, bootstrap CI, Wilcoxon).
     - **Judge validation** uses understandability (Spearman ρ ≥ 0.5) and preference (Cohen's κ ≥ 0.4). Judge correctness can't be validated, so **H2 is reported as exploratory, not human-validated**, whatever the validation result.
     - Nothing else changes: the judge rubric, prompt, both-orders rule, eval sets and tests.
     - **Skip option (added ~08:30, the student's request):** a "Can't judge this pair" button, only for pairs whose mathematics the student can't assess. A proof that is hard to follow is rated 1, not skipped (skipping those would drop the failures). Skipped pairs are left out of H1/H3 and the validation, and their number is reported.
   - **What is lost:** the human check on correctness, the second half of the research question. LLM judges can be lenient on proof correctness, i.e. they may miss gaps a math reader would catch. The report says so.
   - **Alternatives considered:** (a) the student rates correctness on a random subset (the first 15 of the 50 shuffled pairs) to validate the judge on it (recommended by Claude); (b) no change, with both scales by hand on all 50 (strongest, ~3+ h).
