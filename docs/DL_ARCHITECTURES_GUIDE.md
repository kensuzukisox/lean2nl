# Deep learning architectures: a study guide

For interview and exam questions. Each architecture follows one pattern:
- **Built for:** the problem it was designed to solve.
- **Core idea:** the mechanism, with the key equation.
- **Why it's good at that:** its *inductive bias*, i.e. the assumption about the data that is built into the architecture.
- **Weaknesses**, and **what replaced it**.
- **Classic questions**, with short answers.

Links to our project (Qwen3.5-2B) are marked ★.

> **The concept that answers half of all architecture questions: inductive bias.**
> - Every architecture bakes in assumptions about the data. CNNs assume nearby pixels matter together and the same pattern can appear anywhere. RNNs assume data arrives in order. GNNs assume no node ordering.
> - **Strong biases learn from less data, but cap what can be learned. Weak biases (Transformers) need more data, but scale further.**
> - "Why does X beat Y on Z?" is usually: X's bias matches Z, or Z has enough data that Y's flexibility wins.

---

## Part 0. Foundations you'll be asked about anyway

### Perceptron and MLP (multi-layer perceptron)
- **Built for:** learning a function from inputs to outputs, e.g. classification.
- **Core idea:** a layer is $h = \sigma(Wx + b)$; stack layers. Without the nonlinearity $\sigma$, stacked layers collapse into one linear map ($W_2 W_1 = W$).
- **Universal approximation** (Cybenko 1989, Hornik 1991): one hidden layer, wide enough, can approximate any continuous function on a compact set. It says nothing about how *many* units are needed or whether training *finds* them. Depth makes many functions exponentially cheaper to represent.
- **Weakness:** no structure, every input connects to everything. For a 224×224×3 image, one hidden unit has 150k weights. It ignores that pixels next to each other are related, so it needs huge data and overfits.

### Backpropagation and gradient descent
- **Backprop** (Rumelhart, Hinton, Williams 1986) is the chain rule, applied efficiently from the output back to the input: each layer receives $\partial\mathcal L/\partial h$ and passes back $\partial\mathcal L/\partial x = J^\top \partial\mathcal L/\partial h$. The cost is about 2× the forward pass.
- **SGD:** $\theta \leftarrow \theta - \eta \nabla\mathcal L$ on mini-batches. The noise helps it escape sharp minima and is cheap.
- **Momentum** averages past gradients. **Adam** = momentum + per-parameter scaling by $\sqrt{\text{running mean of } g^2}$. **AdamW** decouples weight decay. ★ We use AdamW; see `FINETUNING_RATIONALE.md`.

### Vanishing and exploding gradients (the central problem of deep nets)
- The gradient through $L$ layers is a product of $L$ Jacobians. If their norms are typically < 1 it shrinks exponentially (vanishes); if > 1 it blows up (explodes).
- **Fixes, and the architectures they produced:**
  - ReLU instead of sigmoid/tanh: no saturation for positive inputs.
  - Careful initialization: Xavier/Glorot, He/Kaiming, which keep the activation variance constant across layers.
  - Normalization layers: BatchNorm, LayerNorm.
  - **Residual connections** (ResNet): $y = x + F(x)$ gives $\partial y/\partial x = I + \partial F/\partial x$. The identity term is a "gradient highway".
  - **Gating** (LSTM): an additive cell-state update.
  - **Gradient clipping** (for explosions). ★ We clip at norm 1.

### Activations
| Activation | Formula | Notes |
|---|---|---|
| Sigmoid | $1/(1+e^{-x})$ | Output in (0, 1); saturates, so gradients vanish. Now used for **gates** and probabilities |
| tanh | $\frac{e^x-e^{-x}}{e^x+e^{-x}}$ | Zero-centred; still saturates. Classic RNNs |
| ReLU | $\max(0,x)$ | Cheap, no saturation for $x>0$; "dead ReLU" if it's always negative |
| GELU / SiLU (Swish) | $x\Phi(x)$ / $x\sigma(x)$ | Smooth ReLUs; standard in Transformers |
| SwiGLU | $\mathrm{SiLU}(W_g x) \odot W_u x$ | Gated MLP; ★ used in Qwen's MLP |
| Softmax | $e^{z_i}/\sum_j e^{z_j}$ | Turns scores into a probability distribution (classification, attention) |

### Normalization
- **BatchNorm** (2015): normalizes each feature using the *batch's* mean and variance, then rescales ($\gamma, \beta$).
  - Great for CNNs: it allows higher learning rates and has a regularizing effect.
  - Problems: it depends on the batch size, uses different behaviour at train and test time (running averages), and is awkward for variable-length sequences.
