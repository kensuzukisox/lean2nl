# Speaker notes: lean2nl (13:00, December 9)

**Plan for ~12 minutes.** If you need to save time, shorten the slides marked ⏩.
**Big picture in one line:** *I predicted fine-tuning would make proofs easier to read. My blinded ratings showed the opposite, and the reason is what the model learned to imitate.*

Bold numbers are the ones to say out loud.

---

## 1. Title (0:15)
- "I fine-tuned a 2-billion-parameter language model to translate Lean proofs into English proofs a student can follow, and tested whether it worked."

## 2. The problem (1:00)
- Lean is a proof assistant that is used nowadays for many frontier mathematics research: the computer checks every step. But a Lean proof is written for the computer: tactics like `rw`, plus library names.
- Left: a real Lean proof that a group is cyclic if some element's order equals the group's size. Right: the same proof in English, which I wrote.
- **Research question:** does fine-tuning make the English *more understandable*, *without making it less correct*?

## 3. Thesis and predictions (0:45)
- "I wrote down my thesis and predictions **before** seeing any results, in a frozen protocol."
- Thesis: fine-tuning on Lean–English pairs makes the proofs more understandable and no less correct, because it teaches (a) what Lean's tactic and library names mean in ordinary math, and (b) how to write a complete proof of sensible length.
- H1 (primary): understandability goes up. H2: correctness doesn't go down. H3: the fine-tuned proof is preferred.

## 4. Data (1:00) ⏩
- **Herald:** 44.5k pairs from Mathlib. The English was **written by an LLM**, step by step from the Lean. This matters later.
- **Human-written:** 1.4k pairs from blueprints (research projects like the Prime Number Theorem and FLT) and the Stacks Project.
- **Cleaning:** one LaTeX style for every target; dropped targets that don't render.
- **No leakage:** no training proof may be a near-copy of a test proof. Jaccard similarity of 3-grams ≥ 0.4 → removed (380 removed).
- **Splits:** 40k train (885 of them human-written), 582 validation, 50 rated by me, 240 judged by the LLM, 142 held-out blueprint proofs.

## 5. Architecture (1:00)
- Qwen3.5-2B: a **decoder-only** model (it predicts the next token from the tokens before it).
- **24 layers**, in a repeating pattern of 3 Gated DeltaNet layers + 1 attention layer, so 18 + 6.
- Every layer: pre-norm + residual, then a SwiGLU MLP.
- **Output:** at every position, a probability distribution over the **248,320-token vocabulary**. The LM head reuses the embedding matrix (tied weights).
- **Task type:** conditional generation (a translation), so decoder-only makes sense: Lean in, English out.
- **Initialization:** the pretrained weights stay frozen. Only the small LoRA matrices train.
- **Hidden size 2,048** = the length of the vector that represents each token between layers (the width, not the depth). Inside each MLP it briefly expands to 6,144, then comes back to 2,048. Each attention head works with 256-dimensional vectors.
- **SwiGLU**, pronounced "SWIG-loo" (Swish-gated linear unit): W_down( SiLU(W_gate·x) ⊙ W_up·x ). One branch gates the other.

## 6. Core equations I (1:00)
**SAY** (one line per breath):
1. Both layers let a token **use earlier tokens**.
2. **Attention:** the token's **query** is compared with every earlier token's **key**.
3. Softmax turns those scores into weights, and the output is a **weighted average of their values**.
4. The **mask** hides future tokens. **√d** keeps the scores from getting too large.
5. Attention is exact, but its cost grows with **length squared**.
6. **Gated DeltaNet** keeps a **memory matrix S** instead.
7. It stores a value under a key, and reads it back with **S times q**.
8. The **delta rule** *replaces* what's stored under a key, instead of piling on.
9. In fact, it's **one gradient-descent step** on ½‖Sk − v‖² at every token.
10. **α** slowly forgets old memory.
11. Its cost is **linear** in length, so the model uses **18 DeltaNet + 6 attention** layers.

**IF ASKED:**
- Check (with kᵀk = 1): Sₜkₜ = (1 − β)·old + β·new. So β = 1 fully overwrites.
- Gradient of ½‖Sk − v‖² is (Sk − v)kᵀ, so a gradient step is S − β(Sk − v)kᵀ = the delta rule.
- Grouped-query attention: 8 query heads share 2 key/value heads.

**SYMBOLS, attention:** softmax(QKᵀ/√d + M)·V, then W_o(O ⊙ σ(G))
- **t** = current position · **s** = an earlier position
- **Q, K, V** = queries / keys / values (one row per token): "what I look for" / "what I contain" / "what I hand over"
- **d** = head dimension (256)
- **M** = causal mask: 0 if s ≤ t, −∞ if s > t (future gets weight 0)
- **softmax** = scores → weights ≥ 0 that sum to 1
- **O** = output (weighted average of values)
- **G** = gate scores · **σ** = sigmoid (0 to 1) · **⊙** = entrywise product · **W_o** = output matrix

