# lean2nl: fine-tuning a small LLM to explain Lean proofs in English

COMP 395-2 Deep Learning final project (Occidental College), Ken Suzuki.

**Report:** [`report/report.pdf`](report/report.pdf) · **Slides:** [`presentation/slides.pdf`](presentation/slides.pdf) · **Pre-registered protocol:** [`PROTOCOL.md`](PROTOCOL.md)

## Summary

Lean 4 proofs are machine-checked but hard for people to read. This project asks:

> Does LoRA fine-tuning on Lean–English proof pairs make **Qwen3.5-2B** write English proofs that a student finds **more understandable**, without making them **less correct**?

- **Data:** 40,381 leakage-checked training pairs.
  - 39,496 have LLM-written English (from [Herald](https://arxiv.org/abs/2410.10878)).
  - 885 have human-written English (from formalization blueprints and the Stacks Project).
- **Model:** Qwen3.5-2B (18 Gated DeltaNet + 6 gated-attention layers) with LoRA on **all 186 linear layers**. This includes the Gated DeltaNet projections, which the usual LoRA target list misses.
- **Training:**
  - Loss: cross-entropy on the answer tokens only.
  - Optimizer: AdamW with warmup and cosine decay.
  - 2 epochs.
- **Conditions:**
  - base (no fine-tuning);
  - *human-only* (885 pairs);
  - *Herald-matched* (885 pairs);
  - *both* (15,885 pairs; the main model).
- **Evaluation (pre-registered):**
  - Blinded A/B ratings by the author (a mathematics student) on 50 proofs in five subjects.
  - An LLM judge (Claude Opus 5.5), run in both A/B orders and validated against the human ratings.

**Result: the main hypothesis was reversed.**
- The student rated the fine-tuned model's proofs **less** understandable: 4.54 → 3.85 on a 1–5 scale (Wilcoxon p = 0.005, n = 39). The base model was preferred 23 times to 4.
- The fine-tuned model imitated its mostly LLM-written targets: longer proofs that narrate Lean steps.
- The LLM judge preferred the fine-tuned model, but it failed its pre-registered validation against the student's ratings (ρ = 0.41, κ = 0.12).

## Results

| (base vs. *both*, 50 human-rated proofs) | Rated by | Base | Fine-tuned | Test |
|---|---|---|---|---|
| **H1** Understandability (1–5) | student | **4.54** | **3.85** | −0.69 [−1.13, −0.26], Wilcoxon p = 0.005 |
| **H3** Preferred (wins / 12 ties) | student | 23 | 4 | win rate 0.26 [0.15, 0.36] |
| **H2** Correctness (1–5), exploratory | LLM judge | 1.71 | 2.32 | +0.61 [+0.23, +0.98] |
| "Follows the Lean proof" (yes) | LLM judge | 6% | 53% | |
| Median output length (tokens) | automatic | 410 | 642 | |
| LaTeX render failures | automatic | 4/50 | 2/50 | McNemar p = 0.69 |

Ablation on the 240-proof LLM-judged set (exploratory):
- At equal size, Herald-matched beat human-only.
- *Both* got the judge's best scores and cut runaway outputs from 30 to 9.

Post-hoc analysis (`experiment/posthoc.py`): the student's per-pair rating gap tracks the **length** difference (Spearman ρ = −0.56). It does not track the judge's "follows the Lean" tag (ρ = 0.07).

Full numbers: [`outputs/analysis/results.md`](outputs/analysis/results.md). Discussion: the report.

![Validation loss](outputs/analysis/val_curves.png)

*Validation loss per epoch (logged to TensorBoard in `runs/`). Each model moves toward the style of its own training data. Lower loss means closer to Herald's style, not better proofs.*

## Architecture

**Pipeline**

```mermaid
flowchart LR
  subgraph Data
    H[Herald<br/>44.5k pairs, LLM English] --> C
    B[Blueprints + Stacks<br/>1.4k pairs, human English] --> C
    C[clean + LaTeX-normalize<br/>collect/*.py] --> S[split by namespace/project<br/>+ near-dup removal<br/>build_splits.py]
  end
  S --> T[train.jsonl / val.jsonl]
  S --> E[eval_human 50<br/>eval_llm 240]
  T --> L[LoRA fine-tuning<br/>experiment/train.py]
  Q[Qwen3.5-2B<br/>frozen, bf16] --> L
  L --> A[adapters:<br/>human, herald_matched, both]
  E --> G[generate.py<br/>same few-shot prompt, greedy]
  Q --> G
  A --> G
  G --> R[rate.py<br/>blinded student ratings]
  G --> J[judge.py<br/>Claude Opus 5.5, both orders]
  G --> M[render_check.py]
  R --> Z[analyze.py + posthoc.py<br/>results.md]
  J --> Z
  M --> Z
```

**Model** (Qwen3.5-2B, decoder-only; LoRA adapters `W₀x + (α/r)·BAx` on every linear layer, r = 16, α = 32)

```mermaid
flowchart BT
  in[token ids] --> emb[embedding 248,320 × 2048]
  emb --> blk
  subgraph blk [× 6 blocks = 24 layers]
    direction BT
    g1[Gated DeltaNet → SwiGLU MLP] --> g2[Gated DeltaNet → SwiGLU MLP] --> g3[Gated DeltaNet → SwiGLU MLP] --> at[Gated softmax attention → SwiGLU MLP]
  end
  blk --> norm[RMSNorm] --> head[LM head, tied to embedding] --> out[softmax over next token]
```

Every layer is pre-norm and residual. Training applies the LM head only at answer positions, and labels are −100 on the prompt. Equations and the tensor pipeline are in the report (Section III) and `docs/FINETUNING_RATIONALE.md`.

## Setup and run

Needs [uv](https://docs.astral.sh/uv/). Python 3.12, torch 2.13.0 and transformers 5.20.2 are pinned in `uv.lock`.

```bash
git clone https://github.com/kensuzukisox/lean2nl.git && cd lean2nl
uv sync                                    # create the environment
uv run python experiment/analyze.py        # recompute every result from the saved outputs -> outputs/analysis/results.md
```

**Re-running the experiment from scratch** (needs internet; training needs an NVIDIA GPU, e.g. a Colab L4/A100):

```bash
bash get_herald.sh                                            # download Herald, rebuild data/processed/ (train.jsonl is too big for GitHub)
uv run python tests/test_collectors.py && uv run python tests/test_train.py   # unit tests (~15 s)
uv sync --extra cuda                                          # on the GPU machine: fast Gated DeltaNet kernels
uv run python experiment/train.py --condition both            # also: human, herald_matched (see docs/COLAB.md)
uv run python experiment/generate.py --run base               # baseline outputs (greedy, same prompt)
uv run python experiment/generate.py --run both --adapter checkpoints/both/epoch2 --sets calibration eval_human eval_llm
uv run python experiment/rate.py setup --system both && uv run python experiment/rate.py   # blinded rating page
uv run python experiment/judge.py                             # LLM judge (needs the Claude Code CLI, `claude -p`)
uv run python experiment/render_check.py --runs base both human herald_matched
uv run python experiment/analyze.py && uv run python experiment/posthoc.py && uv run python experiment/plot_curves.py
```

Other useful commands:
- `uv run python experiment/generate.py --dry-run` prints the exact frozen prompt (fingerprint `5b85ba407e11`).
- `uv run python experiment/view_outputs.py` opens an unblinded side-by-side page of all rated pairs.
- `uv run tensorboard --logdir runs` shows the training logs.
- LoRA adapters (~67 MB each) are not in the repository; `experiment/train.py` re-creates them.

## Codebase map

| Path | What it does |
|---|---|
| `collect/herald.py`, `blueprint.py`, `stacks.py` | collect Lean–English pairs from Herald, blueprint projects (`\lean{}` tags) and Stacks ↔ Mathlib links |
| `collect/common.py` | record schema, Lean cleaning (comment stripping, Lean 3 / garbled detection) |
| `collect/latex.py`, `latex_macros.py` | LaTeX normalization of training targets; KaTeX 0.16.11 render check (`vendor/`) |
| `collect/similarity.py`, `build_splits.py` | token 3-gram Jaccard near-duplicate check; train/val/test splits without leakage |
| `collect/select_eval.py`, `screen.py` | eval-set candidates and the browser page used to screen statements; random draw |
| `experiment/prompt.py` | the frozen few-shot prompt (style guide + 2 examples), used for training and testing |
| `experiment/train.py` | LoRA training: tokenization, label masking, right padding, loss, AdamW, LR schedule, TensorBoard |
| `experiment/generate.py` | generates English proofs for one system (base or base + adapter) |
| `experiment/rate.py` | blinded A/B rating page (math rendered with KaTeX, saves every click) |
| `experiment/judge.py` | LLM judge (Claude Opus 5.5), both A/B orders, resumable |
| `experiment/render_check.py` | automatic metric: LaTeX render failures, token-limit hits |
| `experiment/analyze.py` | all pre-registered statistics (Wilcoxon, bootstrap CIs, Spearman/κ validation, McNemar) |
| `experiment/posthoc.py` | post-hoc checks for the Discussion (length, Lean vocabulary, rater notes) |
| `experiment/plot_curves.py`, `view_outputs.py` | training-curve figures; unblinded viewer |
| `experiment/colab_bundle.sh`, `docs/COLAB.md` | how training was run on Colab |
| `tests/` | unit tests: collectors and the training pipeline (loss = Hugging Face loss, masking, padding, LoRA coverage) |
| `prompts/` | style guide and the two worked examples (English written by the student) |
| `data/raw/`, `data/processed/`, `data/eval/` | collected pairs, splits (`stats.json`), eval pools, screening answers, blinded ratings and key |
| `outputs/` | every model output, judge verdict and analysis result |
| `runs/` | training logs (TensorBoard event files, `log.jsonl`, hyperparameters in `config.json`) |
| `report/`, `presentation/` | LaTeX report and slides (build with `tectonic report.tex` / `tectonic slides.tex`) |
| `docs/` | research notes, rationale for each fine-tuning choice, deep-learning architectures study guide |

Every data file uses one record schema: `id, source, english_origin ("human"|"llm"), lean, english, lean_name, meta`.

## Hyperparameters

| Setting | Value |
|---|---|
| Base model | `Qwen/Qwen3.5-2B`, bf16, frozen, thinking mode off |
| LoRA | r = 16, α = 32, dropout 0.05, 186 linear layers, 16.8M trainable parameters (0.89%); A Kaiming-uniform, B = 0 |
| Loss | cross-entropy on answer tokens only (prompt labels −100), averaged over the effective batch |
| Optimizer | AdamW (0.9, 0.999), weight decay 0, gradient clip 1.0 |
| Learning rate | peak 2e-4, 3% linear warmup, cosine decay to 0 |
| Batch | micro-batch 2 × 8 accumulation = 16; 2 epochs; seed 42 |
| Evaluated adapter | final epoch (fixed in advance) |
| Decoding | greedy, max 1,536 new tokens, identical few-shot prompt for every system |

## AI usage log

Two kinds of AI were used in this project.

1. **The project's own subject matter.**
   - Herald's English, our main training data, was written by an LLM (by the Herald authors).
   - Claude Opus 5.5 is the **LLM judge**. It was called through the Claude Code CLI with the prompt in `experiment/judge.py`.
2. **An AI assistant for building the project.**
   - **Tool:** Claude (Anthropic), mainly Claude Code with Claude Opus 5.5.
   - **Code and documents:** under the student's direction it wrote most of the code (collectors, training loop, generation, rating page, judge, analysis), the tests and the documentation. It also drafted the slides, speaker notes and report.
   - **Research and planning:** it searched the literature and explained the model, the equations and the statistics for the oral exam (`docs/`).
   - **Transcripts:** the full conversations are in [`transcripts/`](transcripts/).

**Done by the student:**
- **Research question and design:**
  - chose the research question and the experimental conditions;
  - chose understandability as the primary outcome;
  - chose correctness by any route (not faithfulness to the Lean) as the second scale.
- **Evaluation set:** screened 305 theorem statements to build it, and excluded competition problems from the human-rated set.
- **Prompt:** wrote the English of the two few-shot examples, and chose to use the same prompt in training and testing.
- **Protocol:** approved and froze the protocol, and agreed to each dated deviation.
- **Rating:** did all of the blinded human rating.

Code was kept simple and commented so that the student can explain every part. The student reviewed the results and the written materials.

## Data sources and licenses

- **Herald** (`FrenzyMath/Herald_proofs`, Apache-2.0) and **Compfiles** (Apache-2.0).
- **Stacks Project** (GFDL).
- **Blueprint projects:** PNT+, FLT, Carleson, PFR, equational theories, sphere packing. See each project's repository for its license.
- **Mathlib archive** (Apache-2.0).

Each source's English is redistributed here only as part of a course project; check the licenses before reusing it.

**Known limitations:**
- public Lean code, so the base model may have seen it in pretraining;
- mostly LLM-written training English;
- one human rater;
- correctness judged only by an LLM judge that failed validation.

See the report for the full list.
