# Why the fine-tuning recipe looks the way it does

A study guide for the oral exam. For each part of the fine-tuning setup, it gives:
- **what** we do, with the math;
- **why** it fits *this* project;
- the **alternatives** and why we didn't use them;
- the **questions** you might get.

Every number is checked against `experiment/train.py`.

**The one idea that ties it together:** we do *supervised fine-tuning by maximum likelihood*. The model is trained to make the reference English as probable as possible. Everything else (LoRA, AdamW, the schedule, bf16, checkpointing) is about doing that **cheaply and stably on one GPU**. Section 13 explains why this one idea also explains our main result.

---

## 0. The whole recipe at a glance

| Part | Our choice | One-line reason |
|---|---|---|
| Model | Qwen3.5-2B, pretrained, frozen, bf16, thinking off | Already knows math + LaTeX; fits one GPU; reproducible |
| Task framing | Conditional generation (Lean in, English out) | Translation is exactly next-token prediction given the Lean |
| Prompt | The same few-shot prompt at training and test time | Train/test consistency; the fine-tuning effect isn't a prompting effect |
| Adapter | LoRA, $r=16$, $\alpha=32$, dropout 0.05, all 186 linear layers | 0.89% of the weights train; fits memory; reaches the DeltaNet layers |
| Loss | Token-level cross-entropy on the answer only (labels −100 on the prompt) | Maximum likelihood of the English, not of the prompt |
| Optimizer | AdamW, $\beta=(0.9, 0.999)$, $\epsilon=10^{-8}$, weight decay 0, grad clip 1.0 | Standard, robust, adaptive per-parameter steps |
| Schedule | Peak LR $2\cdot10^{-4}$, 3% linear warmup, cosine to 0 | Stable start, smooth finish; LoRA needs a ~10× higher LR than full fine-tuning |
| Batch | 2 per forward pass × 8 accumulation = 16 | Long sequences (≤4,608 tokens) only fit 2 at a time |
| Epochs | 2; final adapter chosen in advance | Enough passes; no tuning on validation |
| Memory tricks | bf16, gradient checkpointing, LM head only at answer positions | Makes 4.6k-token sequences fit in ~10–12 GB |

---

## 1. A pretrained model, not training from scratch

**What:** start from Qwen3.5-2B's pretrained weights and adapt them.

**Why it fits:**
- We have ~16k training pairs. A language model trained from scratch needs *billions* of tokens just to learn English, let alone mathematics and LaTeX.
- The pretrained model already knows group theory, analysis, LaTeX and (somewhat) Lean. Fine-tuning only has to teach the *mapping* and the *style*.

**Why Qwen3.5-2B specifically:**
- Recent, with open weights and strong math for its size.
- Small enough to train with LoRA on one Colab GPU (peak 9.9–12.3 GB), and to generate on a 24 GB Mac in ~10–35 s per proof.
- A larger model (e.g. 9B) would probably write better proofs, but training and generating 1,000+ outputs would not have fit in the time we had.

**Thinking mode off:**
- Our training targets are finished proofs, with no reasoning traces.
- Thinking would add thousands of tokens per answer and change the output format.

**If asked "is it a vision model?"** The checkpoint is `Qwen3_5ForConditionalGeneration` (vision + language). We load only the language part (`AutoModelForCausalLM`) and use it text-only.

---

## 2. The task as conditional language modelling

**What:** the input is a prompt containing the Lean proof $x$; the output is the English proof $y = (y_1, \dots, y_m)$. The model defines
$$p_\theta(y \mid x) = \prod_{t=1}^{m} p_\theta(y_t \mid x, y_{<t}),$$
and each factor is a softmax over the 248,320-token vocabulary.

**Why it fits:** translation is naturally "write the next word given the source and what you've written so far". A decoder-only model does this with a single network: the source and the target are one sequence, and causal masking stops each position from seeing the future.

**Alternative:** an encoder–decoder model (e.g. T5). It's also a good fit for translation, but there are no strong *recent* small ones that know Lean and LaTeX as well as current decoder-only models.

