#!/usr/bin/env bash
# Rebuild the data that is too big for GitHub (data/raw/herald.jsonl, data/processed/train.jsonl).
# Needs internet (downloads FrenzyMath/Herald_proofs from Hugging Face) and `uv sync` first.
#   bash get_herald.sh
# The split rebuild was checked on 2026-12-10: byte-identical to the train/val/eval/test files used in the project.
set -e
uv run python collect/herald.py --out data/raw/herald.jsonl
uv run python collect/build_splits.py --heldout-blueprints pfr unit_fractions
cat data/processed/stats.json
