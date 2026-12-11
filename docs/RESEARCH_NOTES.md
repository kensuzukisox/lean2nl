# Research notes

Background research for the report (Related Work, Methods) and the oral presentation (equations, rationale).
Collected 2026-12-08. **Bold** marks claims we checked ourselves on our own model or data.

---

## 1. Related work (cite 3–5 in the report)

| Paper | What it does | Relation to us |
|---|---|---|
| **Herald** (Gao et al., ICLR 2025; [arXiv 2410.10878](https://arxiv.org/abs/2410.10878)) | Translates Mathlib4 into natural language with an LLM pipeline (Lean-jixia analyzer, dependency-aware prompts). 44k NL–FL theorem/proof pairs; fine-tunes a "Herald Translator" (NL → Lean); checks translations with the Lean compiler and LLM back-translation. | **Our main training data** (`FrenzyMath/Herald_proofs`). Its English is LLM-written, step by step from the Lean proof and proof states. |
| **Hattori, Matsuzaki, Fujiwara** (INLG 2025; [arXiv 2509.09726](https://arxiv.org/abs/2509.09726v1)) | Formal proof → NL by informalizing each tactic step (rule-based templates) and then recursively summarizing along the proof structure (Lean's tactic/variable dependency tree). Evaluated on undergraduate textbook proofs and Mathlib. | Same task (Lean → English). Uses a prompting pipeline; **we instead fine-tune a small model**. |
| **Lean-ing on Quality Data** ([arXiv 2502.15795](https://arxiv.org/pdf/2502.15795)) | Parses >100k theorems, informalizes them by back-translation, and fine-tunes on the result. | Another source of LLM-written informal proofs; shows synthetic informalization data is common practice. |
| **Process-Driven Autoformalization in Lean 4** (Lu et al.; [arXiv 2406.01940](https://arxiv.org/pdf/2406.01940)) | Splits informalization into subtasks: statement translation, explaining each proof step, writing an NL proof. | Similar decomposition to Herald's English; the opposite direction is their main focus. |
| **LoRA** (Hu et al., 2021; arXiv 2106.09685) | Low-rank adapters: freeze $W$ and learn $W + \frac{\alpha}{r}BA$. | Our fine-tuning method. |
| **Gated DeltaNet** (Yang, Kautz, Hatamizadeh, ICLR 2025; [arXiv 2412.06464](https://arxiv.org/abs/2412.06464)) | Linear attention combining Mamba2-style gating (fast forgetting) with the delta rule (targeted key–value updates). | **18 of Qwen3.5-2B's 24 layers.** Needed for the "core equations" part of the oral exam. |
| **LLM-as-a-judge** (Zheng et al. 2023, MT-Bench; [self-preference bias](https://arxiv.org/pdf/2410.21819); [bias survey](https://arxiv.org/html/2410.02736v2); [LLMs-as-judges survey](https://arxiv.org/pdf/2412.05579)) | Documents position, verbosity and self-preference biases; recommends swapping orders, rubrics, a judge from a different family, and validating against humans. | Our LLM judge design (both orders; validation against the student's 50 ratings). |

## 2. Our model: Qwen3.5-2B

- **Official card** ([huggingface.co/Qwen/Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B)): 24 layers, hidden size 2048. Layout: **6 × (3 × (Gated DeltaNet → FFN) → 1 × (Gated Attention → FFN))**.
  - Gated DeltaNet: 16 heads for QK and 16 for V, head dim 128.
  - Gated Attention: 8 query / 2 key-value heads (grouped-query attention), head dim 256.
  - Native context 262k. Released March 2026 with 0.8B/4B/9B siblings. Apache-2.0.
- **Checked on our copy:** 1.88B parameters when loaded text-only; 18 `linear_attention` + 6 `full_attention` layers (every 4th). It's a vision-language checkpoint; we use the text part only.
- **Gated DeltaNet in one equation (for slides).** Each head keeps a matrix memory $S_t$:
  $$S_t = \alpha_t\, S_{t-1}\left(I - \beta_t k_t k_t^\top\right) + \beta_t\, v_t k_t^\top, \qquad o_t = S_t\, q_t$$
  - $\alpha_t \in (0,1)$ is a decay gate (forget), and $\beta_t \in (0,1)$ is a write strength.
  - The term $(I - \beta_t k_t k_t^\top)$ first erases what was stored along key $k_t$, then $\beta_t v_t k_t^\top$ writes the new value: a rank-1 "delta rule" update.
  - Cost is linear in sequence length, unlike softmax attention's quadratic cost.
  - Check the exact parameterization against the paper before putting it on a slide.
- **Softmax attention (the 6 full layers):** $\mathrm{Attn}(Q,K,V) = \mathrm{softmax}\!\left(\frac{QK^\top}{\sqrt{d}} + M\right)V$ with a causal mask $M$; "gated" means the output is multiplied by a learned sigmoid gate.
- **Practical:** the fast kernels (`flash-linear-attention`, `causal_conv1d`) are CUDA-only. On the Mac, transformers falls back to slower reference code: about 25 tokens/s, ~11 s per proof with our few-shot prompt.

## 3. Fine-tuning practice (what we do, and why)

- **Method:** supervised fine-tuning (SFT) of a pretrained decoder-only LLM with LoRA. This is the norm for projects like ours (Herald, Lean-ing on Quality Data).
- **Loss:** next-token cross-entropy on the answer tokens only (prompt tokens masked with label −100):
  $$\mathcal{L}(\theta) = -\frac{1}{|A|}\sum_{t \in A} \log p_\theta\!\left(y_t \mid y_{<t}\right)$$
  where $A$ is the set of answer-token positions in the whole effective batch (16 examples). Every answer token counts equally, so longer answers weigh more.
- **Tensor pipeline in `experiment/train.py` (oral exam):**
  1. *Tokenization:* the chat template turns [system = style guide, 2 example turns, user = Lean] into text ending in `<|im_start|>assistant\n<think>\n\n</think>\n\n`. That prompt is tokenized, then the English proof + `<|im_end|>` is tokenized and appended. Vocabulary 248,320 tokens.
  2. *Labels:* a copy of the token ids with −100 on every prompt position (ignored by the loss).
  3. *Padding/batching:* 2 examples per forward pass are padded on the **right** to the longer one (pad = `<|im_end|>`, label −100, attention mask 0). Right padding is safe because the model is causal: real tokens never see later pad tokens. 8 micro-batches are accumulated per optimizer step (effective batch 16).
  4. *Forward:* ids (B, T) → embeddings (B, T, 2048) → 24 layers → final hidden states (B, T, 2048). Position $t$ predicts token $t+1$, so hidden $[:, :-1]$ is paired with labels $[:, 1:]$. The output layer `lm_head` (2048 → 248,320, tied to the input embeddings) is applied **only at answer positions**. Prompt positions would be ignored anyway, and their logits would take ~1 GB per example.
  5. *Output representation:* logits → softmax gives a probability distribution over the vocabulary; the loss is $-\log p(\text{correct next token})$.
  6. *Backward:* only the LoRA matrices $A, B$ get gradients. Gradient checkpointing recomputes layer activations in the backward pass to save memory.
- **Checked by tests** (`tests/test_train.py`): the trained part of each example is exactly the English + `<|im_end|>`; padding is right-sided; LoRA reaches every layer type; our loss equals Hugging Face's built-in loss.
- **"LoRA Without Regret"** (Thinking Machines, 2025; [blog](https://thinkingmachines.ai/blog/lora/), [TRL docs](https://huggingface.co/docs/trl/main/en/lora_without_regret)):
  - Apply LoRA to **all** layers, especially the MLPs. Attention-only LoRA underperforms even with matched parameter count.
  - The best LoRA learning rate is ~10× the full-fine-tuning optimum.
  - On small/medium SFT datasets LoRA matches full fine-tuning.
  - LoRA is less tolerant of very large batch sizes.
- **Qwen3.5-specific (verified on our model):** the usual target list `q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj` covers only the 6 full-attention layers plus the MLPs. **It misses all 18 Gated DeltaNet layers**, whose projections are named `in_proj_qkv, in_proj_z, in_proj_a, in_proj_b, out_proj`.
  - Community reports agree ([DeltaCoder card](https://huggingface.co/danielcherubini/Qwen3.5-DeltaCoder-9B/blob/main/README.md), [HF forum](https://discuss.huggingface.co/t/how-should-i-fine-tune-qwen3-5-4b-base-on-raw-novel-text-without-a-chat-qa-format/179431)); Unsloth's minimal example uses the standard list ([guide](https://unsloth.ai/docs/fr/modeles/qwen3.5/fine-tune)).
  - **Our choice: all linear layers.** At rank 16 that's **16.8M trainable parameters (0.9%)** vs 10.9M for the standard list.
- **Typical settings:** rank 16–64; LR ~1e-4–2e-4 with warmup and cosine decay; 1–3 epochs; bf16. Unsloth advises against 4-bit QLoRA for Qwen3.5.
- **Parameter count (the line `trainable params: 16,819,200 || all params: 1,898,644,288 || trainable%: 0.8859`):**
  - Base model, text-only: 1,881,825,088 parameters. 508,559,360 of them are the tied embedding / output table (248,320 × 2048).
  - LoRA adds $r(d_{in} + d_{out})$ per layer, with $r = 16$, on 186 layers, for 16,819,200 in total (0.89%):

    | Layer type (count) | $d_{in} \to d_{out}$ | LoRA params each | Total |
    |---|---|---|---|
    | MLP gate/up (24 each) | 2048 → 6144 | 131,072 | 6,291,456 |
    | MLP down (24) | 6144 → 2048 | 131,072 | 3,145,728 |
    | GDN in_proj_qkv (18) | 2048 → 6144 | 131,072 | 2,359,296 |
    | GDN in_proj_z, out_proj (18 each) | 2048 → 2048 | 65,536 | 2,359,296 |
    | GDN in_proj_a, in_proj_b (18 each) | 2048 → 16 | 33,024 | 1,188,864 |
    | Attention q (6) | 2048 → 4096 | 98,304 | 589,824 |
    | Attention k, v (6 each) | 2048 → 512 | 40,960 | 491,520 |
    | Attention o (6) | 2048 → 2048 | 65,536 | 393,216 |

  - Example: a full `up_proj` has 12,582,912 weights; its LoRA has 131,072 (~1%).
- **LoRA initialization (oral exam "initialization"):** $A$ is random (Kaiming-uniform in PEFT) and $B = 0$, so training starts exactly at the pretrained model. All other weights are frozen pretrained weights.

## 4. Evaluation practice

- There's no reliable automatic metric for proof explanations. BLEU/ROUGE against a reference reward wording, not correctness. The literature uses human ratings, LLM judges and back-translation (Herald).
- **LLM-judge biases and our mitigations:**
  - Position bias → judge both A/B orders.
  - Verbosity bias → record and report output lengths, and compare at similar lengths.
  - Self-preference → a judge from a different model family, and/or validate against human ratings.
  - Use judges as a scale-up of human ratings, after validation, not as a replacement.

## 5. Open considerations (from this research)

1. **Contamination:** Herald has been public since Oct 2024; Qwen3.5 (2026) may have seen the eval proofs' Herald English. State this in the report; a self-formalized gold set would be the only clean test.
2. **Self-preference:** Claude wrote the few-shot examples, so a Claude judge may favour outputs in that style. Decide the judge model with this in mind.
3. **Style conflict:** Herald's English is verbose and bullet-heavy, unlike our style guide. Fine-tuning might pull outputs toward the Lean's step-by-step route and lower understandability; state it as a hypothesis. (Since 2026-12-08 the second scale is Correctness, by any route, not faithfulness to the Lean.)
4. **Train vs test prompt:** recommended: train with the style-guide system prompt only, and use the few-shot examples at test time for both systems. *(Pending the student's decision.)*
5. **Target formatting:** normalize LaTeX delimiters in training targets (`\( \)` → `$ $`). *(Pending.)*
6. **Per-epoch metrics** (course requirement): train ≥2 epochs or evaluate at half-epochs; log validation loss to TensorBoard.
7. **Seeds:** one run per condition. If compute allows, repeat the main condition with a second seed to show run-to-run variance.