---

## 3. The same few-shot prompt at training and test time

**What:** every training example is
- the exact test-time prompt (style guide + your 2 worked examples + the Lean, about 1,800 tokens),
- followed by the reference English and the end token.

**Why it fits:**
- **Train/test consistency.** The model is trained under exactly the conditions it is tested in, so nothing shifts between training and use.
- **A fair comparison.** The base model gets the same prompt. So the fine-tuned model can't "win" just by learning the output format. The comparison isolates what the training data adds beyond a good prompt.

**Cost:** ~1,800 extra tokens per example, which means more compute. We avoid most of the memory cost by not computing output probabilities at prompt positions (section 9).

**Alternative:** train with a bare prompt ("Translate: <Lean>"). It's cheaper, but then base vs fine-tuned would differ in prompt *and* weights, which confounds the comparison.

---

## 4. Tokenization, label masking, padding, batching

**What** (`encode()` and `collate()` in `train.py`):
```
input_ids      = [ prompt tokens ............ ][ English tokens ... <|im_end|> ][ pad ... ]
labels         = [ -100 ........... -100     ][ English tokens ... <|im_end|> ][ -100 ... ]
attention_mask = [ 1 ............................................................ 1 ][ 0 ... ]
```
- **−100** is PyTorch's "ignore this position" value for cross-entropy. We put it on the prompt and on the padding.
- **The `<|im_end|>` token is trained too**, so the model learns *when to stop*. That matters, because the base model often doesn't stop (it hit the length limit on 10–26% of outputs).
- **Right padding:** each batch is padded to its longest example, with pads *after* the real tokens.
- **Shapes:** ids $(B,T)$ → embeddings $(B,T,2048)$ → 24 layers → hidden $(B,T,2048)$ → shift by one → LM head at answer positions only → logits $(N_{\text{ans}}, 248{,}320)$.

**Why right padding is safe:**
- The model is **causal**: position $t$ only sees positions $\le t$, in both attention (causal mask) and Gated DeltaNet (a left-to-right recurrence).
- So pads *after* the real tokens can never change a real token's output. Their labels are −100, so they add nothing to the loss.
- Left padding is only needed for *batched generation*, which we don't do (we generate one proof at a time).

**Why micro-batch 2 × 8 accumulation:**
- Examples are up to 4,608 tokens long, and only 2 fit in GPU memory at once.
- Accumulating gradients over 8 micro-batches gives the same gradient as one batch of 16 (up to dropout randomness), because gradients add.

**If asked "why 16?"** It's a common SFT batch size. It's large enough that the gradient isn't too noisy, and small enough to give many optimizer steps (993 per epoch for `both`). LoRA is reported to tolerate very large batches *less* well than full fine-tuning ("LoRA Without Regret", 2025).

---

## 5. The loss: answer-only cross-entropy (maximum likelihood)

**What:**
$$\mathcal L(\theta) = -\frac{1}{|\mathcal A|} \sum_{(i,t)\in\mathcal A} \log p_\theta\!\left(y_{i,t+1} \mid y_{i,\le t}\right),$$
where $\mathcal A$ is the set of answer-token positions in the whole effective batch of 16 examples.
- In code: the sum of the cross-entropy over all answer tokens of all 8 micro-batches, divided by the total number of answer tokens. So each micro-batch's loss is `loss_sum / n_answer` before `backward()`.
- The cross-entropy is computed in **float32** (`logits.float()`) for a numerically stable log-softmax over the 248k-way vocabulary.

**Why cross-entropy:**
- It is the **negative log-likelihood**, so minimizing it is **maximum-likelihood estimation**.
- Equivalently, it minimizes $\mathrm{KL}(p_{\text{data}} \,\|\, p_\theta)$ up to a constant (the entropy of the data):
$$\mathbb E_{p_{\text{data}}}[-\log p_\theta] = H(p_{\text{data}}) + \mathrm{KL}(p_{\text{data}} \,\|\, p_\theta).$$
  So the model is pushed to **reproduce the distribution of the reference English**: its content *and its style*.
