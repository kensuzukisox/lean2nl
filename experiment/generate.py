"""Generate English translations of the eval/test Lean proofs with one system.

    # baseline (raw Qwen3.5-2B); all three sets, human-judged set first:
    caffeinate -i uv run python experiment/generate.py --run base

    # fine-tuned (later): same command plus the LoRA adapter
    python experiment/generate.py --run finetuned --adapter path/to/adapter --sets eval_human ...

    # look at the exact prompt without running the model
    python experiment/generate.py --dry-run

Settings fixed by PROTOCOL.md: greedy decoding, thinking off, max 1536 new tokens, bf16,
same machine and library for every system. Output: outputs/<run>/<set>.jsonl, one line per
proof, written as soon as it's done. Re-running the same command resumes where it stopped.
Outputs made with a different prompt (fingerprint) are refused, so they can't get mixed.
`caffeinate -i` keeps the Mac awake during the run.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt import ROOT, build_messages, fingerprint, load_examples, system_prompt  # noqa: E402

MODEL = "Qwen/Qwen3.5-2B"
SETS = {
    "eval_human": ROOT / "data/eval/human_pool.jsonl",
    "eval_llm": ROOT / "data/eval/llm_pool.jsonl",
    "test_blueprint": ROOT / "data/processed/test_blueprint.jsonl",
    "calibration": ROOT / "data/eval/calibration.jsonl",  # 5 practice pairs for the student (rate.py), not analyzed
    "val": ROOT / "data/processed/val.jsonl",  # for smoke tests only
}


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="base", help="output folder name under outputs/")
    ap.add_argument("--adapter", default=None, help="LoRA adapter directory (fine-tuned systems)")
    ap.add_argument("--sets", nargs="+", default=["eval_human", "eval_llm", "test_blueprint"], choices=SETS)
    ap.add_argument("--limit", type=int, default=None, help="only the first N proofs per set (testing)")
    ap.add_argument("--max-new-tokens", type=int, default=1536)
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    ap.add_argument("--dry-run", action="store_true", help="print the prompt for one proof and exit")
    a = ap.parse_args()

    fp = fingerprint()
    examples, system = load_examples(), system_prompt()

    if a.dry_run:
        rec = read_jsonl(SETS["eval_human"])[0]
        for m in build_messages(rec["lean"], examples, system):
            print(f"===== {m['role']} =====\n{m['content']}\n")
        print(f"prompt fingerprint: {fp}")
        return

    unfinished = [ex["source"] for ex in examples if "TODO" in ex["english"] or not ex["english"].strip()]
    if unfinished:
        sys.exit(f"prompts/examples.md: the English for {unfinished} is empty or still TODO: write those first.")
    # the examples are copied by the model, so their math must render (same check as render_check.py)
    sys.path.insert(0, str(ROOT / "collect"))
    from latex import latex_problems
    for ex in examples:
        if problems := latex_problems(ex["english"]):
            sys.exit(f"prompts/examples.md: the English for {ex['source']} doesn't render: {problems}")

    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16)
    if a.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, a.adapter)
    model.to(device).eval()

    run_info = {
        "run": a.run, "model": MODEL, "adapter": a.adapter, "prompt_fingerprint": fp,
        "decoding": {"do_sample": False, "max_new_tokens": a.max_new_tokens, "enable_thinking": False},
        "dtype": "bfloat16", "device": device, "machine": platform.platform(),
        "torch": torch.__version__, "transformers": transformers.__version__,
    }
    out_dir = Path(a.out) / a.run
    out_dir.mkdir(parents=True, exist_ok=True)
    info_path = out_dir / "run_info.json"
    if info_path.exists():
        old = json.loads(info_path.read_text())
        for key in ("prompt_fingerprint", "model", "adapter", "decoding", "dtype", "device"):
            if old.get(key) != run_info[key]:
                sys.exit(f"{info_path}: {key} was {old.get(key)!r}, now {run_info[key]!r}. "
                         f"Use a new --run name instead of mixing settings.")
    info_path.write_text(json.dumps(run_info, indent=2))
    print(f"run '{a.run}' on {device}, prompt fingerprint {fp}")

    for set_name in a.sets:
        records = read_jsonl(SETS[set_name])[: a.limit]
        out_path = out_dir / f"{set_name}.jsonl"
        done = {r["id"] for r in read_jsonl(out_path)}
        todo = [r for r in records if r["id"] not in done]
        print(f"\n{set_name}: {len(records)} proofs, {len(done)} already done, {len(todo)} to go")
        t_start = time.time()
        with out_path.open("a", encoding="utf-8") as f:
            for k, r in enumerate(todo, 1):
                text = tok.apply_chat_template(build_messages(r["lean"], examples, system), tokenize=False,
                                               add_generation_prompt=True, enable_thinking=False)
                ids = tok(text, return_tensors="pt").to(device)
                t0 = time.time()
                with torch.no_grad():
                    out = model.generate(**ids, max_new_tokens=a.max_new_tokens, do_sample=False)
                new = out[0, ids["input_ids"].shape[1]:]
                n_new = int(new.shape[0])
                rec = {
                    "id": r["id"], "set": set_name, "run": a.run,
                    "output": tok.decode(new, skip_special_tokens=True).strip(),
                    "n_prompt_tokens": int(ids["input_ids"].shape[1]), "n_output_tokens": n_new,
                    "hit_token_limit": n_new >= a.max_new_tokens,
                    "seconds": round(time.time() - t0, 1), "prompt_fingerprint": fp,
                }
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                per = (time.time() - t_start) / k
                print(f"  [{k}/{len(todo)}] {r['id']}: {n_new} tokens, {rec['seconds']}s"
                      f"{'  (hit limit)' if rec['hit_token_limit'] else ''}  | ETA {per * (len(todo) - k) / 60:.0f} min",
                      flush=True)


if __name__ == "__main__":
    main()
