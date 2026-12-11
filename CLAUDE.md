# CLAUDE.md: lean2nl

COMP 395-2 (Deep Learning) final project: fine-tune Qwen3.5-2B (LoRA) to translate Lean 4 proofs into understandable English proofs. Compare it with the base model, using blinded ratings by the student plus an LLM judge.

**Read first:** `HANDOFF.md` (current state, next tasks), then `PROTOCOL.md` (the evaluation plan; frozen once approved), then `PROJECT_LOG.md` (history and decisions). `docs/RESEARCH_NOTES.md` holds the literature, model facts and equations for the report and oral exam.

## Standing rules

- **After every user query, update `PROJECT_LOG.md`** with anything relevant:
  - a dated timeline entry for what was done;
  - a decision-register row for anything decided, with the reason and alternatives;
  - key-numbers changes;
  - new caveats.

  The student asked for this on 2026-12-08, so the log can be used to build the final presentation. Record the student's reasons in their own terms.
- Keep `HANDOFF.md`'s state table and next-task list current as well.
- **Don't change the evaluation design silently.** The eval sets, the screening answers and (once approved) `PROTOCOL.md` are fixed. Any change needs the student's agreement and a dated deviation entry in `PROJECT_LOG.md`.
- **Never overwrite the student's work:** `data/eval/screening.csv` (their answers; backup in `screening_round1_backup.csv`), and later their rating files. `select_eval.py candidates` refuses to overwrite answers; keep it that way.
- Don't redraw `data/eval/human_pool.jsonl` / `llm_pool.jsonl` (drawn 2026-12-08, seed 42).
- Training targets are LaTeX-cleaned by `collect/latex.py` (one delimiter style, macros expanded, non-rendering targets dropped). Eval/test reference English is never modified. Any browser page showing math uses KaTeX 0.16.11 with delimiters `$$`, `$`, `\(`, `\[`, the same as `latex_problems`.
- Keep the split rules: Herald by namespace, blueprints by project, gold test-only, and no train/val record that matches or near-duplicates (Jaccard ≥ 0.4) any eval/test proof.

## Course requirements (COMP 395 final project spec + oral rubric)

Check every piece of work against these:

- **Deliverables:**
  - GitHub repo (GitHub Classroom) with a README: summary, codebase map, architecture diagram, setup/run, results, AI usage log.
  - `transcripts/` with the AI conversations.
  - uv `pyproject.toml` + `uv.lock` (or a Dockerfile); setup and run in ≤3 shell commands. Colab-only notebooks aren't acceptable.
  - Training logs (TensorBoard/W&B/MLflow) with loss curves, per-epoch eval metrics and hyperparameters.
  - A ~4-page LaTeX report (NeurIPS/IEEE): Intro, Related Work (3–5 papers), Methods, Results (with training curves), Discussion, Conclusion.
- **Experiments:** train in PyTorch on a GPU (Apple MPS counts); compare ≥2 meaningful conditions.
- **Oral check (graded individually):**
  - The student must explain **any** code block and the math: model equations (attention, Gated DeltaNet if Qwen3.5), loss, the tensor pipeline (tokenization, padding, batching, label masking), output representation, initialization (pretrained backbone + LoRA init).
  - So keep code simple, linear and commented; avoid clever abstractions the student can't explain.
- **Grade weights:** technical 30%, report 35%, repo/reproducibility 20%, oral 10%.

## Working with the student

- The student is a math major and the human judge for algebra, real/complex analysis, topology and linear algebra. Ask for their judgement on mathematical content and on what reads well.
- They are new to data tooling and had never opened a CSV. For manual work, give them a guided page with the math rendered that saves automatically (like `collect/screen.py`), not a file to edit. Explain steps in plain language and give copy-paste terminal commands.

## Environment

- **Project environment: uv** (`pyproject.toml` + `uv.lock`, Python 3.12, `.venv/`). Run everything with `uv run python …`; set up with `uv sync`. torch 2.13.0 and transformers 5.20.2 are pinned, because base and fine-tuned outputs must come from the same versions. It was verified 2026-12-08 to give output identical to the old conda env.
- Old conda env `dl_env` (Python 3.10) still exists but is no longer used for project runs.
- This Claude Code session has internet. The Hugging Face download worked here.
- MacBook Air M5, 24 GB RAM, fanless (long runs throttle). Training runs on Colab (L4) or Kaggle; the Mac handles small runs and generation.
- Model: `Qwen/Qwen3.5-2B` (bf16, 4.6 GB). It's a vision-language checkpoint (`Qwen3_5ForConditionalGeneration`); we use it text-only, with thinking mode off. Base and fine-tuned outputs must come from the same runtime and precision.
- `repos/` holds cloned source repos (Mathlib sparse, Compfiles, …). It isn't data; re-create it with `collect/clone_blueprints.sh`.

## Commands

```bash
uv sync                                              # set up the environment
uv run python tests/test_collectors.py               # unit tests (run after changing collect/)
python collect/herald.py --out data/raw/herald.jsonl  # Herald (done)
python collect/select_eval.py candidates|more|draw    # eval selection (done)
python collect/screen.py                              # browser screening page
python collect/build_splits.py --heldout-blueprints pfr unit_fractions   # rebuild splits
uv run python experiment/generate.py --dry-run       # show the exact prompt
uv run python collect/latex_macros.py                # project LaTeX macros -> collect/latex_macros.json (needs repos/)
uv run python experiment/render_check.py --runs base finetuned   # secondary metric: LaTeX render failures
uv run python experiment/train.py --condition both  # LoRA training (GPU; `uv sync --extra cuda` first); --smoke = CPU test
./experiment/colab_bundle.sh                         # zip for Colab (see docs/COLAB.md); train.py --check = real-model test, --resume = continue after a disconnect
uv run python experiment/rate.py                     # the student's blinded rating page (after `rate.py setup --system human`); ratings append to data/eval/ratings.jsonl, never overwrite
uv run python experiment/analyze.py                  # all PROTOCOL results -> outputs/analysis/results.md (+ .json)
uv run python experiment/judge.py                    # LLM judge (Opus 5.5 via the student's Pro subscription, `claude -p`); resumable, stops at the usage limit
uv run python tests/test_train.py                    # training unit tests (tiny random model, ~12 s)
caffeinate -i uv run python experiment/generate.py --run base   # baseline (see PROTOCOL.md)
```

## Data

- Record schema in every JSONL: `id, source, english_origin ("human"|"llm"), lean, english, lean_name, meta`.
- `data/raw/`: collected pairs. `data/eval/`: screening + drawn eval pools. `data/processed/`: splits, `stats.json`, `eval_neighbors.jsonl` (similarity to the nearest training proof), `removed_near_dups.jsonl`.
- Licenses: Stacks is GFDL; Herald and Compfiles are Apache-2.0. Check others before redistributing.
