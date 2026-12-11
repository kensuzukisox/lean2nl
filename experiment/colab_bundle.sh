#!/bin/bash
# Pack everything training needs into dist/lean2nl_colab.zip, to upload to Google Drive (see docs/COLAB.md).
# Code, prompt, environment files and the train/val data only: no eval/test data, outputs or cloned repos.
set -e
cd "$(dirname "$0")/.."
mkdir -p dist
rm -f dist/lean2nl_colab.zip
zip -r -q dist/lean2nl_colab.zip \
    pyproject.toml uv.lock README.md \
    experiment/*.py collect/*.py collect/latex_macros.json collect/vendor \
    prompts/style_guide.md prompts/examples.md \
    data/processed/train.jsonl data/processed/val.jsonl \
    -x '*__pycache__*'
ls -lh dist/lean2nl_colab.zip
