"""Percentile bootstrap used by the sample-data generators (stdlib only).

Sample results are built as per-task score vectors (one 0/1 score per task, so
mean(score) = pass rate in the sample; G26), then tasks are resampled with
replacement within each suite. Resampling the same task indices for every
model keeps differences paired. The real engine (A8) does the same on real
result records; these numbers are design sample data, not results.
"""
import random

B = 4000          # bootstrap resamples
SEED = 20261210   # fixed, so the JSON is reproducible byte for byte
SIGMA = 0.6       # spread of model-specific noise around shared task difficulty


def make_vectors(n, passed_by_model, rng):
    """One 0/1 vector per model with exactly k passes; tasks share a difficulty
    so models agree on easy and hard tasks (paired correlation)."""
    diff = [rng.random() for _ in range(n)]
    out = {}
    for m, k in passed_by_model.items():
        score = [d + SIGMA * rng.gauss(0, 1) * 0.3 for d in diff]
        order = sorted(range(n), key=lambda i: score[i])
        v = [0] * n
        for i in order[:k]:
            v[i] = 1
        out[m] = v
    return out


def pct(xs, q):
    xs = sorted(xs)
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def ci95(xs):
    return [pct(xs, 0.025), pct(xs, 0.975)]


def boot_p(samples, point):
    """Two-sided p for H0: difference = 0, from the bootstrap distribution
    shifted to mean 0."""
    mean = sum(samples) / len(samples)
    hits = sum(1 for s in samples if abs(s - mean) >= abs(point))
    return max(hits, 1) / len(samples)


def resample(vectors_by_suite, suites, models, rng):
    """Yield B dicts {model: {suite: mean}} from stratified resamples."""
    for _ in range(B):
        res = {m: {} for m in models}
        for s in suites:
            vs = vectors_by_suite[s]
            n = len(next(iter(vs.values())))
            idx = [rng.randrange(n) for _ in range(n)]
            for m in models:
                v = vs[m]
                res[m][s] = sum(v[i] for i in idx) / n
        yield res
