"""LLM judge: Claude Opus 5.5 compares two systems' English proofs, blind, in both orders (PROTOCOL.md).

    uv run python experiment/judge.py                         # work through the queue below, most important first
    uv run python experiment/judge.py --pair base both --set eval_human --limit 2   # one comparison only
    uv run python experiment/judge.py --dry-run               # print one judge prompt, make no calls

It runs through the student's Claude subscription: each judgment is one call of the Claude Code CLI in print
mode (`claude -p`), with no tools, our own system prompt, and an empty working folder, so the judge sees only
the Lean proof and the two English proofs (never the project files, which say which system is which).
When the subscription's usage limit is reached it stops; run the same command later and it continues where
it left off (judgments already saved are skipped).

For every proof the judge sees the pair twice: once with system 1 as "Proof A", once with system 2 as "A".
Output: outputs/judge/<system2>_vs_<system1>/<set>.jsonl, one line per (proof, order) with the scores.
Combining the two orders (a flipped preference = tie; scores averaged) is done in the analysis, not here.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt import ROOT, lean_for_prompt  # noqa: E402  (the Lean exactly as the models saw it)

MODEL = "claude-opus-5-5"
EFFORT = "medium"  # Opus 5.5's default; keeps each call's share of the Pro usage limit moderate

# Most important first (PROTOCOL.md): the judge's validation against the student's 50 ratings (0 vs 4),
# the main comparison on the LLM-judged sets, then the data ablation. Every fine-tuned system is compared
# with the base model. Pairs whose outputs don't exist yet are skipped.
QUEUE = [
    ("base", "both", "eval_human"),
    ("base", "both", "eval_llm"),
    ("base", "human", "eval_llm"),             # data ablation (human vs herald_matched), before the blueprint set
    ("base", "herald_matched", "eval_llm"),
    ("base", "both", "test_blueprint"),
    ("base", "herald_large", "eval_llm"),      # not trained (PROTOCOL Deviation 1): skipped
    ("base", "human", "test_blueprint"),
    ("base", "herald_matched", "test_blueprint"),
    ("base", "herald_large", "test_blueprint"),
]

SYSTEM = """You are grading English proofs for a research study. Two systems were each given the same Lean 4 \
proof and asked to write it as an English proof that a student can understand. You see the Lean proof and \
the two English proofs, called Proof A and Proof B. Rate each proof on both scales, independently of the \
other, then say which one you prefer.

Correctness (1-5): is this a correct proof of exactly the Lean statement, by any method? It may follow the \
Lean proof or use a different argument; check the mathematics yourself.
  5 = it states the same theorem, and every step is correct and justified.
  3 = the main idea works, but a step is wrong, missing or unjustified, or the statement is slightly off \
(e.g. a hypothesis missing).
  1 = wrong, unrelated, or proves a different statement.

Understandability (1-5): could a student who has finished the first semester of this subject follow it?
  5 = could follow it and explain it back.
  3 = could follow it with effort, or it has gaps.
  1 = can't follow it.

Preference: A, B or tie.

Also tag each proof: does it follow the Lean proof's structure? yes / partly / no.

Notes:
- Readers see the English proofs with the math rendered by KaTeX (delimiters $...$, $$...$$, \\(...\\), \
\\[...\\]). Math that would not render, for example an unclosed $ or a LaTeX command outside math, appears to \
the reader as raw text; rate the proof as it would appear. A proof the reader can't read is less understandable.
- A proof may stop in the middle; rate it as it is, as an unfinished proof.
- Which proof is A and which is B is random. Don't let the order, or the length of a proof, sway you.
- Keep "reason" to at most three sentences."""

VERDICT = {"type": "object", "additionalProperties": False,
           "required": ["correctness", "understandability", "follows_lean"],
           "properties": {"correctness": {"type": "integer", "minimum": 1, "maximum": 5},
                          "understandability": {"type": "integer", "minimum": 1, "maximum": 5},
                          "follows_lean": {"type": "string", "enum": ["yes", "partly", "no"]}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["reason", "proof_A", "proof_B", "preference"],
          "properties": {"reason": {"type": "string"},
                         "proof_A": VERDICT, "proof_B": VERDICT,
                         "preference": {"type": "string", "enum": ["A", "B", "tie"]}}}

# identifies the judge setup (model, effort, instructions, answer format), saved with every judgment
JUDGE_FINGERPRINT = hashlib.sha256(json.dumps([MODEL, EFFORT, SYSTEM, SCHEMA]).encode()).hexdigest()[:12]


class UsageLimit(Exception):
    """The subscription's usage limit was reached: stop now, continue later."""


