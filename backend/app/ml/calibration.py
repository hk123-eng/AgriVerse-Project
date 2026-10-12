"""
Confidence calibration and "answer or say inconclusive" thresholds.

Used offline by ml_training/selection (fitting, on VALIDATION data only) and at runtime by the
disease pipeline (applying a fitted temperature and the stored thresholds). Pure numpy/scipy so
it can be unit tested without torch.

Definitions
- Temperature scaling: calibrated probabilities = softmax(logits / T), with one scalar T > 0
  fitted by minimising negative log-likelihood on validation logits (Guo et al., 2017).
  T > 1 softens over-confident models; it never changes the top-1 label.
- Expected calibration error (ECE): equal-width confidence bins; sum over bins of
  (bin share) x |accuracy in bin - mean confidence in bin|.
- Answer threshold: the smallest confidence t such that, on validation, the images with
  confidence >= t have accuracy >= the target ("accuracy when answered") and there are at least
  `min_answered` of them. If no t qualifies the threshold is +inf (the model never answers).
"""
from __future__ import annotations

import math

import numpy as np


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    z = np.asarray(logits, dtype=np.float64) / float(temperature)
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def nll(logits: np.ndarray, labels: np.ndarray, temperature: float = 1.0) -> float:
    z = np.asarray(logits, dtype=np.float64) / float(temperature)
    z = z - z.max(axis=1, keepdims=True)
    log_probs = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
    return float(-log_probs[np.arange(len(labels)), labels].mean())


def fit_temperature(logits: np.ndarray, labels: np.ndarray, bounds: tuple[float, float] = (0.05, 20.0)) -> float:
    """Scalar temperature minimising NLL on (validation) logits. Searched on log T."""
    from scipy.optimize import minimize_scalar

    logits = np.asarray(logits, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.int64)
    if len(labels) == 0:
        raise ValueError("cannot fit a temperature on zero samples")
    res = minimize_scalar(lambda lt: nll(logits, labels, math.exp(lt)),
                          bounds=(math.log(bounds[0]), math.log(bounds[1])), method="bounded",
                          options={"xatol": 1e-4})
    return float(math.exp(res.x))


def reliability_bins(confidence: np.ndarray, correct: np.ndarray, n_bins: int = 15) -> list[dict]:
    confidence = np.asarray(confidence, dtype=np.float64)
    correct = np.asarray(correct, dtype=np.float64)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    # bin i holds (edges[i], edges[i+1]]; confidence 0 goes into the first bin
    idx = np.clip(np.searchsorted(edges, confidence, side="left") - 1, 0, n_bins - 1)
    out = []
    for i in range(n_bins):
        m = idx == i
        n = int(m.sum())
        out.append({"lo": float(edges[i]), "hi": float(edges[i + 1]), "n": n,
                    "accuracy": float(correct[m].mean()) if n else None,
                    "confidence": float(confidence[m].mean()) if n else None})
    return out


def expected_calibration_error(confidence: np.ndarray, correct: np.ndarray, n_bins: int = 15) -> float:
    total = len(confidence)
    if total == 0:
        return float("nan")
    return float(sum(b["n"] / total * abs(b["accuracy"] - b["confidence"])
                     for b in reliability_bins(confidence, correct, n_bins) if b["n"]))


def choose_threshold(confidence: np.ndarray, correct: np.ndarray, target_accuracy: float,
                     eligible: np.ndarray | None = None, min_answered: int = 30) -> float:
    """Smallest threshold whose accuracy-when-answered on this (validation) data is >= target.

    eligible: optional boolean mask of images that would reach the classifier at all (passed the
    quality gate and the out-of-range check). Ineligible images are never answered whatever the
    threshold, so they are excluded from the search but still count as unanswered downstream.
    Returns math.inf when no threshold reaches the target with >= min_answered answers.
    """
    confidence = np.asarray(confidence, dtype=np.float64)
    correct = np.asarray(correct, dtype=bool)
    if eligible is not None:
        eligible = np.asarray(eligible, dtype=bool)
        confidence, correct = confidence[eligible], correct[eligible]
    if len(confidence) == 0:
        return math.inf
    order = np.argsort(-confidence, kind="stable")
    conf_sorted, corr_sorted = confidence[order], correct[order]
    cum_acc = np.cumsum(corr_sorted) / np.arange(1, len(corr_sorted) + 1)
    best = math.inf
    for k in range(len(conf_sorted)):
        # answering the k+1 most confident images means threshold = conf_sorted[k]; ties are all
        # answered together, so only evaluate at the last element of a tie block
        if k + 1 < len(conf_sorted) and conf_sorted[k + 1] == conf_sorted[k]:
            continue
        if k + 1 >= min_answered and cum_acc[k] >= target_accuracy:
            best = float(conf_sorted[k])
    return best


def tier(confidence: float, answer_threshold: float, high_threshold: float) -> str:
    """'high' / 'medium' / 'low' (low = inconclusive, no diagnosis shown)."""
    if confidence >= high_threshold and confidence >= answer_threshold:
        return "high"
    if confidence >= answer_threshold:
        return "medium"
    return "low"
