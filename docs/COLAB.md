# Training on Google Colab

The project lives in a Google Drive folder, so everything training writes (logs, adapters, resume
checkpoints) survives if Colab disconnects. Each grey box below is one Colab cell: copy it in and press
the ▶ button.

## Once, on the Mac: make the upload file

```bash
./experiment/colab_bundle.sh
```

This writes `dist/lean2nl_colab.zip` (~28 MB: code, prompt, environment files, train/val data).
Open <https://drive.google.com>, and drag the zip into **My Drive** (the top level, not a subfolder).
If you change code later, make the zip again and upload it over the old one.

## In Colab

1. Go to <https://colab.research.google.com> → **New notebook**.
2. Menu **Runtime → Change runtime type → L4 GPU → Save**.

**Cell 1. Connect Google Drive** (it asks for permission; allow it):

```python
from google.colab import drive
drive.mount('/content/drive')
```

**Cell 2. Unpack the project and install the environment** (~5 min; run once per session):

```bash
%%bash
set -e
mkdir -p /content/drive/MyDrive/lean2nl && cd /content/drive/MyDrive/lean2nl
unzip -q -o ../lean2nl_colab.zip   # updates code + data; never touches runs/ or checkpoints/
pip install -q uv
UV_PROJECT_ENVIRONMENT=/content/venv uv sync --frozen --extra cuda
nvidia-smi --query-gpu=name,memory.total --format=csv
```

The last line should say `NVIDIA L4, 23034 MiB` (or similar).

If the zip is inside a Drive folder rather than at the top level of My Drive, give its full path in quotes,
e.g. `unzip -q -o "/content/drive/MyDrive/COMP 395 Deep Learning Final Project/lean2nl_colab.zip"`.
The project itself still unpacks into `MyDrive/lean2nl`, so the other cells don't change.

**Cell 3. A short check with the real model** (a few minutes; do it once):

```bash
!cd /content/drive/MyDrive/lean2nl && PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True UV_PROJECT_ENVIRONMENT=/content/venv uv run --frozen python experiment/train.py --condition human --check
```

Look for two things:

- **No line saying** `chunk_gated_delta_rule is falling back ... flash-linear-attention is not installed`. If you see it, the fast GPU kernels are missing and training is several times slower. Stop and ask.
  - A similar line about `causal_conv1d` is fine: that layer is small.
- The last lines say `done in … min` and `peak GPU memory: … GB`.

**Cell 4. The real runs, one at a time, in this order** (from PROTOCOL.md). Change only the condition name:

```bash
!cd /content/drive/MyDrive/lean2nl && PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True UV_PROJECT_ENVIRONMENT=/content/venv uv run --frozen python experiment/train.py --condition human --resume
```

| Order | `--condition` | Estimated time on an L4 |
|---|---|---|
| 1 | `human` | ~1 h. Note the `tok/s` it prints, which gives the real speed |
| 2 | `both` | ~6 h (the main model) |
| 3 | `herald_matched` | ~1 h |
| 4 | `herald_large` | ~5.5 h (dropped first if time runs out) |

`--resume` is always safe to include. If nothing has been saved yet, it starts fresh.

`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` stops GPU memory from fragmenting. Without it, the first
`human` run printed `CUDACachingAllocator … OOM` warnings during the step-0 validation, where the vocabulary scores for one
long proof need ~1.5 GB in one piece. It changes no results.

To restart a run from scratch, which you never need to do after a disconnect, delete `runs/<condition>` and
`checkpoints/<condition>` in Drive first. Otherwise the new run's logs are added after the old ones.

**Optional: watch the curves live** (in a new cell, while nothing else is running, or in a second notebook):

```python
%load_ext tensorboard
%tensorboard --logdir /content/drive/MyDrive/lean2nl/runs
```

## Switch the notebook off when the last run ends

Colab charges units for as long as a notebook is connected, even when nothing is running. To stop automatically after
the last queued run, queue this as the **last** cell:

```python
from google.colab import runtime
runtime.unassign()
```

## If Colab disconnects

Run Cells 1 and 2 again, then the **same** Cell 4 command. Because of `--resume`, it continues from its last
save (every ~15 minutes and at each epoch end) and gives exactly the same result as an uninterrupted run.

Keep the browser tab open and the laptop awake while a run is going.

## Afterwards: bring the results to the Mac

From Drive's `lean2nl` folder, download into the same places in the project on the Mac:

- `runs/<condition>/` (all of it: the training logs, which go in the repo);
- `checkpoints/<condition>/epoch2/` (the adapter we evaluate).

`checkpoints/<condition>/resume.pt` isn't needed on the Mac.