def claude_binary() -> str:
    """The Claude Code CLI: `claude` on the PATH, else the newest copy bundled with the VS Code extension."""
    import shutil
    found = shutil.which("claude")
    if found:
        return found
    bundled = glob.glob(str(Path.home() / ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude"))
    if not bundled:
        sys.exit("Can't find the Claude Code CLI (`claude`).")
    version = lambda p: tuple(int(x) for x in re.search(r"claude-code-([\d.]+)", p).group(1).split("."))
    return max(bundled, key=version)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()] if path.exists() else []


def user_prompt(record: dict, proof_a: str, proof_b: str) -> str:
    subject = record["meta"].get("domain") or "the area of mathematics this theorem belongs to"
    return (f"Subject: {subject}\n\n"
            f"Lean 4 proof (machine-checked):\n```lean\n{lean_for_prompt(record['lean'])}\n```\n\n"
            f"Proof A:\n<proof_A>\n{proof_a.strip() or '(empty)'}\n</proof_A>\n\n"
            f"Proof B:\n<proof_B>\n{proof_b.strip() or '(empty)'}\n</proof_B>")


def ask_judge(claude: str, prompt: str, workdir: str) -> dict:
    """One judgment = one `claude -p` call. Returns the parsed JSON reply plus the verdict."""
    cmd = [claude, "-p", prompt, "--model", MODEL, "--effort", EFFORT, "--system-prompt", SYSTEM,
           "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
           "--output-format", "json", "--json-schema", json.dumps(SCHEMA)]
    done = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=900)
    try:
        reply = json.loads(done.stdout)
    except json.JSONDecodeError:
        reply = {"is_error": True, "result": (done.stdout + done.stderr)[-2000:]}
    text = str(reply.get("result", "")) + done.stderr
    if reply.get("is_error") or done.returncode != 0:
        if reply.get("api_error_status") == 429 or re.search(r"usage limit|limit reached|rate.?limit", text, re.I):
            raise UsageLimit(text.strip()[-300:])
        raise RuntimeError(text.strip()[-500:])
    verdict = reply.get("structured_output")
    if not isinstance(verdict, dict):
        raise RuntimeError("no structured verdict in the reply")
    return {"verdict": verdict, "reply": reply}


def judge_pair(sys1: str, sys2: str, set_name: str, limit: int | None, claude: str, workdir: str) -> int:
    """Judge every proof of one set, system 1 vs system 2, in both orders. Returns the number of new judgments."""
    out1, out2 = (read_jsonl(ROOT / "outputs" / s / f"{set_name}.jsonl") for s in (sys1, sys2))
    if not out1 or not out2:
        print(f"  skip {sys2} vs {sys1} on {set_name}: outputs not there yet")
        return 0
    records = {r["id"]: r for r in read_jsonl(ROOT / "data/processed" / f"{set_name}.jsonl")}
    text1, text2 = ({o["id"]: o["output"] for o in out} for out in (out1, out2))
    ids = [i for i in records if i in text1 and i in text2]

    out_path = ROOT / "outputs/judge" / f"{sys2}_vs_{sys1}" / f"{set_name}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = {(r["id"], r["order"]) for r in read_jsonl(out_path)}
    todo = [(i, order) for i in ids for order in ("1A", "2A") if (i, order) not in done]
    if limit is not None:
        todo = todo[:limit]
    print(f"  {sys2} vs {sys1} on {set_name}: {len(done)} done, {len(todo)} to do")

    n_new = 0
    for k, (pid, order) in enumerate(todo, 1):
        a, b = (sys1, sys2) if order == "1A" else (sys2, sys1)  # order "1A": system 1 is Proof A
        texts = {sys1: text1[pid], sys2: text2[pid]}
        t0 = time.time()
        try:
            result = ask_judge(claude, user_prompt(records[pid], texts[a], texts[b]), workdir)
        except RuntimeError as err:
            print(f"    {pid} {order}: failed ({err}); it will be retried on the next run")
            continue
        reply = result["reply"]
        line = {"id": pid, "set": set_name, "order": order, "A": a, "B": b, **result["verdict"],
                "judge_model": MODEL, "effort": EFFORT, "judge_fingerprint": JUDGE_FINGERPRINT,
                # the CLI also makes a tiny Haiku side call (~1.2k tokens in, ~16 out) when --json-schema is used;
                # the verdict itself comes from Opus. model_usage keeps the per-model token counts as proof.
                "models_used": sorted(reply.get("modelUsage", {})), "model_usage": reply.get("modelUsage"),
                "duration_ms": reply.get("duration_ms"),
                "usage": reply.get("usage"), "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        n_new += 1
        v = result["verdict"]
        print(f"    [{k}/{len(todo)}] {pid} {order}: pref {v['preference']}, "
              f"A {v['proof_A']['correctness']}/{v['proof_A']['understandability']}, "
              f"B {v['proof_B']['correctness']}/{v['proof_B']['understandability']}  ({time.time() - t0:.0f}s)",
              flush=True)
    return n_new


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pair", nargs=2, metavar=("SYSTEM1", "SYSTEM2"), help="e.g. base both (default: the queue)")
    ap.add_argument("--set", help="with --pair: eval_human, eval_llm or test_blueprint")
    ap.add_argument("--limit", type=int, help="at most this many new judgments per comparison (for testing)")
    ap.add_argument("--dry-run", action="store_true", help="print one judge prompt and exit")
    args = ap.parse_args()

    if args.dry_run:
        rec = read_jsonl(ROOT / "data/processed/eval_llm.jsonl")[0]
        print("SYSTEM PROMPT:\n" + SYSTEM + "\n\nUSER PROMPT:\n" + user_prompt(rec, "<English proof 1>", "<English proof 2>"))
        print(f"\njudge fingerprint {JUDGE_FINGERPRINT}")
        return

    jobs = [(args.pair[0], args.pair[1], args.set)] if args.pair else QUEUE
    claude = claude_binary()
    print(f"judge {MODEL} (effort {EFFORT}) via {claude}, fingerprint {JUDGE_FINGERPRINT}")
    with tempfile.TemporaryDirectory() as workdir:  # empty folder: the judge sees no project files
        try:
            for sys1, sys2, set_name in jobs:
                judge_pair(sys1, sys2, set_name, args.limit, claude, workdir)
        except UsageLimit as err:
            print(f"\nUsage limit reached ({err}).\nEverything so far is saved. Run the same command again "
                  f"after the limit resets, and it continues where it stopped.")
            return
    print("all queued comparisons are done (or waiting for outputs)")


if __name__ == "__main__":
    main()
