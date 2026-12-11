"""Tests for experiment/train.py: label masking, padding, LoRA coverage, and the loss.

Run:  uv run python tests/test_train.py     (CPU, about 20 seconds; uses a tiny random model)
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiment"))

import train as T  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

TOK = AutoTokenizer.from_pretrained(T.MODEL)
PAD = TOK.convert_tokens_to_ids(T.END_OF_TURN)
RECORD = {"id": "t:1", "english_origin": "human", "lean": "theorem t : 1 + 1 = 2 := by norm_num",
          "english": "Theorem. $1 + 1 = 2$.\n\nProof. Compute. ∎"}


def tiny_model():
    torch.manual_seed(0)
    return T.load_model(argparse.Namespace(smoke=True, lora_rank=4, lora_alpha=8, lora_dropout=0.0), "cpu")


def test_encode_masks_the_prompt():
    ex = T.encode(RECORD, TOK, T.load_examples(), T.system_prompt())
    n_prompt = ex["labels"].count(-100)
    answer = TOK.decode(ex["input_ids"][n_prompt:])
    assert answer == RECORD["english"] + T.END_OF_TURN, answer          # exactly the answer is learned
    assert ex["labels"][n_prompt:] == ex["input_ids"][n_prompt:]
    assert TOK.decode(ex["input_ids"][:n_prompt]).endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")


def test_collate_pads_right():
    short = {"input_ids": [5, 6], "labels": [-100, 6]}
    long = {"input_ids": [1, 2, 3, 4], "labels": [-100, -100, 3, 4]}
    b = T.collate([short, long], pad_id=0)
    assert b["input_ids"].tolist() == [[5, 6, 0, 0], [1, 2, 3, 4]]
    assert b["labels"].tolist() == [[-100, 6, -100, -100], [-100, -100, 3, 4]]
    assert b["attention_mask"].tolist() == [[1, 1, 0, 0], [1, 1, 1, 1]]


def test_lora_on_every_linear_layer_type():
    model = tiny_model()
    kinds = Counter(n.split(".")[-4] for n, _ in model.named_parameters() if "lora_A" in n)
    # tiny model: 3 Gated DeltaNet layers, 1 attention layer, 4 MLPs
    assert kinds == Counter({"in_proj_qkv": 3, "in_proj_z": 3, "in_proj_a": 3, "in_proj_b": 3, "out_proj": 3,
                             "q_proj": 1, "k_proj": 1, "v_proj": 1, "o_proj": 1,
                             "gate_proj": 4, "up_proj": 4, "down_proj": 4}), kinds
    assert all(not p.requires_grad for n, p in model.named_parameters() if "lora_" not in n)  # base frozen


def test_loss_matches_huggingface():
    model = tiny_model()
    for n, p in model.named_parameters():
        if "lora_B" in n:
            torch.nn.init.normal_(p, std=0.02)  # B = 0 at init; make the adapters matter for this test
    model.eval()
    examples, system = [], T.system_prompt()  # no few-shot examples: keeps the test fast
    batch = T.collate([T.encode(RECORD, TOK, examples, system),
                       T.encode({**RECORD, "english": "Short."}, TOK, examples, system)], PAD)
    with torch.no_grad():
        loss_sum, n, n_correct = T.answer_loss_sum(model, batch, "cpu")
        hf = model(**batch).loss
    assert abs(loss_sum.item() / n - hf.item()) < 1e-4, (loss_sum.item() / n, hf.item())
    assert 0 <= n_correct <= n


def test_lr_schedule():
    lrs = [T.lr_at(s, total=100, warmup=10, peak=1.0) for s in range(100)]
    assert abs(lrs[9] - 1.0) < 1e-9 and lrs[0] == 0.1        # linear warmup
    assert lrs[50] < lrs[20] and lrs[99] < 0.01              # cosine decay toward 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