- It is the standard, well-understood objective for language models. Its gradient with respect to the logits is simply $\text{softmax} - \text{one-hot}$.

**Why answer-only (labels −100 on the prompt):**
- The prompt is the same instructions every time. Training on it would waste capacity learning to recite the style guide, and it would dominate the loss (about 1,800 prompt tokens vs ~500 answer tokens).
- We want $p(\text{English} \mid \text{Lean})$, not $p(\text{prompt})$.

**Why average over tokens, not over examples:**
- Each token counts equally, so longer proofs contribute more tokens. This is the standard choice; it matches how perplexity is defined.
- Alternative: average per example first, so each proof counts equally. That would weight short proofs' tokens more heavily. Both are defensible; token-level is the convention.

**Teacher forcing and exposure bias** (good to know):
- In training, the model always sees the *true* previous tokens. In generation, it sees *its own* previous tokens.
- An early mistake can therefore compound, because the model never practised recovering from its own errors. This is one explanation of the **repetition loops** we saw in greedy decoding.

**Related metrics we log:**
- **Perplexity** $= e^{\mathcal L}$. Our final 0.339 → 1.40: roughly "as unsure as choosing among 1.4 equally likely tokens".
- **Token accuracy:** the share of answer tokens where the model's most likely token is the true next one (0.894).

---

## 6. LoRA: low-rank adapters

**What:** for each frozen weight matrix $W_0 \in \mathbb R^{d_{\text{out}} \times d_{\text{in}}}$,
$$h = W_0 x + \frac{\alpha}{r} B A x, \qquad A \in \mathbb R^{r \times d_{\text{in}}},\ B \in \mathbb R^{d_{\text{out}} \times r},\ r = 16,\ \alpha = 32.$$
Only $A$ and $B$ train. That's $r(d_{\text{in}}+d_{\text{out}})$ parameters per layer instead of $d_{\text{in}} d_{\text{out}}$. Summed over 186 layers, it comes to **16,819,200 (0.89%)**.

**Why LoRA fits this project:**
1. **Memory.** Full fine-tuning of 1.9B parameters with AdamW needs about 16 bytes per parameter: fp32 master weights 4, gradient 4, and Adam's $m$ and $v$ 8. That's ≈ 30 GB *before* activations, more than an L4's 24 GB. With LoRA, the optimizer state is for 16.8M parameters only (well under 1 GB). Our measured peak was 9.9–12.3 GB.
2. **The low-rank hypothesis.** Hu et al. (2021) found that the weight *change* needed to adapt a pretrained model to a task has low "intrinsic rank". We're not teaching new mathematics, only a new mapping and style, so a low-rank update is plausible.
3. **Less forgetting.** The pretrained weights never change, so the model can't drift far from what it knew. "LoRA learns less and forgets less" is a known trade-off.
4. **Tiny, swappable checkpoints.** Each adapter is ~67 MB. We train 3 conditions on one frozen base and can swap them at generation time, which guarantees the same base model in every comparison.
5. **Small data.** On small-to-medium SFT datasets, LoRA matches full fine-tuning ("LoRA Without Regret", 2025).

**Initialization ($A$ random, $B = 0$):**
- $B = 0$ means $BA = 0$, so **at step 0 the model is exactly the pretrained model**. Training starts from a known-good point, and the epoch-0 validation numbers are the base model's.
- $A$ is random (Kaiming-uniform) so that learning can start. If both were 0, then $\partial \mathcal L/\partial B \propto (\ldots) (Ax)^\top = 0$ and $\partial \mathcal L/\partial A \propto B^\top(\ldots) = 0$, and nothing would ever move.
- The asymmetry also explains the first step: only $B$ gets a non-zero gradient, then $A$ starts moving once $B \ne 0$.

**Why the scaling $\alpha/r$ (= 2):**
- The update is scaled by $\alpha/r$, so if you change the rank $r$, you don't have to re-tune the learning rate as much.
- It is a convenience factor, not a deep choice. $\alpha = 2r$ is a common default.

