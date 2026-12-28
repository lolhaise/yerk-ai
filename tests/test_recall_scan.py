"""Checks that the meaning search's scan on three threads gives the scan of one, score for score to the last bit and in the same order: on a
store of several blocks whose last is filled in part, at every length of that part where a step of the scan ends beside it, and with two
searches at once on the same threads. The scan as it was is kept here beside it. Both run in a process of their own on one BLAS thread, as
yerk-index does: more of them share a product out by their own count and round its rows otherwise. Every value here is a placeholder."""
import functools
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from yerk_ai import embeddings
from yerk_ai.embeddings import BLOCK, DIM, STEP

PARTS = (0, 1, 2, 3, 777, STEP - 1, STEP, STEP + 1, STEP + 2, 2 * STEP + 1, 2 * STEP + 5)      # rows in the last block of three


def plain(blocks: list[np.ndarray], n: int, qf: np.ndarray) -> np.ndarray:
    """The scan as it was: a block at a time on the caller's thread, its filled part widened whole and one product of it."""
    scores = np.empty(n, dtype=np.float32)
    for b, block in enumerate(blocks):
        if (lo := b * BLOCK) >= n:
            break
        hi = min(lo + BLOCK, n)
        scores[lo:hi] = block[:hi - lo].astype(np.float32) @ qf
    return scores


def was(store: embeddings.Vectors, q: np.ndarray, k: int) -> list[tuple[str, float]]:
    """Vectors.search as it was, on that scan."""
    n, shas = store.n, store.shas
    scores = plain(store.blocks, n, store.narrow(np.asarray(q, dtype=np.float32)[None, :])[0])
    k = min(k, n)
    top = np.argpartition(-scores, k - 1)[:k]
    top = top[np.argsort(-scores[top], kind="stable")]
    return [(shas[i // BLOCK][i % BLOCK].tobytes().hex(), float(scores[i])) for i in top]


def child() -> dict:
    """What the scans gave, asked by `told` in a process of its own: scores by their bytes, hits with their hashes and in their order."""
    rng = np.random.default_rng(5)
    vecs = rng.standard_normal((3 * BLOCK + STEP + 1, DIM), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    shas, qs = [hashlib.sha1(str(i).encode()).hexdigest() for i in range(len(vecs))], vecs[[7, BLOCK + 9, 2 * BLOCK]] * 0.8 + 0.01
    one, three, narrow = (embeddings.Vectors(DIM, width, threads) for width, threads in ((DIM, 1), (DIM, 3), (100, 3)))
    for s in (three, narrow):
        s.add(shas, vecs)
    qf, got, out = three.narrow(qs[:1])[0], dict[int, list[tuple[str, float]]](), {}
    for n in [2 * BLOCK + part for part in PARTS]:
        want = plain(three.blocks, n, qf).tobytes()
        out[str(n - 2 * BLOCK)] = [s.scan(three.blocks, n, qf).tobytes() == want for s in (one, three)]
    out["narrower"] = narrow.search(qs[1], 80) == was(narrow, qs[1], 80)
    asked = [threading.Thread(target=lambda n=n, q=q: got.update({n: three.search(q, 200)})) for n, q in enumerate([*qs] * 2)]
    for t in asked:
        t.start()
    for t in asked:
        t.join()
    out["at once"] = [got[n] for n in range(6)] == [was(three, q, 200) for q in qs] * 2
    return out


@functools.cache
def told() -> dict:
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root), **dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"), "1")}
    p = subprocess.run([sys.executable, __file__], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@pytest.mark.parametrize("part", PARTS)
def test_the_scan_on_three_threads_gives_the_plain_scans_scores_to_the_bit(part):
    """The last of three blocks holds `part` rows, scanned on one thread and on three. One row past a step is the length at which a step of
    its own would round that row otherwise."""
    assert told()[str(part)] == [True, True]


def test_searches_at_once_on_the_same_threads_and_a_narrower_store_give_the_plain_scans_hits():
    assert told()["at once"] and told()["narrower"]


def test_one_thread_in_the_units_environment_is_a_scan_on_the_callers_own(monkeypatch):
    def scanning() -> set[threading.Thread]:
        return {t for t in threading.enumerate() if t.name.startswith("yerk-index-scan")}

    def store(said: str) -> embeddings.Vectors:
        monkeypatch.setenv("YERK_SCAN_THREADS", said)
        s = embeddings.Vectors(4)
        s.add([f"{i:040x}" for i in range(BLOCK + 9)], np.eye(4, dtype=np.float32)[np.arange(BLOCK + 9) % 4])
        return s
    before = scanning()
    assert len(store("1").search(np.eye(4)[1], 5)) == 5 and scanning() == before          # no thread but the caller's
    for said, threads in (("", 3), ("two", 3), ("2", 2), ("1", 1), ("0", 1)):             # what is no count is as none said
        pool = store(said).pool
        assert (pool._max_workers if pool else 1) == threads, said
    s = store("")
    assert len(s.search(np.eye(4)[1], 5)) == 5 and 0 < len(scanning() - before) <= 3 == embeddings.SCAN_THREADS


if __name__ == "__main__":
    print(json.dumps(child()))