- **LayerNorm** (2016): normalizes across the features of *one* example or token. It doesn't depend on the batch, so it's the standard in RNNs and Transformers.
- **RMSNorm:** LayerNorm without subtracting the mean, $x/\mathrm{RMS}(x) \cdot \gamma$. Cheaper and works as well. ★ Qwen uses RMSNorm.
- **Pre-norm vs post-norm:** the original Transformer normalized *after* the residual add. Modern models normalize *before* each sublayer ($h + F(\mathrm{Norm}(h))$), which trains more stably when deep. ★ Qwen is pre-norm.

### Regularization (reducing overfitting)
- Dropout (randomly zeroing units: an implicit ensemble), weight decay (an L2 penalty), data augmentation, early stopping, more data, smaller models.
- **Overfitting signature:** training loss keeps falling while validation loss rises. ★ Our human-only run: validation 0.68 → 0.71 in epoch 2.

### Embeddings and tokenization
- **Embedding:** a lookup table that maps a discrete token to a learned vector ($E \in \mathbb R^{V\times d}$).
- **word2vec** (2013): learns word vectors by predicting context words (skip-gram) or the word from its context (CBOW). Famous for king − man + woman ≈ queen. These are *static* vectors: "bank" gets one vector whatever the sentence.
- **Contextual embeddings** (ELMo, BERT, GPT): a token's vector depends on the whole sentence.
- **Subword tokenization** (BPE, WordPiece, SentencePiece): it splits rare words into pieces, so there are no unknown words and the vocabulary stays fixed (≈30k–250k). ★ Qwen's vocabulary has 248,320 tokens.

---

## Part 1. CNNs: convolutional neural networks

**Built for:** images and other grid data (audio spectrograms, some time series). LeNet-5 (LeCun 1998) read handwritten digits. **AlexNet** (2012) won ImageNet by a large margin (top-5 error ~15% vs ~26%) and started the deep learning era: ReLU, dropout, GPUs, data augmentation.