**Why rank 16:**
- Rank caps how much the adapter can learn. 16 is the typical range for SFT (16–64).
- For `both`, the training answers total a few million tokens; 16.8M adapter parameters is plenty of capacity for that.
- For the 885-pair runs it is *too much* capacity: human-only overfit (validation loss rose 0.68 → 0.71 in epoch 2).
- We didn't tune $r$; one recipe for all conditions keeps the comparison clean.

**Why all 186 linear layers, including Gated DeltaNet:**
- The usual target list (`q,k,v,o` + MLP) would only adapt the **6 attention layers** plus the MLPs, and leave the token-mixing in the **18 DeltaNet layers** untouched.
- Their projections have different names (`in_proj_qkv, in_proj_z, in_proj_a, in_proj_b, out_proj`). We checked the model and added them.
- Adapting the MLPs matters most ("LoRA Without Regret": attention-only LoRA underperforms).

**Why dropout 0.05:** a small dropout on the LoRA input path, as mild regularization. It's a common default and not tuned.

**Alternatives:**
- *Full fine-tuning:* doesn't fit in memory, forgets more, and gives 3.8 GB checkpoints.
- *QLoRA (4-bit base):* less memory, but quantization changes the base model's outputs (we need base and fine-tuned to come from the same precision), and it is advised against for Qwen3.5.
- *Prompt or prefix tuning:* fewer parameters, but usually weaker than LoRA for changing style and content.

---

## 7. The optimizer: AdamW

**What** (PyTorch defaults $\beta_1 = 0.9$, $\beta_2 = 0.999$, $\epsilon = 10^{-8}$; weight decay 0):
$$m_s = \beta_1 m_{s-1} + (1-\beta_1) g_s,\qquad v_s = \beta_2 v_{s-1} + (1-\beta_2) g_s^2,$$
$$\theta_s = \theta_{s-1} - \eta_s \frac{\hat m_s}{\sqrt{\hat v_s} + \epsilon},\qquad \hat m_s = \frac{m_s}{1-\beta_1^s},\ \hat v_s = \frac{v_s}{1-\beta_2^s}.$$

**Why it fits:**
- **One step size per parameter.** Dividing by $\sqrt{\hat v}$ normalizes each parameter's step by its typical gradient size. LoRA's $A$ and $B$ have very different gradient scales ($B$ starts at 0), and plain SGD would need careful per-matrix learning rates.
- **Momentum** ($m$) averages noisy mini-batch gradients.
- **Bias correction** ($\hat m, \hat v$): at the start, $m$ and $v$ are biased toward 0, because they were initialized at 0. Dividing by $1-\beta^s$ fixes this.
- It's the default optimizer for fine-tuning transformers, robust across tasks, so we don't spend time tuning it.

**Why "W" and weight decay 0:**
- AdamW *decouples* weight decay from the gradient step: $\theta \leftarrow \theta - \eta\lambda\theta$ separately, rather than adding $\lambda\theta$ to the gradient (Loshchilov & Hutter, 2019).
- We set $\lambda = 0$, a common choice for LoRA SFT. Decaying the adapters pulls the model back toward the base model, and with only 2 epochs and small adapters the effect would be small anyway.
- So in practice we run Adam. Say this honestly: it's a default, not a tuned value.

**Gradient clipping at 1.0:**
- If the global L2 norm of all LoRA gradients $\|g\| > 1$, rescale: $g \leftarrow g / \|g\|$.
- It protects against rare huge gradients (an unusual long example, or early training) that could throw the adapters far off. It costs nothing when gradients are normal.

**Optimizer state memory:** Adam stores $m$ and $v$ for each *trainable* parameter, so for LoRA that's 2 × 16.8M numbers. This is another reason LoRA fits on one GPU.

---

## 8. The learning-rate schedule: warmup + cosine

**What:** with peak $\eta = 2\cdot10^{-4}$, warmup $w$ = 3% of the $T$ total steps (59 of 1,986 for `both`; 3 of 112 for the small runs):
$$\eta_s = \begin{cases} \eta \cdot \frac{s+1}{w} & s < w \\[2pt] \frac{\eta}{2}\left(1 + \cos\frac{\pi (s-w)}{T-w}\right) & s \ge w \end{cases}$$

