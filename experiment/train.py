"""LoRA fine-tuning of Qwen3.5-2B on Lean -> English proof pairs (one experimental condition per run).

    uv run python experiment/train.py --condition both              # condition 4, the main model
    uv run python experiment/train.py --condition human             # condition 1
    uv run python experiment/train.py --condition herald_matched    # condition 2
    uv run python experiment/train.py --condition herald_large      # condition 3
    uv run python experiment/train.py --condition both --smoke      # 1-minute CPU test with a tiny random model
    uv run python experiment/train.py --condition human --check     # real model, 2 steps: run before a real run

Conditions (PROTOCOL.md):
    human           the 885 human-written training pairs (blueprints + Stacks)
    herald_matched  885 random Herald pairs (same size as `human`)
    herald_large    15,000 random Herald pairs (herald_matched is a subset of it)
    both            herald_large + human

Every condition uses the same recipe (below), the same seed and the same validation set.

What happens, in order:
  1. Data: pick the condition's training records. Each one becomes token ids with the EXACT prompt used at
     test time (style guide + the student's 2 examples + the Lean; experiment/prompt.py), followed by the
     English proof and the end-of-turn token. Labels are -100 on the prompt, so only the answer is learned.
  2. Model: the pretrained Qwen3.5-2B in bf16, frozen. LoRA adapters are added to every linear layer of the
     language model (attention, Gated DeltaNet, MLP). Only the adapters (~0.9% of the weights) are trained.
  3. Loop: AdamW, linear warmup then cosine decay, gradient clipping, gradient accumulation.
     Loss = mean cross-entropy over the answer tokens of the whole (effective) batch.
  4. Logging: TensorBoard (runs/<run>/) gets the train loss, learning rate, gradient norm, and the validation
     loss (all / human / Herald), perplexity and next-token accuracy several times per epoch. At the start and
     after every epoch the model also translates 16 fixed validation proofs: the share whose LaTeX doesn't
     render, the mean output length and two sample outputs are logged. Everything also goes to
     runs/<run>/log.jsonl.
  5. Saving: the adapter after every epoch (checkpoints/<run>/epoch<k>/). The FINAL epoch's adapter is the
     one evaluated, chosen in advance (not the best validation loss), so the test results aren't tuned on val.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt import ROOT, build_messages, fingerprint, load_examples, system_prompt  # noqa: E402

sys.path.insert(0, str(ROOT / "collect"))
from latex import latex_problems  # noqa: E402  (the render check, same as experiment/render_check.py)

MODEL = "Qwen/Qwen3.5-2B"
END_OF_TURN = "<|im_end|>"  # Qwen's end-of-turn token: generation stops when the model writes it

# every linear layer of the language model (see docs/RESEARCH_NOTES.md section 3: the usual q/k/v/o+MLP list
# would leave the 18 Gated DeltaNet layers untrained)
LORA_TARGETS = [
    "q_proj", "k_proj", "v_proj", "o_proj",                                  # 6 gated-attention layers
    "in_proj_qkv", "in_proj_z", "in_proj_a", "in_proj_b", "out_proj",        # 18 Gated DeltaNet layers
    "gate_proj", "up_proj", "down_proj",                                     # MLP in all 24 layers
]


# ---------------------------------------------------------------------------
# 1. Data
# ---------------------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def select_condition(train: list[dict], condition: str, n_large: int, seed: int) -> list[dict]:
    """The training records of one experimental condition."""
    human = [r for r in train if r["english_origin"] == "human"]
    herald = sorted((r for r in train if r["source"] == "herald"), key=lambda r: r["id"])
    random.Random(seed).shuffle(herald)  # one fixed order: herald_matched = its first 885, herald_large = first 15,000
    if condition == "human":
        return human
    if condition == "herald_matched":
        return herald[: len(human)]
    if condition == "herald_large":
        return herald[:n_large]
    if condition == "both":
        return herald[:n_large] + human
    raise ValueError(condition)


def encode(record: dict, tok, examples: list[dict], system: str) -> dict:
    """One record -> input token ids and labels.

    input_ids = [prompt tokens ........................][answer tokens ....... <|im_end|>]
    labels    = [-100  -100  ...                   -100][answer tokens ....... <|im_end|>]
    -100 tells the loss to ignore that position, so the model is only trained to produce the answer.
    """
    messages = build_messages(record["lean"], examples, system)  # identical to the test-time prompt
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    prompt_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    answer_ids = tok(record["english"] + END_OF_TURN, add_special_tokens=False)["input_ids"]
    return {
        "id": record["id"],
        "origin": record["english_origin"],
        "input_ids": prompt_ids + answer_ids,
        "labels": [-100] * len(prompt_ids) + answer_ids,
    }


def collate(batch: list[dict], pad_id: int) -> dict:
    """Pad a list of examples to the longest one -> tensors of shape (batch, length).

    Padding goes on the RIGHT. The model is causal (each token only sees earlier tokens), so pad tokens
    after the real ones can't change them. Their labels are -100 and their attention_mask is 0.
    """
    width = max(len(ex["input_ids"]) for ex in batch)
    input_ids = torch.full((len(batch), width), pad_id, dtype=torch.long)
    labels = torch.full((len(batch), width), -100, dtype=torch.long)
    attention_mask = torch.zeros((len(batch), width), dtype=torch.long)
    for i, ex in enumerate(batch):
        n = len(ex["input_ids"])
        input_ids[i, :n] = torch.tensor(ex["input_ids"])
        labels[i, :n] = torch.tensor(ex["labels"])
        attention_mask[i, :n] = 1
    return {"input_ids": input_ids, "labels": labels, "attention_mask": attention_mask}


# ---------------------------------------------------------------------------
# 2. Model
# ---------------------------------------------------------------------------

def load_model(args, device: str):
    """Pretrained Qwen3.5-2B (frozen, bf16) with trainable LoRA adapters."""
    from peft import LoraConfig, get_peft_model
    from transformers import AutoConfig, AutoModelForCausalLM

    if args.smoke:
        # a tiny model with the same architecture and random weights, for testing the code on a CPU
        cfg = AutoConfig.from_pretrained(MODEL).get_text_config()
        cfg.update({"hidden_size": 64, "intermediate_size": 128, "num_hidden_layers": 4,
                    "layer_types": ["linear_attention"] * 3 + ["full_attention"],
                    "num_attention_heads": 2, "num_key_value_heads": 1, "head_dim": 32,
                    "linear_num_key_heads": 2, "linear_num_value_heads": 2,
                    "linear_key_head_dim": 16, "linear_value_head_dim": 16})
        model = AutoModelForCausalLM.from_config(cfg, dtype=torch.float32)  # CPUs are slow at bf16
    else:
        model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16)
    model.config.use_cache = False  # the generation cache is useless in training and costs memory
    # recompute activations in the backward pass instead of storing them: less memory, ~30% more time
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})

    lora = LoraConfig(
        r=args.lora_rank,                 # rank of the update B @ A
        lora_alpha=args.lora_alpha,       # the update is scaled by alpha / r
        lora_dropout=args.lora_dropout,
        target_modules=LORA_TARGETS,
        task_type="CAUSAL_LM",
    )
    # get_peft_model freezes every original weight and wraps each target layer W as  W x + (alpha/r) B A x,
    # with A random (Kaiming-uniform) and B = 0, so at step 0 the model is exactly the pretrained one.
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()
    return model.to(device)


# ---------------------------------------------------------------------------
# 3. Loss
# ---------------------------------------------------------------------------

def answer_loss_sum(model, batch: dict, device: str) -> tuple[torch.Tensor, int, int]:
    """Sum of the cross-entropy over all answer tokens in the batch, how many there are, and how many
    the model predicts right (most likely token = the actual next token).

    At position t the model predicts token t+1, so hidden state t is compared with label t+1.
    We apply the output layer (lm_head, 2048 -> 248,320 vocabulary) only at answer positions:
    the prompt positions have label -100 anyway, and their logits would cost a lot of memory.
    """
    causal_lm = model.get_base_model()                  # Qwen3_5ForCausalLM, with LoRA layers inside
    input_ids = batch["input_ids"].to(device)
    labels = batch["labels"].to(device)
    hidden = causal_lm.model(input_ids=input_ids,
                             attention_mask=batch["attention_mask"].to(device)).last_hidden_state  # (B, T, 2048)
    hidden, targets = hidden[:, :-1], labels[:, 1:]     # shift: position t predicts token t+1
    keep = targets != -100                              # answer positions only
    logits = causal_lm.lm_head(hidden[keep])            # (N_answer, vocab)
    loss_sum = F.cross_entropy(logits.float(), targets[keep], reduction="sum")
    n_correct = int((logits.argmax(dim=-1) == targets[keep]).sum())
    return loss_sum, int(keep.sum()), n_correct


@torch.no_grad()
def evaluate(model, val: list[dict], args, pad_id: int, device: str) -> dict:
    """Validation metrics over all answer tokens of the validation set.

    loss            mean cross-entropy per answer token (also split: human-written / Herald references)
    perplexity      exp(loss): "as unsure as choosing among this many equally likely tokens"
    token_accuracy  share of answer tokens where the most likely token is the actual next token
    """
    model.eval()
    sums = {"all": 0.0, "human": 0.0, "llm": 0.0}
    counts = {"all": 0, "human": 0, "llm": 0}
    correct = 0
    for i in range(0, len(val), args.micro_batch):
        chunk = val[i: i + args.micro_batch]
        for origin in ("human", "llm"):  # keep the origins in separate batches so we can split the loss
            part = [ex for ex in chunk if ex["origin"] == origin]
            if part:
                s, n, c = answer_loss_sum(model, collate(part, pad_id), device)
                sums[origin] += s.item(); counts[origin] += n
                sums["all"] += s.item(); counts["all"] += n
                correct += c
    model.train()
    loss = sums["all"] / max(counts["all"], 1)
    return {"val/loss": loss,
            "val/loss_human": sums["human"] / max(counts["human"], 1),
            "val/loss_herald": sums["llm"] / max(counts["llm"], 1),
            "val/perplexity": math.exp(loss),
            "val/token_accuracy": correct / max(counts["all"], 1)}


@torch.no_grad()
def generation_metrics(model, tok, records: list[dict], examples, system, device: str,
                       max_new_tokens: int) -> tuple[dict, list[str]]:
    """Translate a few fixed validation proofs (greedy, like the real evaluation) and measure the outputs.

    This is a task-level check per epoch: the loss says how well the model predicts the reference English,
    this says what its own translations look like.
    """
    model.eval()
    outputs, n_tokens, hit_limit = [], [], 0
    for r in records:
        text = tok.apply_chat_template(build_messages(r["lean"], examples, system), tokenize=False,
                                       add_generation_prompt=True, enable_thinking=False)
        ids = tok(text, return_tensors="pt").to(device)
        out = model.generate(**ids, max_new_tokens=max_new_tokens, do_sample=False, use_cache=True)
        new = out[0, ids["input_ids"].shape[1]:]
        outputs.append(tok.decode(new, skip_special_tokens=True).strip())
        n_tokens.append(len(new))
        hit_limit += len(new) >= max_new_tokens
    model.train()
    fails = sum(bool(latex_problems(o)) for o in outputs)
    return ({"gen/render_failure_rate": fails / len(records),
             "gen/mean_output_tokens": sum(n_tokens) / len(records),
             "gen/hit_token_limit_rate": hit_limit / len(records)}, outputs)


# ---------------------------------------------------------------------------
# 4. Training loop
# ---------------------------------------------------------------------------

def lr_at(step: int, total: int, warmup: int, peak: float) -> float:
    """Linear warmup to `peak`, then cosine decay to 0."""
    if step < warmup:
        return peak * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    return peak * 0.5 * (1 + math.cos(math.pi * progress))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--condition", required=True, choices=["human", "herald_matched", "herald_large", "both"])
    ap.add_argument("--run", default=None, help="run name (default: the condition)")
    ap.add_argument("--n-large", type=int, default=15000, help="Herald pairs in herald_large / both")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=2e-4, help="peak learning rate (~10x full fine-tuning, for LoRA)")
    ap.add_argument("--warmup-frac", type=float, default=0.03)
    ap.add_argument("--micro-batch", type=int, default=2, help="examples per forward pass")
    ap.add_argument("--accum", type=int, default=8, help="micro-batches per optimizer step (effective batch 16)")
    ap.add_argument("--max-tokens", type=int, default=4608,
                    help="drop examples longer than this (prompt + answer); 4608 keeps every current example")
    ap.add_argument("--lora-rank", type=int, default=16)
    ap.add_argument("--lora-alpha", type=int, default=32)
    ap.add_argument("--lora-dropout", type=float, default=0.05)
    ap.add_argument("--evals-per-epoch", type=int, default=4)
    ap.add_argument("--gen-samples", type=int, default=16, help="validation proofs translated after each epoch")
    ap.add_argument("--gen-max-tokens", type=int, default=1536, help="same limit as the real evaluation")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save-every", type=int, default=100,
                    help="optimizer steps between resume checkpoints (~15 min on an L4)")
    ap.add_argument("--resume", action="store_true",
                    help="continue from checkpoints/<run>/resume.pt after a crash or disconnect")
    ap.add_argument("--smoke", action="store_true", help="tiny random model, 12 train / 4 val examples, CPU")
    ap.add_argument("--check", action="store_true",
                    help="REAL model, 32 examples (incl. the 2 longest), 1 epoch: a short test before a real run")
    args = ap.parse_args()
    run = args.run or args.condition + ("_smoke" if args.smoke else "_check" if args.check else "")

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = "cpu" if args.smoke else ("cuda" if torch.cuda.is_available() else "mps")

    # ---- data ----
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)
    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.convert_tokens_to_ids(END_OF_TURN)
    examples, system = load_examples(), system_prompt()

    train_records = select_condition(read_jsonl(ROOT / "data/processed/train.jsonl"),
                                     args.condition, args.n_large, args.seed)
    val_records = read_jsonl(ROOT / "data/processed/val.jsonl")
    if args.smoke:
        human_val = [r for r in val_records if r["english_origin"] == "human"]
        train_records, val_records = train_records[-12:], val_records[:2] + human_val[:2]
    train = [encode(r, tok, examples, system) for r in train_records]
    val = [encode(r, tok, examples, system) for r in val_records]
    n_long = sum(len(ex["input_ids"]) > args.max_tokens for ex in train)
    train = [ex for ex in train if len(ex["input_ids"]) <= args.max_tokens]
    val = [ex for ex in val if len(ex["input_ids"]) <= args.max_tokens]
    if args.check:
        # the 2 longest examples (the worst case for memory) + 30 random ones = 2 optimizer steps;
        # a tiny validation set and translation check, so every part of the script runs once, quickly
        train.sort(key=lambda ex: len(ex["input_ids"]))
        train = train[-2:] + random.Random(args.seed).sample(train[:-2], 30)
        val = val[:2] + [ex for ex in val if ex["origin"] == "human"][:2]
        args.epochs, args.gen_samples, args.gen_max_tokens = 1, 2, 64
    # fixed proofs for the per-epoch translation check: half human-written, half Herald (same for every run)
    by_id = sorted(val_records, key=lambda r: r["id"])
    half = args.gen_samples // 2
    gen_records = ([r for r in by_id if r["english_origin"] == "human"][:half]
                   + [r for r in by_id if r["english_origin"] == "llm"][: args.gen_samples - half])
    if args.smoke:
        args.gen_max_tokens = 8
    print(f"condition {args.condition}: {len(train)} training examples ({n_long} too long, dropped), "
          f"{len(val)} validation examples, prompt fingerprint {fingerprint()}")

    # ---- model and optimizer ----
    model = load_model(args, device)
    model.train()
    trainable = [p for p in model.parameters() if p.requires_grad]  # only the LoRA A and B matrices
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.0)

    per_step = args.micro_batch * args.accum
    steps_per_epoch = math.ceil(len(train) / per_step)
    total_steps = steps_per_epoch * args.epochs
    warmup = max(1, int(args.warmup_frac * total_steps))
    eval_every = max(1, steps_per_epoch // args.evals_per_epoch)

    # ---- logging ----
    from torch.utils.tensorboard import SummaryWriter
    run_dir, ckpt_dir = ROOT / "runs" / run, ROOT / "checkpoints" / run
    run_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    # ---- resume after a crash / Colab disconnect (--resume) ----
    # resume.pt holds everything needed to continue exactly: the LoRA weights, AdamW's running averages,
    # the step count and the random-number state (for dropout). The data order is rebuilt from the seed.
    resume_path = ckpt_dir / "resume.pt"
    start_step = 0
    if args.resume and resume_path.exists():
        state = torch.load(resume_path, map_location="cpu", weights_only=False)
        with torch.no_grad():
            for p, saved in zip(trainable, state["lora"]):
                p.copy_(saved)
        optimizer.load_state_dict(state["optimizer"])
        torch.set_rng_state(state["rng_cpu"])
        if device == "cuda" and state["rng_cuda"] is not None:
            torch.cuda.set_rng_state(state["rng_cuda"])
        start_step = state["step"]
        print(f"resuming after step {start_step} of {total_steps}")
        if start_step >= total_steps:
            print("this run already finished")
            return
        # forget anything logged after the saved step: it is about to be redone
        done_epochs = start_step // steps_per_epoch
        for name, keep in (("log.jsonl", lambda r: r["step"] <= start_step),
                           ("samples.jsonl", lambda r: r["epoch"] <= done_epochs)):
            path = run_dir / name
            if path.exists():
                lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if keep(json.loads(ln))]
                path.write_text("".join(ln + "\n" for ln in lines), encoding="utf-8")

    def save_resume(step: int) -> None:
        tmp = ckpt_dir / "resume.tmp"
        torch.save({"step": step, "lora": [p.detach().cpu() for p in trainable],
                    "optimizer": optimizer.state_dict(), "rng_cpu": torch.get_rng_state(),
                    "rng_cuda": torch.cuda.get_rng_state() if device == "cuda" else None}, tmp)
        tmp.replace(resume_path)  # swap in only when complete, so a crash mid-save keeps the old file

    # purge_step: TensorBoard also drops its events after the saved step
    writer = SummaryWriter(str(run_dir), purge_step=start_step + 1 if start_step else None)
    config = {**vars(args), "run": run, "model": MODEL, "device": device, "lora_targets": LORA_TARGETS,
              "n_train": len(train), "n_val": len(val), "n_dropped_too_long": n_long,
              "steps_per_epoch": steps_per_epoch, "total_steps": total_steps, "warmup_steps": warmup,
              "trainable_params": sum(p.numel() for p in trainable), "prompt_fingerprint": fingerprint(),
              "torch": torch.__version__}
    (run_dir / "config.json").write_text(json.dumps(config, indent=2))
    (run_dir / "train_ids.txt").write_text("\n".join(ex["id"] for ex in train) + "\n")
    writer.add_text("config", "```\n" + json.dumps(config, indent=2) + "\n```")
    log = (run_dir / "log.jsonl").open("a", encoding="utf-8")

    def record(metrics: dict, step: int) -> None:
        for k, v in metrics.items():
            writer.add_scalar(k, v, step)
        log.write(json.dumps({"step": step, **metrics}) + "\n")
        log.flush()

    def epoch_metrics(epoch: int, step: int) -> dict:
        """Everything measured at an epoch boundary (epoch 0 = before training = the base model)."""
        metrics = evaluate(model, val, args, pad_id, device)
        gen, outputs = generation_metrics(model, tok, gen_records, examples, system, device, args.gen_max_tokens)
        metrics.update(gen)
        record({**metrics, "epoch": float(epoch)}, step)
        for r, o in list(zip(gen_records, outputs))[:: max(1, len(outputs) // 2)][:2]:  # one human, one Herald
            writer.add_text(f"samples/{r['id']}", f"**epoch {epoch}**\n\n{o}", step)
        with (run_dir / "samples.jsonl").open("a", encoding="utf-8") as f:
            for r, o in zip(gen_records, outputs):
                f.write(json.dumps({"epoch": epoch, "id": r["id"], "output": o}, ensure_ascii=False) + "\n")
        return metrics

    if start_step == 0:
        epoch_metrics(0, 0)  # before any training
    print(f"{total_steps} optimizer steps ({steps_per_epoch} per epoch), effective batch {per_step}")

    # ---- loop ----
    step, t0, tokens_seen = start_step, time.time(), 0
    order_rng = random.Random(args.seed)
    for epoch in range(1, args.epochs + 1):
        order = list(range(len(train)))
        order_rng.shuffle(order)  # a new random order every epoch (also redone when resuming, to stay in sync)
        for s in range(steps_per_epoch):
            if (epoch - 1) * steps_per_epoch + s < start_step:
                continue  # done before the restart
            # one optimizer step = `accum` micro-batches, `per_step` examples in total
            chunk = [train[i] for i in order[s * per_step: (s + 1) * per_step]]
            micro = [collate(chunk[i: i + args.micro_batch], pad_id) for i in range(0, len(chunk), args.micro_batch)]
            n_answer = sum(int((m["labels"][:, 1:] != -100).sum()) for m in micro)
            loss_total = 0.0
            for m in micro:
                loss_sum, _, _ = answer_loss_sum(model, m, device)
                loss = loss_sum / n_answer  # so the step's loss is the mean over ALL its answer tokens
                loss.backward()             # gradients add up over the micro-batches
                loss_total += loss.item()
                tokens_seen += int(m["attention_mask"].sum())

            grad_norm = torch.nn.utils.clip_grad_norm_(trainable, 1.0)  # rescale if the gradient norm > 1
            lr = lr_at(step, total_steps, warmup, args.lr)
            for group in optimizer.param_groups:
                group["lr"] = lr
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            step += 1

            record({"train/loss": loss_total, "train/lr": lr, "train/grad_norm": float(grad_norm),
                    "train/tokens_per_sec": tokens_seen / (time.time() - t0),
                    "epoch": step / steps_per_epoch}, step)
            if step % 10 == 0 or step == 1:
                print(f"epoch {epoch} step {step}/{total_steps}  loss {loss_total:.4f}  lr {lr:.2e}  "
                      f"{tokens_seen / (time.time() - t0):.0f} tok/s", flush=True)
            if step % eval_every == 0 and s != steps_per_epoch - 1:
                record({**evaluate(model, val, args, pad_id, device), "epoch": step / steps_per_epoch}, step)
            if step % args.save_every == 0 and s != steps_per_epoch - 1:
                save_resume(step)

        if epoch * steps_per_epoch <= start_step:
            continue  # this epoch and its end-of-epoch metrics were finished before the restart
        # end of epoch: validation loss (course requirement: per-epoch metrics) and the adapter
        metrics = epoch_metrics(epoch, step)
        print(f"== epoch {epoch}: " + ", ".join(f"{k} {v:.4f}" for k, v in metrics.items()), flush=True)
        model.save_pretrained(str(ckpt_dir / f"epoch{epoch}"))
        save_resume(step)

    writer.add_hparams({k: v for k, v in config.items() if isinstance(v, (int, float, str, bool))},
                       {"hparam/final_val_loss": metrics["val/loss"]}, run_name=".")
    writer.close()
    log.close()
    print(f"done in {(time.time() - t0) / 60:.1f} min. Adapter to evaluate: {ckpt_dir / f'epoch{args.epochs}'}")
    if device == "cuda":
        print(f"peak GPU memory: {torch.cuda.max_memory_allocated() / 1e9:.1f} GB")
    elif device == "mps":
        print(f"GPU memory held at the end: {torch.mps.driver_allocated_memory() / 1e9:.1f} GB")


if __name__ == "__main__":
    main()