**SYMBOLS, Gated DeltaNet:** Sₜ = αₜ·Sₜ₋₁(I − βₜkₜkₜᵀ) + βₜvₜkₜᵀ, output oₜ = Sₜqₜ
- **Sₜ** = memory matrix after token t (one per head, 128×128)
- **qₜ, kₜ, vₜ** = query, key, value of token t (q, k have length 1)
- **αₜ** = forget gate (0 to 1) · **βₜ** = write strength (0 to 1)
- **I** = identity matrix · **kkᵀ** = outer product, picks out "direction k" · **vkᵀ** = writes v under key k
- **oₜ** = output: a lookup in memory with the query
- **A, c** = learned decay constants · **aₜ, bₜ, zₜ** = computed from the token · βₜ = σ(bₜ)
- **softplus**(x) = log(1 + eˣ) > 0, which keeps α between 0 and 1
- **SiLU**(x) = x·σ(x), the output gate · **RMSNorm** = rescale to a standard size · **W_out** = output matrix

## 7. Core equations II (1:00)
**SAY:**
1. **LoRA** freezes each weight matrix and learns a small **rank-16 correction, B times A**.
2. So only **0.9%** of the parameters train.
3. **B starts at zero**, so training begins **exactly at the pretrained model**.
4. The **loss** is the average **negative log-probability of the correct next token**.
5. It's computed over the **English tokens only**.
6. Minimizing it makes the reference proofs **as likely as possible**.
7. **AdamW** keeps a running average of each parameter's gradient: that's **momentum**.
8. It divides by the running size of the gradient, so **every parameter gets a sensible step size**.
9. The hats correct for the averages **starting at zero**.
10. The **learning rate** warms up over the first **3%** of steps.
11. Then it follows a **cosine curve down to zero**: big steps early, small steps at the end.

**IF ASKED:**
- r = 16, α = 32, so the scale is α/r = 2. 16.8M parameters across 186 weight matrices.
- Why not A = 0 too? Then both gradients would be 0 forever.
- −log p: p = 1 gives 0; p = 0.5 gives 0.69; p = 0.1 gives 2.3.
- Val loss 0.34 means the correct token gets about 0.71 probability.
- Peak LR 2·10⁻⁴; warmup is 59 of 1,986 steps.

**SYMBOLS, LoRA:** h = W₀x + (α/r)·BAx
- **x** = layer input · **h** = layer output · **W₀** = frozen pretrained matrix
- **A** (r × d_in, random at the start) and **B** (d_out × r, zero at the start) = the trainable correction
- **r** = rank 16 · **α** = scale 32 · **d_in, d_out** = the layer's input and output sizes
- **186 linear layers** = 186 *weight matrices*, not blocks: MLP 3×24 = 72, DeltaNet 5×18 = 90, attention 4×6 = 24. Each gets its own A, B. Not adapted: embedding/LM head, norms, DeltaNet's convolution and decay constants

