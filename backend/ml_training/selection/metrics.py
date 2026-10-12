"""
Metrics with cluster-bootstrap 95% confidence intervals.

Several field crops come from one photo and several PlantVillage images show one leaf, so images are not
independent: the bootstrap resamples whole groups (photo / leaf group) with replacement and recomputes every
metric with the resulting per-image weights. Paired differences between two candidates use the same resamples.
"""
from __future__ import annotations

import numpy as np

N_CLASSES = 38


def group_weights(groups: np.ndarray, n_boot: int, seed: int) -> np.ndarray:
    """(n_boot, n_images) weights: how often each image's group was drawn in each resample."""
    uniq, inv = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    counts = np.zeros((n_boot, len(uniq)), dtype=np.float32)
    for b in range(n_boot):
        counts[b] = np.bincount(draws[b], minlength=len(uniq))
    return counts[:, inv]


def _safe_div(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    out = np.full(np.broadcast(a, b).shape, np.nan)
    np.divide(a, b, out=out, where=b > 0)
    return out


def accuracy(correct, w):
    return _safe_div((w * correct).sum(-1), w.sum(-1))


def macro_f1(y, pred, w, classes=None):
    """Macro F1 over the classes present in y (unweighted mean over classes)."""
    classes = np.unique(y) if classes is None else classes
    w = np.atleast_2d(w)
    f1s = []
    for c in classes:
        tp = (w * ((pred == c) & (y == c))).sum(-1)
        fp = (w * ((pred == c) & (y != c))).sum(-1)
        fn = (w * ((pred != c) & (y == c))).sum(-1)
        f1s.append(_safe_div(2 * tp, 2 * tp + fp + fn))
    return np.nanmean(np.stack(f1s), axis=0)


def per_class_recall(y, pred) -> dict[int, dict]:
    out = {}
    for c in np.unique(y):
        m = y == c
        out[int(c)] = {"n": int(m.sum()), "correct": int((pred[m] == c).sum()), "recall": round(float((pred[m] == c).mean()), 3)}
    return out


def selective(correct, answered, high, w):
    """Coverage, accuracy when answered, wrong-but-answered rate, High share and accuracy (weighted)."""
    tot = w.sum(-1)
    ans = (w * answered).sum(-1)
    hi = (w * high).sum(-1)
    return {
        "coverage": _safe_div(ans, tot),
        "accuracy_when_answered": _safe_div((w * (answered & correct)).sum(-1), ans),
        "wrong_answered_rate": _safe_div((w * (answered & ~correct)).sum(-1), tot),
        "high_share": _safe_div(hi, tot),
        "accuracy_high": _safe_div((w * (high & correct)).sum(-1), hi),
    }


def with_ci(point, boot) -> dict:
    boot = np.asarray(boot, dtype=np.float64)
    boot = boot[~np.isnan(boot)]
    p = float(point) if point is not None and not np.isnan(point) else None
    if p is None or len(boot) < 100:
        return {"value": None if p is None else round(p, 4), "ci95": None}
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {"value": round(p, 4), "ci95": [round(float(lo), 4), round(float(hi), 4)]}


def ci_overlap(a: dict, b: dict) -> bool:
    if not a.get("ci95") or not b.get("ci95"):
        return True
    return not (a["ci95"][0] > b["ci95"][1] or b["ci95"][0] > a["ci95"][1])