**Core idea:** slide a small learned filter (kernel) over the image. Each output is a dot product between the kernel and a local patch:
$$y_{i,j,c'} = b_{c'} + \sum_{u,v,c} K_{u,v,c,c'}\, x_{i+u,\,j+v,\,c}.$$
- **Output size:** $\lfloor (W - K + 2P)/S \rfloor + 1$ (W input width, K kernel, P padding, S stride).
- **Parameters per layer:** $K \times K \times C_{\text{in}} \times C_{\text{out}}$ (+ $C_{\text{out}}$ biases). It is **independent of the image size**.
- **Pooling** (max/average) downsamples. It adds a little invariance to small shifts and enlarges the **receptive field**.
- A typical stack: conv → ReLU → (norm) → pool, repeated; then global pooling → fully connected → softmax.

**Why it's good at images (inductive biases):**
1. **Locality:** nearby pixels form edges and textures, so each unit only looks at a small window.
2. **Weight sharing:** the same edge detector is useful everywhere, so one kernel is reused at every position. That means far fewer parameters, and **translation equivariance**: shift the input and the feature map shifts the same way.
3. **Hierarchy:** depth composes features: edges → textures → parts → objects. The receptive field grows with depth.

**Milestones:**
- **VGG** (2014): only 3×3 convolutions, stacked deep. Two 3×3 layers see 5×5 with fewer parameters and more nonlinearity.
- **GoogLeNet/Inception** (2014): parallel filter sizes; 1×1 convolutions to reduce channels.
- **ResNet** (2015): residual connections allowed 152+ layers. It fixed the "degradation problem": deeper plain nets trained *worse*. Before ResNet you couldn't go much deeper than ~20–30 layers.
- **1×1 convolution:** mixes channels at each pixel, like a per-pixel MLP. Used to cut channels cheaply.
- U-Net (segmentation: encoder-decoder with skip connections; also the backbone of diffusion models); YOLO / Faster R-CNN (detection).

**Weaknesses:**
- Long-range relations need many layers.
- Not rotation- or scale-invariant by design (augmentation helps).
- Fixed grid input only.

**What came next:** Vision Transformers (Part 5) with enough data. Modern ConvNets (ConvNeXt) show CNNs remain competitive when modernized.

**Classic questions:**
- *Why fewer parameters than an MLP?* Locality + weight sharing; parameters don't depend on image size.
- *Equivariance vs invariance?* Equivariant: the output moves with the input (convolution). Invariant: the output doesn't change (pooling or global pooling gives approximate invariance).
- *What does a 1×1 convolution do?* Channel mixing and dimensionality reduction.
- *Why did ResNet work?* The identity shortcut makes it easy to learn "do nothing" ($F = 0$) and gives a direct gradient path.

---

## Part 2. RNNs, LSTMs, GRUs: recurrent networks

**Built for:** sequences of variable length (text, speech, time series), where order matters and the input length isn't fixed.

### Vanilla RNN
**Core idea:** carry a hidden state through time, with the **same weights at every step**:
$$h_t = \tanh(W_h h_{t-1} + W_x x_t + b),\qquad y_t = W_y h_t.$$
- **Inductive bias:** sequential order, and the same rule at every time step (weight sharing across time, as CNNs share across space).
- **Training:** backpropagation through time (BPTT), i.e. unroll the loop and backprop through it.
- **Weakness:** the gradient from step $t$ to step $t-k$ is a product of $k$ Jacobians $\prod W_h^\top \mathrm{diag}(\tanh')$, so it **vanishes or explodes**. In practice it can't learn dependencies more than ~10–20 steps apart. It is also **sequential**: step $t$ needs step $t-1$, so it can't be parallelized over time on a GPU.

### LSTM (Hochreiter & Schmidhuber 1997)
**Core idea:** add a **cell state** $c_t$, updated *additively* and controlled by gates (sigmoids in (0, 1)):
$$f_t = \sigma(\cdot),\ i_t = \sigma(\cdot),\ o_t = \sigma(\cdot),\ \tilde c_t = \tanh(\cdot)$$
$$c_t = f_t \odot c_{t-1} + i_t \odot \tilde c_t, \qquad h_t = o_t \odot \tanh(c_t).$$
- **Why it fixes vanishing gradients:** $\partial c_t/\partial c_{t-1} = f_t$ (elementwise). With the forget gate near 1, the gradient flows unchanged across many steps (the "constant error carousel"). That's the same idea as a residual connection, in time.
- **Gates:** forget (what to erase), input (what to write), output (what to expose).

### GRU (Cho et al. 2014)
- A simpler LSTM with 2 gates (update and reset) and no separate cell state. It has fewer parameters and often performs about the same.

### Seq2seq (Sutskever et al. 2014) and the bottleneck problem
- **Encoder–decoder:** an encoder RNN reads the whole input into one vector; a decoder RNN generates the output from it. This was the start of neural machine translation.
- **The bottleneck:** the *entire* source sentence has to fit into one fixed-size vector, and quality drops for long sentences. **That problem led directly to attention.**
- **Teacher forcing:** during training the decoder is fed the *true* previous token, not its own prediction. It's fast and stable, but causes **exposure bias**: at test time it sees its own mistakes for the first time. ★ We train the same way (standard maximum-likelihood fine-tuning).

**What replaced RNNs:** Transformers, which parallelize over the sequence and connect any two positions directly. RNN *ideas* came back in linear attention and state-space models (Part 8). ★ Qwen3.5's Gated DeltaNet layers are a modern RNN.

**Classic questions:**
- *Why do vanilla RNNs struggle with long dependencies?* Repeated Jacobian products make the gradient vanish or explode.
- *How does LSTM help?* The additive cell update; the forget gate controls the gradient flow.
- *Why aren't RNNs used for LLMs anymore?* There is no parallelism over time in training, and they're weak at long-range recall.

---

## Part 3. Attention

**Built for:** fixing the seq2seq bottleneck. **Bahdanau et al. (2014)** let the decoder look back at *all* encoder states, weighted by relevance, at every output step. It learns a soft **alignment** between source and target words.

**Core idea (general form):** a **query** asks "what am I looking for?"; each **key** says "what do I contain?"; each **value** is "what I'll give you". Then
$$\text{weights} = \mathrm{softmax}(\text{score}(q, k_j)), \qquad \text{output} = \sum_j \text{weight}_j\, v_j.$$
The output is a **content-based weighted average**: which positions to read from is decided by the data, not fixed by distance.

**Scaled dot-product attention** (the Transformer's version):
$$\mathrm{Attention}(Q,K,V) = \mathrm{softmax}\!\left(\frac{QK^\top}{\sqrt{d_k}} + M\right)V.$$
- **Why $\sqrt{d_k}$:** if the entries of $q$ and $k$ have variance 1, then $q\cdot k$ has variance $d_k$. Large scores saturate the softmax (almost one-hot), which makes gradients tiny. Dividing by $\sqrt{d_k}$ restores variance 1.
- **Mask $M$:** $-\infty$ at the positions that aren't allowed. A **causal mask** hides future tokens for generation; a **padding mask** hides pads.
- **Self-attention:** Q, K, V all come from the same sequence (tokens attend to each other). **Cross-attention:** Q from one sequence (e.g. the decoder), K and V from another (e.g. the encoder or an image).
- **Multi-head:** run $h$ attentions in parallel with different learned projections, then concatenate. Each head can track a different relation (syntax, coreference, position, ...).
- **Cost:** $O(n^2 d)$ time and $O(n^2)$ memory for the score matrix. **Quadratic in the sequence length**, which is the main weakness.
- **Variants:** multi-query and **grouped-query attention** (several query heads share one K/V head, which shrinks the KV cache; ★ Qwen: 8 query heads, 2 KV heads); FlashAttention (the same maths, computed in tiles so the $n\times n$ matrix is never stored in slow memory).

**Classic questions:**
- *What problem did attention solve?* The fixed-vector bottleneck in seq2seq.
- *Why scale by $\sqrt{d_k}$?* To keep the softmax out of saturation (the variance argument above).
- *Is attention permutation-invariant?* Self-attention without positions is **permutation-equivariant**: shuffle the inputs and the outputs shuffle the same way. So order must be injected through positional information.

---

## Part 4. The Transformer (Vaswani et al. 2017, "Attention Is All You Need")

**Built for:** machine translation, *without recurrence*, so training parallelizes over the whole sequence.

**Core idea:** a stack of blocks, each with
1. **Multi-head self-attention:** mixes information *across tokens*;
2. a **position-wise feed-forward network (MLP):** processes *each token* independently, $\mathrm{FFN}(x) = W_2\,\mathrm{ReLU}(W_1x)$, usually 4× wider in the middle;
3. a **residual connection + LayerNorm** around each.

The original had an **encoder** (bidirectional self-attention) and a **decoder** (causal self-attention + cross-attention to the encoder).

**Positional information** (attention alone ignores order):
- Sinusoidal encodings (the original): fixed sines and cosines of different frequencies, added to the embeddings.
- Learned absolute positions (BERT, GPT-2).
- **RoPE** (rotary): rotates q and k by position-dependent angles, so $q\cdot k$ depends on the *relative* position. ★ Standard in modern LLMs including Qwen.

**Why Transformers won:**
1. **Parallel training:** all positions are computed at once, unlike RNNs, so they use GPUs fully.
2. **Short paths:** any two tokens interact in *one* layer (path length O(1) vs O(n) in an RNN), so long-range dependencies are easy to learn.
3. **Scaling:** performance keeps improving predictably with more data, parameters and compute (scaling laws, Part 6).
4. **General:** a weak inductive bias means the same architecture works for text, images (ViT), audio, proteins, and more.

**Weaknesses:** quadratic cost in the sequence length; a weak inductive bias means it needs lots of data; the KV cache grows linearly during generation.

**The three families** (know this table):
| Family | Attention | Pretraining objective | Good at | Examples |
|---|---|---|---|---|
| **Encoder-only** | Bidirectional (sees left + right) | Masked language modelling | *Understanding*: classification, NER, retrieval embeddings | BERT, RoBERTa |
| **Decoder-only** | Causal (sees left only) | Next-token prediction | *Generation*, in-context learning, general assistants | GPT, LLaMA, ★ Qwen |
| **Encoder–decoder** | Bidirectional encoder + causal decoder with cross-attention | Span corruption / seq2seq | Input→output tasks: translation, summarization | Original Transformer, T5, BART |

**Classic questions:**
- *Why do Transformers need positional encodings?* Self-attention is permutation-equivariant.
- *What does the FFN do vs attention?* Attention moves information *between* tokens; the FFN transforms information *within* a token. It's often described as where much of the "knowledge" is stored.
- *Why residual connections + LayerNorm?* Stable gradients through deep stacks; normalization keeps activations in range.
- *Complexity of self-attention?* $O(n^2 d)$.

---

## Part 5. Pretrained language and vision models

### BERT (Devlin et al. 2018)
- **Built for:** general-purpose language *understanding*. Pretrain once on unlabeled text, then fine-tune cheaply for many tasks.
- **Architecture:** a Transformer **encoder**, so every token sees the whole sentence (**bidirectional context**).
- **Pretraining:**
  - **Masked language modelling (MLM):** pick 15% of tokens and predict them. Of those, 80% are replaced by `[MASK]`, 10% by a random token and 10% left unchanged, so the model can't rely on seeing `[MASK]`.
  - **Next-sentence prediction (NSP):** later shown to be of little use; RoBERTa dropped it and trained longer on more data.
- **Usage:** add a small head. Use the `[CLS]` token's vector for sentence classification, per-token vectors for tagging (NER), start and end positions for extractive QA.
- **Why good:** bidirectional context gives rich representations for understanding. Transfer learning made strong NLP possible with small labeled datasets.
- **Weakness:** it is **not a natural generator**. It wasn't trained to predict the next token left to right, and MLM predicts masked tokens *independently*.
- **Classic question:** *why can't you just use BERT to write text?* Its training objective isn't left-to-right generation; decoder-only models are.

### GPT and large language models (LLMs)
- **Built for:** modelling text itself, $p(x_1,\dots,x_n) = \prod_t p(x_t\mid x_{<t})$, with a decoder-only Transformer. Any task can be phrased as text continuation.
- **The evolution:**
  - **GPT-1 (2018):** pretrain, then fine-tune.
  - **GPT-2 (2019):** larger; some tasks work *zero-shot* from the prompt alone.
  - **GPT-3 (2020, 175B):** **in-context (few-shot) learning**. Put examples in the prompt and the model does the task *without any weight updates*. ★ Our prompt has 2 worked examples: few-shot prompting.
- **Scaling laws:** loss falls as a power law in parameters, data and compute (Kaplan et al. 2020). **Chinchilla** (Hoffmann et al. 2022): for a fixed compute budget, train a smaller model on more data, about 20 tokens per parameter for compute-optimal training.
- **From base model to assistant:**
  1. **Pretraining:** next-token prediction on trillions of tokens. The result knows a lot, but only continues text.
  2. **Supervised fine-tuning (SFT) / instruction tuning:** train on (instruction, good answer) pairs. ★ What we did, with LoRA, on (Lean, English) pairs.
  3. **Preference alignment:**
     - **RLHF** (InstructGPT 2022): train a reward model from human preference comparisons, then optimize the LLM with reinforcement learning (PPO), with a KL penalty to stay near the SFT model.
     - **DPO** (2023): the same goal directly from preference pairs, with no reward model and no RL loop. ★ The natural next step for our project: your A/B preferences are exactly DPO training data.
  4. **Reasoning models:** trained (often with RL on checkable answers) to "think" in long chains before answering. ★ Qwen3.5 has a thinking mode; we turned it off.
- **Inference concepts:**
  - **KV cache:** store past keys and values so each new token costs O(n) instead of recomputing everything.
  - **Decoding:** greedy (★ ours: deterministic, but prone to repetition loops), beam search, temperature sampling, top-k, top-p (nucleus).
  - **Context window:** the maximum number of tokens it can attend to.
- **Parameter-efficient fine-tuning:** LoRA (★ ours), adapters, prefix/prompt tuning, QLoRA (LoRA on a 4-bit quantized base).
- **Known weaknesses:**
  - hallucination (fluent but false text, since the objective rewards *plausible*, not *true*);
  - exposure bias and repetition;
  - quadratic attention cost;
  - knowledge frozen at the training cutoff;
  - imitating the training distribution's style. ★ Exactly what happened to us: fine-tuning on Lean-following English made the outputs Lean-following.

### T5 (Raffel et al. 2019)
- An encoder–decoder where **every task is text-to-text** ("translate English to German: …", "summarize: …").
- Pretrained with **span corruption**: mask contiguous spans and generate them.
- Strong for input→output tasks; the encoder–decoder split is natural for translation.

### Vision Transformer, ViT (Dosovitskiy et al. 2020)
- **Built for:** testing whether a plain Transformer, with no convolutions, can do vision.
- **Core idea:** cut the image into 16×16 **patches**, flatten and linearly embed each one as a token, add position embeddings and a `[CLS]` token, then run a standard Transformer encoder.
- **Key finding:** with *small* data, ViT loses to CNNs (weaker inductive bias, no locality or weight-sharing prior). With *very large* data (hundreds of millions of images) it matches or beats them. This is **"inductive bias vs data" in one experiment.**
- Global attention from layer 1 means any patch can relate to any other immediately.

### CLIP (Radford et al. 2021)
- **Built for:** learning visual concepts from natural-language supervision (400M image–caption pairs from the web).
- **Core idea:** an image encoder and a text encoder, trained **contrastively** (InfoNCE loss). In a batch of $N$ pairs, maximize the similarity of the $N$ matching image–text pairs and minimize it for the $N^2 - N$ mismatched ones.
- **Why good:** **zero-shot classification**. Embed "a photo of a {class}" for each class and pick the most similar to the image. No task-specific training needed. Also the standard vision encoder for VLMs.

### Vision-language models (VLMs)
- **Built for:** reasoning over images *and* text together (describe an image, answer questions about a chart, read documents).
- **The common recipe** (LLaVA, 2023):
  1. a **vision encoder** (ViT/CLIP) turns the image into patch vectors;
  2. a **projector** (a small MLP) maps them into the LLM's embedding space;
  3. the projected vectors are inserted as "image tokens" in the LLM's input, and the LLM does the rest.
  - Train the projector first, then fine-tune on visual instruction data.
- **Alternative: cross-attention** (Flamingo, 2022). The LLM's layers attend to image features through added cross-attention layers.
- **Why it works:** the LLM already has language and reasoning; the vision encoder already has visual concepts aligned with language (CLIP). The projector is a "translator" between the two representation spaces.
- ★ **Why our checkpoint is a VLM:** Qwen3.5 is natively multimodal (`Qwen3_5ForConditionalGeneration`). We load only the language model (`AutoModelForCausalLM`) and use it text-only.

---

## Part 6. Generative models (beyond language models)

### Autoencoders and VAEs (variational autoencoders)
- **Autoencoder:** encoder → small **bottleneck** code $z$ → decoder, trained to reconstruct the input. It learns compression and features. But its latent space has gaps, so you can't sample new data from it reliably.
- **VAE** (Kingma & Welling 2013): make the code probabilistic, $q_\phi(z\mid x) = \mathcal N(\mu, \sigma^2)$, and maximize the **ELBO**:
$$\log p(x) \ge \mathbb E_{q(z|x)}[\log p(x\mid z)] - \mathrm{KL}\big(q(z\mid x)\,\|\,p(z)\big).$$
  The first term is reconstruction; the KL term keeps codes near $\mathcal N(0, I)$, so the latent space is smooth and you can **sample** new data.
- **Reparameterization trick:** write $z = \mu + \sigma\odot\epsilon$ with $\epsilon\sim\mathcal N(0,I)$, so the sampling step is differentiable with respect to $\mu$ and $\sigma$.
- **Weakness:** samples tend to be blurry (from the Gaussian likelihood or L2 loss).

### GANs (generative adversarial networks; Goodfellow et al. 2014)
- **Core idea:** a **generator** $G(z)$ makes fakes; a **discriminator** $D$ tells real from fake. They play a minimax game:
$$\min_G \max_D\ \mathbb E_x[\log D(x)] + \mathbb E_z[\log(1 - D(G(z)))].$$
- **Why good:** very sharp, realistic images (StyleGAN), and one fast forward pass to sample.
- **Weaknesses:**
  - **unstable training** (two networks chasing each other);
  - **mode collapse:** the generator produces only a few kinds of output that fool $D$;
  - no likelihood to evaluate.
- Largely replaced by diffusion models for image generation.

### Diffusion models (DDPM, Ho et al. 2020)
- **Core idea:**
  - A fixed **forward process** gradually adds Gaussian noise to the data over $T$ steps until it is pure noise.
  - A network learns the **reverse**: it predicts the noise that was added, with loss $\|\epsilon - \epsilon_\theta(x_t, t)\|^2$.
  - To generate, start from noise and denoise step by step.
- **Why good:** stable training (a simple regression loss, no adversary), excellent sample quality and diversity (no mode collapse), easy conditioning on text (classifier-free guidance).
- **Latent diffusion** (Stable Diffusion 2022): run diffusion in a VAE's compressed latent space, which is much cheaper. The backbone is a U-Net or a Transformer (DiT), with cross-attention to text embeddings.
- **Weakness:** **slow sampling**, many denoising steps (mitigated by better samplers and distillation).

### Normalizing flows (brief)
- Invertible transformations with tractable Jacobian determinants, giving an **exact likelihood**. They are constrained architectures, less used now.

---

## Part 7. Graph neural networks (GNNs)

- **Built for:** data that is a graph (molecules, social networks, citation networks, meshes), where there is **no natural ordering of nodes**.
- **Core idea: message passing.** Each layer, every node aggregates messages from its neighbours and updates its state:
$$h_v^{(l+1)} = \phi\Big(h_v^{(l)},\ \textstyle\bigoplus_{u\in N(v)} \psi(h_u^{(l)}, h_v^{(l)})\Big),$$
  where $\bigoplus$ is a permutation-invariant aggregation (sum, mean or max). GCN (Kipf & Welling 2017) is a normalized-neighbour-average version.
- **Inductive bias:** **permutation invariance/equivariance**. Relabeling the nodes doesn't change the answer. $k$ layers give each node a $k$-hop view.
- **Weaknesses:**
  - **over-smoothing:** with many layers, all node states become similar;
  - over-squashing (long-range information is compressed through bottleneck nodes).
- **Connection:** a Transformer is a GNN on a *fully connected* graph, with attention as the message weights.

---

## Part 8. Efficient sequence models: linear attention, state-space models, hybrids ★

**Built for:** escaping attention's $O(n^2)$ cost and the growing KV cache for long sequences, while keeping parallel training.

- **Linear attention** (Katharopoulos et al. 2020):
  - Replace softmax with a feature map, so attention becomes $o_t = S_t q_t$ with $S_t = S_{t-1} + v_t k_t^\top$.
  - It's a **matrix-valued RNN state**: constant memory per token, O(n) total.
  - It can be trained in parallel (as attention) and run recurrently (as an RNN).
- **The problem:** a fixed-size state can't store everything. Pure additive writing keeps piling up, with no way to overwrite or forget.
- **State-space models / Mamba** (Gu & Dao 2023): linear recurrences from control theory, made **selective** (the decay depends on the input), so the model chooses what to keep. Fast, and good on very long sequences.
- **DeltaNet → Gated DeltaNet** ★ (Yang et al., ICLR 2025):
  - the **delta rule** $S_t = S_{t-1}(I - \beta_t k_tk_t^\top) + \beta_t v_tk_t^\top$ *overwrites* the value stored under key $k_t$, instead of just adding;
  - it is one gradient step on $\tfrac12\|Sk_t - v_t\|^2$;
  - the **gate** $\alpha_t$ adds fast forgetting.
- **Hybrids:** pure linear or recurrent layers are weaker at exact recall (copying, looking things up from far back). So models mix them with a few full-attention layers. ★ Qwen3.5-2B: 18 Gated DeltaNet + 6 attention layers (3:1). The cheap layers do most of the token mixing, and the attention layers provide precise long-range lookup.

### Mixture of Experts (MoE)
- Replace the MLP with many "expert" MLPs and a **router** that sends each token to its top-k experts (e.g. 2 of 8).
- **Why good:** many more parameters (knowledge) for the same compute per token.
- **Weaknesses:** load balancing (an auxiliary loss is needed so that not all tokens go to one expert), memory for all the experts, and complex training. Examples: Switch Transformer, Mixtral, many recent frontier models.

---

## Part 9. Comparison tables

### What each architecture assumes about the data
| Architecture | Data it assumes | Built-in bias | Cost in sequence/size $n$ |
|---|---|---|---|
| MLP | Fixed-size vector | None | — |
| CNN | Grid (image) | Locality, translation equivariance, hierarchy | O(n) in pixels |
| RNN/LSTM | Ordered sequence | Order, same rule each step | O(n), sequential |
| Transformer | Set of tokens (+ positions) | Almost none (content-based mixing) | O(n²) |
| Linear attention / SSM | Sequence | Order, fixed-size memory | O(n), parallel training |
| GNN | Graph | Permutation invariance, neighbourhood | O(edges) |
| ViT | Image as patch tokens | Weak (positions only) | O(patches²) |

### Generative model trade-offs
| | Sample quality | Diversity | Training stability | Sampling speed | Likelihood |
|---|---|---|---|---|---|
| VAE | Blurry | Good | Stable | Fast | Lower bound (ELBO) |
| GAN | Sharp | Mode collapse risk | Unstable | Fast | None |
| Diffusion | Excellent | Good | Stable | Slow (many steps) | Bound / approximation |
| Autoregressive (LLM) | Excellent (text) | Good | Stable | One token at a time | Exact |

### Timeline
| Year | Milestone |
|---|---|
| 1958 | Perceptron (Rosenblatt) |
| 1986 | Backpropagation popularized |
| 1997 | LSTM |
| 1998 | LeNet-5 (CNN) |
| 2012 | AlexNet wins ImageNet: the deep learning boom |
| 2013 | word2vec; VAE |
| 2014 | GAN; seq2seq; GRU; Bahdanau attention; VGG; Inception |
| 2015 | ResNet; BatchNorm; Adam (published at ICLR 2015) |
| 2017 | Transformer |
| 2018 | BERT; GPT-1 |
| 2019 | GPT-2; T5; AdamW |
| 2020 | GPT-3 (in-context learning); scaling laws; ViT; DDPM (diffusion); linear attention |
| 2021 | CLIP; LoRA |
| 2022 | InstructGPT/RLHF, ChatGPT; Chinchilla; Stable Diffusion; Flamingo |
| 2023 | LLaMA; LLaVA; Mamba; DPO |
| 2024–25 | Reasoning models; Gated DeltaNet; hybrid linear/attention LLMs ★ |

---

## Part 10. Question bank (short answers)

**Foundations**
1. *Why do we need nonlinearities?* Without them, any stack of layers is one linear map.
2. *What causes vanishing gradients, and what fixes it?* Products of small Jacobians through depth or time. Fixed by ReLU, good initialization, normalization, residuals, LSTM gating.
3. *BatchNorm vs LayerNorm?* BatchNorm normalizes each feature across the batch (CNNs; depends on batch size). LayerNorm normalizes across features within one example (Transformers; batch-independent).
4. *What's an inductive bias? Give examples.* Built-in assumptions: CNN locality and weight sharing, RNN order, GNN permutation invariance.
5. *How do you detect overfitting?* Training loss down, validation loss up. Fix with more data, regularization, early stopping or a smaller model.
6. *Why Adam over SGD?* Per-parameter adaptive steps and momentum: robust with little tuning. SGD with momentum sometimes generalizes better in vision.

**CNNs**
7. *Parameters in a conv layer with 3×3 kernels, 64 → 128 channels?* $3\cdot3\cdot64\cdot128 + 128 = 73{,}856$.
8. *Output size for a 32×32 input, 5×5 kernel, stride 1, no padding?* $32-5+1 = 28$.
9. *Why stack 3×3 convolutions instead of using 7×7?* Same receptive field (three 3×3 layers see 7×7) with fewer parameters ($27C^2$ vs $49C^2$) and more nonlinearities.
10. *What does pooling give you?* Downsampling, a larger receptive field, slight translation invariance.

**Sequences and attention**
11. *How does an LSTM avoid vanishing gradients?* An additive cell state; $\partial c_t/\partial c_{t-1} = f_t$, the forget gate.
12. *What's teacher forcing, and what is its downside?* Feeding true previous tokens during training. Downside: exposure bias at test time.
13. *Why did attention replace RNN encoder–decoders?* No fixed-vector bottleneck, direct access to every position, parallel computation.
14. *Why divide by $\sqrt{d_k}$?* The dot-product variance grows with $d_k$; scaling keeps the softmax out of saturation.
15. *Self- vs cross-attention?* Same sequence for Q, K and V vs queries from one sequence attending to another.
16. *Why multiple heads?* Different heads learn different relations in different subspaces.
17. *Why positional encodings?* Self-attention is permutation-equivariant, so it doesn't know order otherwise.
18. *Complexity of attention, and fixes?* $O(n^2)$. Fixes: FlashAttention (memory-efficient, same maths), sparse or sliding-window attention, linear attention/SSMs, hybrids.

**Pretrained models**
19. *BERT vs GPT?* Encoder (bidirectional, MLM, understanding) vs decoder (causal, next token, generation).
20. *What is in-context learning?* Doing a task from examples in the prompt, with no weight updates.
21. *Pretraining vs fine-tuning vs RLHF?* General knowledge from raw text → task or instruction format from labeled pairs → aligned with human preferences.
22. *What is LoRA, and why does it work?* A frozen $W_0$ plus a trainable low-rank $BA$; the task-specific weight change has low intrinsic rank.
23. *Why do ViTs need more data than CNNs?* A weaker inductive bias: they must *learn* locality and translation structure that CNNs get for free.
24. *How does CLIP do zero-shot classification?* Compare the image embedding with the text embeddings of "a photo of a {class}" and pick the closest.
25. *How is a VLM built?* Vision encoder → projector → image tokens into an LLM (or cross-attention layers).
26. *What's the KV cache?* Stored keys and values of past tokens, so each new token doesn't recompute the past. Memory grows with context.
27. *Why do LLMs hallucinate?* They are trained to produce *likely* text, not *true* text; no grounding.
28. *Greedy vs sampling?* Greedy is deterministic but can loop. Sampling (temperature/top-p) is diverse but random.

**Generative**
29. *VAE: what is the reparameterization trick for?* Backpropagating through the sampling of $z$.
30. *What's mode collapse?* A GAN generator produces only a few outputs that fool the discriminator.
31. *Why did diffusion overtake GANs?* Stable training and diverse, high-quality samples. Cost: slow sampling.

**Newer architectures ★**
32. *How does a state-space model / linear attention differ from attention?* A fixed-size recurrent state: O(n) and constant memory per token, but weaker exact recall. Hence hybrids.
33. *What's the delta rule?* Overwrite the value stored under a key: $S \leftarrow S - \beta(Sk - v)k^\top$, one gradient step on $\tfrac12\|Sk - v\|^2$.
34. *Why mixture of experts?* More parameters for the same compute per token, via routing.

**Connecting to your project** (examiners love this)
35. *Which family is your model?* A decoder-only LLM (hybrid Gated DeltaNet + attention), used for conditional generation, adapted with LoRA through supervised fine-tuning.
36. *Why not BERT for your task?* We need to *generate* English; BERT isn't a generator.
37. *Why not an encoder–decoder like T5 for translation?* It would be a natural fit, but current small decoder-only models know Lean, LaTeX and mathematics far better. A decoder-only model handles input→output fine by putting both in one sequence with a causal mask.
38. *What would make your model explain better?* Better targets (human-written explanations), or preference optimization (DPO on your A/B ratings), since maximum likelihood only imitates the targets.