**Why warmup:** at the start, Adam's $v$ estimates are based on very few gradients, so the normalized step $\hat m/\sqrt{\hat v}$ can be large and erratic. Ramping the learning rate up over the first steps avoids a damaging jump before the statistics settle.

**Why cosine decay to 0:**
- It takes big steps while the loss is high and small steps at the end, so the weights *settle* instead of bouncing around a minimum.
- Cosine is smooth (no sudden drops) and has no extra hyperparameters.
- In our log the learning rate reaches ~$10^{-9}$ at step 1,980.

**Why $2\cdot10^{-4}$ (higher than full fine-tuning's ~$10^{-5}$):**
- LoRA's update starts at 0 and has far fewer parameters, so it needs larger steps to move the model meaningfully.
- Empirically, the best LoRA learning rate is ~10× the full-fine-tuning optimum ("LoRA Without Regret"). 1–2·10⁻⁴ is the standard range.

---

## 9. Memory and speed tricks (and why they don't change the maths)

- **bf16 weights:**
  - bfloat16 keeps float32's **8-bit exponent** (same range) with a 7-bit mantissa (less precision).
  - Unlike fp16, it doesn't overflow or underflow on large or tiny values, so no loss scaling is needed.
  - It halves memory vs fp32. The T4 GPU lacks fast bf16, which is why we avoided it.
- **Loss in fp32:** the log-softmax over 248k logits is done in float32 for accuracy.
- **Gradient checkpointing:**
  - Normally every layer's activations are stored for the backward pass.
  - Checkpointing stores fewer and *recomputes* the rest during backward: about 30% more compute for much less memory.
  - The gradients are mathematically identical.
- **LM head only at answer positions:**
  - Logits for every position would be $2 \times 4{,}600 \times 248{,}320$ floats ≈ 9 GB in fp32.
  - Prompt positions have label −100 anyway, so we apply the output layer only where it matters. That gives the same loss for a fraction of the memory.
- **`use_cache=False` in training:** the key/value cache only speeds up generation; in training it just costs memory.

---

## 10. Epochs, evaluation during training, and which adapter we test

- **2 epochs:**
  - For `both` (15,885 pairs), the second pass still helped a little (validation 0.348 → 0.339).
  - For the 885-pair runs, the second pass made human-only overfit.
  - We used one recipe for all conditions, so the comparison isn't tuned per condition.
- **The final adapter is evaluated, chosen in advance**, not the epoch with the best validation loss. Picking the best checkpoint by validation loss would mean using validation data for model selection. That's fine in general, but we fixed the choice beforehand to keep the protocol simple and unbiased.
- **What we log** (TensorBoard + `log.jsonl`):
  - training loss, learning rate, gradient norm and throughput every step;
  - validation loss 4× per epoch, split by human vs Herald references;
  - at epochs 0/1/2, generation checks on 16 fixed validation proofs (render failures, length, limit hits).
- **Seed 42, a new shuffle each epoch:** reproducible runs, and the resume logic can rebuild the exact data order.

---

## 11. Training data mixture

- **Conditions:** human (885 human-written pairs), herald_matched (885 Herald), both (15,000 Herald + 885 human).
- The Herald subsets come from **one seeded shuffle**, so herald_matched ⊂ herald_large. The conditions differ *only* in their data.
- **Why include Herald at all:** 885 human pairs is very little. Herald adds scale (a model that has seen 15k Lean→English mappings has learned the vocabulary).
- **The risk** (noted in `docs/RESEARCH_NOTES.md` *before* training, under "style conflict"): Herald's English is an LLM's step-by-step paraphrase of the Lean. Training on 94% Herald could pull outputs toward the Lean's route and lower understandability. **This is what we observed.**

---

## 12. Decoding (how outputs were generated)

- **Greedy decoding** (always take the most likely token), max 1,536 new tokens, the same for every system.
- **Why greedy:** it's deterministic and reproducible, so the same model and prompt give the same output. Comparisons aren't confounded by sampling luck.
- **Cost:** greedy decoding is prone to **repetition loops**, since the most likely continuation of a repeated line is often the same line. We saw this (e.g. 13 runaway loops for herald_matched).
- **Alternatives:** sampling with temperature or a repetition penalty reduces loops, but adds randomness. It would need several samples per proof to be fair.

---

## 13. How the theory explains the result

- **Maximum likelihood trains the model to imitate its targets.** In KL terms (section 5), it pulls $p_\theta$ toward the distribution of the *reference English*: its content **and its style**.
- The objective has **no term for "understandable to a student"**. The only way understandability enters is through the targets.
- 94% of `both`'s targets are Herald's Lean-following English. So the model became more Lean-following: the judge's "follows the Lean: yes" went from **6% to 53%**.
- The validation curves show the same thing: each model drifts toward its own data's style (Herald-only gets *worse* on human-written references, 1.13 → 1.27).
- The LLM judge rewards faithfulness to the Lean (higher correctness). You, rating readability, preferred the base model (4.54 vs 3.85, p = 0.005).

**So the recipe worked as designed: it learned the targets. The targets were the wrong ones for the goal.**

**What would fix it** (future work, and good answers to "what would you do differently?"):
1. **Better targets:** many more human-written, explanation-style proofs (textbooks, blueprints), or rewriting Herald's English into textbook style first.
2. **Optimize the goal directly:** use preference data (your A/B choices are exactly this) with **DPO** or RLHF-style training, so the objective includes "the reader preferred this".
3. **Separate size from style:** train Herald-large (condition 3) to see how much is due to data size and how much to style.

---

## 14. Quick-fire Q&A

- **Why not train the whole model?** Memory (~30 GB of optimizer state and gradients), more forgetting, huge checkpoints, and LoRA matches it on SFT of this size.
- **What does $B = 0$ buy you?** Step 0 = the exact pretrained model. Training starts from a known-good point, and the epoch-0 metrics are the baseline.
- **Why not $A = 0$ too?** Then both gradients are 0 forever: $\nabla_B \propto Ax = 0$ and $\nabla_A \propto B^\top(\cdot) = 0$.
- **Why mask the prompt?** We want $p(\text{English} \mid \text{Lean})$. The prompt is constant and would dominate the loss.
- **Why is right padding OK?** Causal model: real tokens never see later pads, and pads have label −100.
- **Gradient accumulation = a bigger batch?** Yes. Gradients add, and we divide by the total number of answer tokens of all 8 micro-batches, so it equals one batch of 16 (up to dropout randomness).
- **Why warmup?** Adam's variance estimate is unreliable for the first few steps, so a small learning rate prevents a bad early jump.
- **Why cosine?** Big steps early, small steps late (settling), smooth, no extra knobs.
- **Why is the LR 2e-4 and not 1e-5?** LoRA updates start at 0 and are low-rank, so they need larger steps; empirically ~10× the full-fine-tuning learning rate.
- **Why weight decay 0?** A common LoRA default. Decay would pull the adapters toward 0 (the base model), with little effect over 2 epochs. Not tuned.
- **Why clip at 1?** It protects against rare gradient spikes and does nothing otherwise.
- **bf16 vs fp16?** bf16 has fp32's exponent range, so no overflow and no loss scaling.
- **Does gradient checkpointing change the gradients?** No. It recomputes activations instead of storing them: same maths, more compute, less memory.
- **Is low validation loss good?** It means the model predicts the *reference style* well. It is not a measure of proof quality, which is why we needed human ratings.
- **Why did human-only overfit and both didn't?** 885 examples vs 15,885 with the same 16.8M-parameter adapter: far more capacity per example, so it starts memorizing in epoch 2.
- **If the objective imitates targets, why did correctness go up (per the judge)?** Herald targets are faithful to the Lean statement and its steps. Imitating them makes the model state the right theorem and follow valid steps more often, which the judge counts as correct, but the result reads less like a textbook proof.
