"""Lean-text similarity for near-duplicate removal (eval proofs vs training data).

Similarity = Jaccard index of token 3-gram sets of the comment-free Lean code.
Tokens are identifiers/numbers (`Subgroup.mul_mem`, `h₁`) and single symbols. Computed
exactly with one sparse matrix product: |A ∩ B| = A·Bᵀ for binary shingle vectors.
"""
from __future__ import annotations

import re
import zlib

import numpy as np
from scipy import sparse

from common import strip_lean_comments

TOKEN_RE = re.compile(r"[\w.'₀-₉]+|[^\w\s]")
DIM = 1 << 24  # hashed shingle space; collisions are negligible at this size


def shingles(lean: str, k: int = 3) -> set[int]:
    toks = TOKEN_RE.findall(strip_lean_comments(lean))
    if len(toks) < k:
        toks = toks + [""] * (k - len(toks))
    return {zlib.crc32("\x1f".join(toks[i : i + k]).encode()) % DIM for i in range(len(toks) - k + 1)}


def _matrix(texts: list[str], k: int) -> sparse.csr_matrix:
    rows, cols = [], []
    for i, t in enumerate(texts):
        s = shingles(t, k)
        rows.extend([i] * len(s))
        cols.extend(s)
    data = np.ones(len(rows), dtype=np.float32)
    return sparse.csr_matrix((data, (rows, cols)), shape=(len(texts), DIM))


def max_jaccard(queries: list[str], corpus: list[str], k: int = 3, chunk: int = 5000) -> tuple[np.ndarray, np.ndarray]:
    """For each corpus text: (highest Jaccard to any query, index of that query).

    Returns two arrays of length len(corpus). With no queries, scores are all 0 and
    indices all -1.
    """
    n = len(corpus)
    if not queries or not n:
        return np.zeros(n), np.full(n, -1)
    q = _matrix(queries, k)
    q_sizes = np.asarray(q.sum(axis=1)).ravel()
    best, arg = np.zeros(n), np.full(n, -1)
    for start in range(0, n, chunk):
        c = _matrix(corpus[start : start + chunk], k)
        c_sizes = np.asarray(c.sum(axis=1)).ravel()
        inter = (c @ q.T).toarray()  # (chunk, n_queries)
        union = c_sizes[:, None] + q_sizes[None, :] - inter
        jac = np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)
        best[start : start + len(c_sizes)] = jac.max(axis=1)
        arg[start : start + len(c_sizes)] = jac.argmax(axis=1)
    return best, arg
