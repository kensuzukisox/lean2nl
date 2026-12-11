"""The prompt shared by every system (base, fine-tuned, ablations).

Chat layout:
  system:    prompts/style_guide.md
  user/assistant x3: the few-shot examples from prompts/examples.md
  user:      the Lean proof to translate (comments stripped)

`fingerprint()` hashes everything that goes into the prompt. Every generated output
records it, so outputs made with different prompts can never be mixed by accident.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collect"))
from common import strip_lean_comments  # noqa: E402

PROMPT_DIR = ROOT / "prompts"
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
EXAMPLE_RE = re.compile(
    r"^## Example[^\n]*\n+Source:\s*(?P<source>\S+)\s*\n+### Lean\s*\n+```lean\n(?P<lean>.*?)\n```\s*\n+### English\s*\n(?P<english>.*?)(?=^## Example|\Z)",
    re.S | re.M,
)
USER_TEMPLATE = "Translate this Lean 4 proof into an English proof.\n\n```lean\n{lean}\n```"


def lean_for_prompt(lean: str) -> str:
    """Lean as the model sees it: comments removed, blank-line runs collapsed."""
    text = strip_lean_comments(lean)
    lines = [ln.rstrip() for ln in text.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"\n\s*\n+", "\n", text)  # comment-only lines leave blank lines behind
    return text.strip()


def system_prompt(path: Path = PROMPT_DIR / "style_guide.md") -> str:
    return HTML_COMMENT_RE.sub("", path.read_text(encoding="utf-8")).strip()


def load_examples(path: Path = PROMPT_DIR / "examples.md") -> list[dict]:
    text = HTML_COMMENT_RE.sub("", path.read_text(encoding="utf-8"))
    out = [
        {"source": m["source"], "lean": m["lean"].strip(), "english": m["english"].strip()}
        for m in EXAMPLE_RE.finditer(text)
    ]
    if not out:
        raise ValueError(f"no examples parsed from {path}")
    return out


def build_messages(lean: str, examples: list[dict] | None = None, system: str | None = None) -> list[dict]:
    examples = load_examples() if examples is None else examples
    system = system_prompt() if system is None else system
    msgs = [{"role": "system", "content": system}]
    for ex in examples:
        msgs.append({"role": "user", "content": USER_TEMPLATE.format(lean=lean_for_prompt(ex["lean"]))})
        msgs.append({"role": "assistant", "content": ex["english"]})
    msgs.append({"role": "user", "content": USER_TEMPLATE.format(lean=lean_for_prompt(lean))})
    return msgs


def fingerprint() -> str:
    blob = json.dumps({"system": system_prompt(), "examples": load_examples(), "user": USER_TEMPLATE},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]