**SYMBOLS, loss:** L(θ) = −(1/|𝒜|) · Σ over (i,t) in 𝒜 of log p_θ(y_{i,t+1} | y_{i,≤t})
- **θ** = trainable parameters (all the LoRA A, B)
- **i** = which example · **t** = position
- **𝒜** = set of answer positions (English only) · **|𝒜|** = how many (so it's an average)
- **y_{i,t}** = token at position t of example i · **y_{i,≤t}** = all tokens up to t
- **p_θ** = model's probability of the next token

**SYMBOLS, learning rate:**
- **s** = optimizer step · **η** = peak (2·10⁻⁴) · **ηₛ** = learning rate at step s
- **w** = warmup steps (59) · **T** = total steps (1,986)

**SYMBOLS, AdamW:**
- **gₛ** = gradient at step s
- **mₛ** = running average of gradients (momentum) · **vₛ** = running average of squared gradients
- **β₁ = 0.9, β₂ = 0.999** = how slowly the averages change
- **1 − βˢ** = bias correction (m and v start at 0) · **ε** = 10⁻⁸ (no division by 0)
- **θₛ** = parameters after step s

## 8. Tensor pipeline (1:00)
**SAY:**
1. Each pair becomes **one sequence of token IDs**: the prompt, the English, then an **end token**.
2. The **labels** are a copy of those IDs, with **−100 on the prompt**.
3. −100 means **"ignore"**, so the model only learns to **write the English and stop**.
4. We batch **2 examples**, padded on the right to the same length.
5. Pads get label −100 and attention mask 0.
6. The model only looks **left**, so real tokens never see the pads.
7. We **accumulate 8 batches**, for an effective batch of **16**.
8. In the forward pass, the IDs become **2,048-number vectors** and go through **24 layers**.
9. Position t **predicts token t + 1**.
10. We apply the output layer **only at answer positions**: 248,320 probabilities each.
11. Then cross-entropy. **Gradients only reach the LoRA matrices.**

**IF ASKED:**
- Shapes: (B, T) → (B, T, 2048) → (N_ans, 248,320).
- The output layer at every position would need ≈ 9 GB, hence answer positions only.
- Gradient checkpointing recomputes activations: same gradients, less memory.
- Code: encode(), collate(), answer_loss_sum() in train.py.

**SYMBOLS AND TERMS:**
- **input_ids** = token IDs of prompt + English + end token
- **labels** = a copy of input_ids, prompt replaced by −100
  - input_ids [812, 9051, 33, 4410, 6421, 479, 387, 248046]
  - labels [−100, −100, −100, −100, 6421, 479, 387, 248046]
  - Position 3 must predict label 4 (6421 = "Let")
- **−100** = ignore in the loss · **attention_mask** = 1 real token, 0 pad
- **<|im_end|>** = end token; predicting it teaches the model to stop
- **B** = 2 examples per forward pass · **T** = sequence length (the longest in the batch)
- **2048** = hidden size · **N_ans** = number of answer positions · **248,320** = vocabulary size
- **Batch terms:**
  - micro-batch = 2 examples at once;
  - accumulation = add the gradients of 8;
  - effective batch = 16 per update;
  - step = one update (993 per epoch);
  - epoch = one pass over all the data (2 epochs = 1,986 steps).
  - Same as a real batch of 16, because gradients add.

**SAME LETTER, DIFFERENT MEANING** (name the equation first!):
- **α:** DeltaNet forget gate αₜ · LoRA scale 32
- **β:** DeltaNet write strength βₜ · Adam's β₁, β₂
- **A:** DeltaNet decay constant · LoRA matrix A · 𝒜 = answer positions
- **B:** LoRA matrix · batch size
- **v:** value vector vₜ · Adam's vₛ
- **T:** total optimizer steps · sequence length
- **s, t:** positions in attention · step (s) and position (t) elsewhere

## 9. Experimental conditions (0:30) ⏩
- One recipe; **only the training data changes.**
- **0 vs 4 (base vs both)** is the main comparison, rated by me. **1 vs 2** asks whether it matters who wrote the English, at equal size (885 pairs each).
- Condition 3 (Herald-large) was dropped for time; that's a dated deviation.

## 10. Evaluation design (0:45)
- **Blinded:** I never knew which proof was A and which was B. The order was randomized and the key file stayed closed until I finished.
- 50 proofs, 10 per subject. I screened them in advance as ones I can judge.
- **Deviation:** for time, I rated understandability + preference; **correctness was rated by the LLM judge only.** It's dated and recorded.
- The LLM judge rated every pair in **both A/B orders**, to cancel its position bias. It had to agree with me (ρ ≥ 0.5, κ ≥ 0.4) to be trusted.

## 11. Baseline finding (0:30) ⏩
- The base model rambles: **10–26% of outputs hit the 1,536-token limit**, and unfinished ones often break the LaTeX.
- After fine-tuning: **30 → 9** limit hits on the 240-proof set.

## 12. Training curves (0:45)
- Left: validation loss. **Both** keeps improving (0.70 → 0.34). **Human-only overfits**: it goes back up, because 885 pairs seen twice is not enough.
- Right, on human-written references only: **both ≈ human-only (0.79 vs 0.77)**, while Herald-only gets *worse*.
- **Takeaway:** each model learns the style of its training text. Validation loss measures *resemblance to the reference style*, not quality.

## 13. Results (1:00): the key slide. Say it slowly.
- "39 pairs were rated; I skipped 11 where I couldn't judge the math. A skip removes the whole pair, so it doesn't favour either model."
- **Understandability: base 4.54, fine-tuned 3.85.** The difference is −0.69, and the 95% CI [−1.13, −0.26] excludes zero. **Wilcoxon p = 0.005.**
- **Preference: base 23, fine-tuned 4, 12 ties.**
- It was lower in **all five subjects**.
- **Verdict: my thesis is not supported. The effect went in the opposite direction.**

## 14. Why? (1:00)
- The judge saw the opposite: fine-tuned proofs were **more correct** (1.71 → 2.32) and preferred 31 to 15.
- But the judge **failed validation** against me: ρ = 0.41 and κ = 0.12. So its results are exploratory, by the rule I fixed in advance.
- **Explanation:** 94% of the training English is Herald, an LLM's line-by-line translation of the Lean. The "follows the Lean" tag went from **6% to 53%**.
  - So the model learned to **translate the Lean, not to explain the math.**
  - The judge rewards that as faithful and correct. A reader prefers the base model's freer, textbook-style proof.
  - Fine-tuned proofs are also longer: median 642 vs 410 tokens.

## 15. Ablation (0:45) ⏩
- At equal size (885 pairs), **Herald-matched beats human-only** on both of the judge's scales.
- Human-only was even worse than base: it overfit, and it writes very short proofs, sometimes looping or stopping early.
- "So the human data was too small to teach a style, and the large data taught the wrong style for a reader."

## 16. Limitations (0:30)
- One rater (me), 39 pairs.
- **Correctness was not checked by a person**, and the judge failed validation.
- The judge gives the *same* base outputs different correctness scores in different comparisons (1.36–1.55), so it is noisy.
- Mostly LLM-written training data; one seed per condition.
- **Future work:** training targets that *explain* (many more human-written proofs), separating data size from data style (Herald-large), and a human correctness check.

## 17. Summary (0:30)
- "My prediction was wrong, and the way it was wrong is informative: **fine-tuning learns the style of its targets.** The targets were Lean-following, LLM-written English, so the model learned to translate instead of to explain."
- "Thank you. Questions?"

---

# Questions you may get, and short answers

**Results**
- *Is p = 0.005 real with only 39 pairs?* Yes for this rater and this set. Wilcoxon signed-rank: take the 39 differences d_i = U_FT − U_base, drop zeros, rank |d_i|, then compare the rank-sum of positive vs negative differences to what you'd get if the signs were random. The CI also excludes 0. It's one rater, though, so it's not a population claim.
- *Bootstrap CI?* Resample the 39 pairs with replacement 10,000 times, recompute the mean difference each time, and take the 2.5th and 97.5th percentiles.
- *Why skip 11?* I could only skip when I couldn't judge the math itself. A hard-to-read proof got a 1, not a skip. Skipping drops both proofs of the pair, so it can't favour one model.
- *Why didn't you rate correctness?* Time. Checking every step of 100 proofs before today wasn't possible. I recorded it as a dated deviation, and it's the main limitation.
- *Could the judge be right and you wrong?* It measures something else. It rates *everything* ≈2.5/5 for understandability where I give ≈4.5, and it rewards following the Lean. Our agreement was low (κ = 0.12), so the judge isn't a substitute for a reader.
- *Cohen's κ?* (p_observed − p_chance)/(1 − p_chance): agreement beyond chance. 0 = chance level, 1 = perfect.
- *Spearman ρ?* Pearson correlation of the ranks: does the judge order the proofs the way I do?

**Training**
- *What does val loss 0.34 mean?* The average cross-entropy per answer token; perplexity e^0.34 ≈ 1.40. Roughly, the model is choosing between about 1.4 tokens on average.
- *Is the low loss overfitting?* No: it's on held-out validation data and still falling. Human-only *is* overfitting: its validation loss rose 0.68 → 0.71.
- *Why answer-only loss?* We want it to learn to *write the English*, not to reproduce the prompt, which is identical every time.
- *Why B = 0?* So training starts exactly at the pretrained model; the update grows from zero. (If both A and B were zero, the gradients would be zero and it couldn't learn; that's why A is random.)
- *Why LoRA on the DeltaNet projections?* 18 of the 24 layers are DeltaNet. A standard q/k/v/o list would only adapt the 6 attention layers.
- *Why warmup + cosine?* Warmup avoids big, noisy updates while Adam's moment estimates are still poor; cosine lowers the learning rate smoothly to settle at the end.
- *Why the same few-shot prompt for base and fine-tuned?* So the comparison is fair: the base model also knows the format, and fine-tuning can't win just by learning the output format.
- *Why thinking mode off?* The training targets contain no reasoning traces, and thinking adds thousands of tokens.

**Architecture**
- *Attention cost vs DeltaNet?* Attention compares every token with every earlier one: O(T²). DeltaNet keeps a fixed-size matrix state per head: O(T) in total, constant memory per step. The 6 attention layers keep exact long-range lookup.
- *What's the gate σ(G)?* A sigmoid computed from the input that scales each output dimension between 0 and 1, so the layer can switch parts of its output off.
- *Tied embeddings?* The output layer uses the same matrix as the input embedding (transposed), which saves 508M parameters.

**Code you may be asked to explain** (`experiment/train.py`)
- `encode()`: builds prompt + answer ids and sets labels to −100 on the prompt.
- `collate()`: right-pads a batch; pads get label −100 and attention mask 0.
- `answer_loss_sum()`: forward pass, shift by one, cross-entropy at answer positions only.
- `lr_at()`: warmup + cosine schedule (the formula on slide 7).
- `select_condition()`: picks the training data for each condition (Herald subsets are nested by one seeded shuffle).
- `evaluate()`: validation loss overall and split into human and Herald references.
