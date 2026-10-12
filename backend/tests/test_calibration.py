"""Calibration, threshold and benchmark-helper logic used to select and run the disease model."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageOps

from app.ml import calibration as cal

ML = Path(__file__).resolve().parent.parent / "ml_training"
sys.path.insert(0, str(ML / "benchmark"))
sys.path.insert(0, str(ML / "selection"))
import common  # noqa: E402
import metrics as M  # noqa: E402


# ------------------------------------------------------------------ temperature scaling

def _overconfident(n=4000, k=5, seed=0, true_t=3.0):
    """Labels sampled from softmax(z), logits reported as true_t * z: a model over-confident by factor true_t."""
    rng = np.random.default_rng(seed)
    z = rng.normal(0, 1.5, size=(n, k))
    p = cal.softmax(z)
    y = np.array([rng.choice(k, p=row) for row in p])
    return z * true_t, y


def test_fit_temperature_recovers_known_overconfidence():
    logits, y = _overconfident(true_t=3.0)
    t = cal.fit_temperature(logits, y)
    assert 2.6 < t < 3.4
    assert cal.nll(logits, y, t) < cal.nll(logits, y, 1.0)


def test_temperature_reduces_ece_and_keeps_predictions():
    logits, y = _overconfident(true_t=3.0)
    t = cal.fit_temperature(logits, y)
    raw, calibrated = cal.softmax(logits), cal.softmax(logits, t)
    assert (raw.argmax(1) == calibrated.argmax(1)).all()
    ece_raw = cal.expected_calibration_error(raw.max(1), raw.argmax(1) == y)
    ece_cal = cal.expected_calibration_error(calibrated.max(1), calibrated.argmax(1) == y)
    assert ece_cal < ece_raw / 2
    assert ece_cal < 0.05


def test_softmax_rows_sum_to_one_and_handle_large_logits():
    p = cal.softmax(np.array([[1000.0, 0.0, -1000.0], [1.0, 1.0, 1.0]]), temperature=0.5)
    assert np.allclose(p.sum(1), 1.0)
    assert p[0, 0] == pytest.approx(1.0)
    assert np.allclose(p[1], 1 / 3)


def test_fit_temperature_rejects_empty():
    with pytest.raises(ValueError):
        cal.fit_temperature(np.zeros((0, 3)), np.zeros(0, dtype=int))


def test_ece_perfectly_calibrated_bins_is_zero():
    conf = np.array([0.25] * 4 + [0.75] * 4)
    correct = np.array([1, 0, 0, 0, 1, 1, 1, 0], dtype=bool)
    assert cal.expected_calibration_error(conf, correct, n_bins=10) == pytest.approx(0.0)
    bins = cal.reliability_bins(conf, correct, n_bins=10)
    assert sum(b["n"] for b in bins) == 8


# ------------------------------------------------------------------ answer / High thresholds

def test_choose_threshold_smallest_meeting_target():
    conf = np.array([0.99, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4])
    correct = np.array([1, 1, 1, 1, 0, 1, 0, 0], dtype=bool)
    # top-4 all correct; top-5 = 4/5 = 0.8; top-6 = 5/6 = 0.833
    assert cal.choose_threshold(conf, correct, 0.80, min_answered=1) == pytest.approx(0.6)
    assert cal.choose_threshold(conf, correct, 0.90, min_answered=1) == pytest.approx(0.8)
    assert cal.choose_threshold(conf, correct, 1.00, min_answered=1) == pytest.approx(0.8)


def test_choose_threshold_requires_minimum_answers():
    conf = np.array([0.99, 0.95, 0.5, 0.4])
    correct = np.array([1, 1, 0, 0], dtype=bool)
    assert cal.choose_threshold(conf, correct, 0.9, min_answered=3) == math.inf


def test_choose_threshold_unreachable_target_never_answers():
    conf = np.linspace(0.1, 0.9, 50)
    correct = np.zeros(50, dtype=bool)
    assert cal.choose_threshold(conf, correct, 0.5, min_answered=1) == math.inf


def test_choose_threshold_ties_are_answered_together():
    conf = np.array([0.9, 0.9, 0.9, 0.5])
    correct = np.array([1, 1, 0, 1], dtype=bool)
    # cannot answer only the two correct 0.9s: the tie block is 2/3 accurate
    assert cal.choose_threshold(conf, correct, 0.9, min_answered=1) == math.inf
    assert cal.choose_threshold(conf, correct, 0.6, min_answered=1) == pytest.approx(0.5)


def test_choose_threshold_ignores_ineligible_images():
    conf = np.array([0.99, 0.98, 0.7, 0.6])
    correct = np.array([0, 1, 1, 1], dtype=bool)
    eligible = np.array([False, True, True, True])   # the wrong one was rejected by the quality gate
    assert cal.choose_threshold(conf, correct, 1.0, eligible=eligible, min_answered=1) == pytest.approx(0.6)


@pytest.mark.parametrize("conf,level", [(0.97, "high"), (0.95, "high"), (0.9, "medium"), (0.7, "medium"),
                                        (0.69, "low"), (0.1, "low")])
def test_tier_mapping(conf, level):
    assert cal.tier(conf, answer_threshold=0.7, high_threshold=0.95) == level


def test_tier_never_high_when_not_answered():
    assert cal.tier(0.9, answer_threshold=math.inf, high_threshold=0.8) == "low"
    assert cal.tier(0.99, answer_threshold=0.7, high_threshold=math.inf) == "medium"


# ------------------------------------------------------------------ bootstrap metrics

def test_group_bootstrap_resamples_whole_groups():
    groups = np.array(["a", "a", "b", "c"])
    W = M.group_weights(groups, n_boot=200, seed=1)
    assert W.shape == (200, 4)
    assert (W[:, 0] == W[:, 1]).all()            # images of one photo always move together
    assert (W[:, [0, 2, 3]].sum(1) == 3).all()   # 3 groups drawn per resample


def test_selective_metrics_and_ci():
    correct = np.array([1, 1, 1, 0, 0, 1, 0, 1], dtype=bool)
    answered = np.array([1, 1, 1, 1, 0, 0, 0, 0], dtype=bool)
    high = np.array([1, 1, 0, 0, 0, 0, 0, 0], dtype=bool)
    s = M.selective(correct, answered, high, np.ones(8))
    assert s["coverage"] == pytest.approx(0.5)
    assert s["accuracy_when_answered"] == pytest.approx(0.75)
    assert s["wrong_answered_rate"] == pytest.approx(1 / 8)
    assert s["high_share"] == pytest.approx(0.25)
    assert s["accuracy_high"] == pytest.approx(1.0)
    W = M.group_weights(np.arange(8), 500, 3)
    ci = M.with_ci(s["coverage"], M.selective(correct, answered, high, W)["coverage"])
    assert ci["ci95"][0] <= 0.5 <= ci["ci95"][1]


def test_macro_f1_matches_sklearn():
    from sklearn.metrics import f1_score
    rng = np.random.default_rng(0)
    y, p = rng.integers(0, 5, 300), rng.integers(0, 5, 300)
    assert M.macro_f1(y, p, np.ones(300))[0] == pytest.approx(f1_score(y, p, average="macro"))


def test_ci_overlap():
    assert M.ci_overlap({"ci95": [0.1, 0.3]}, {"ci95": [0.25, 0.4]})
    assert not M.ci_overlap({"ci95": [0.1, 0.2]}, {"ci95": [0.25, 0.4]})


# ------------------------------------------------------------------ near-duplicate detection (leakage checks)

def _leafy(seed=0, size=128):
    rng = np.random.default_rng(seed)
    a = np.zeros((size, size, 3), np.uint8)
    a[..., 1] = 90 + (rng.random((size, size)) * 40).astype(np.uint8)
    cx, cy = rng.integers(30, 90, 2)
    yy, xx = np.mgrid[:size, :size]
    a[(xx - cx) ** 2 / 900 + (yy - cy) ** 2 / 300 < 1] = (120, 70, 30)
    return Image.fromarray(a)


def test_dihedral_phash_catches_flips_and_rotations():
    img = _leafy(1)
    h = common.dihedral_phashes(img)
    for variant in (ImageOps.mirror(img), ImageOps.flip(img), img.rotate(90), img.rotate(180)):
        hv = common.dihedral_phashes(variant)[0]
        d = common.hamming_matrix(np.array(h, dtype=np.uint64), np.array([hv], dtype=np.uint64)).min()
        assert d <= 3


def test_hamming_matrix_counts_bits():
    a = np.array([0, 0b1011], dtype=np.uint64)
    b = np.array([0, 0b1, np.uint64(2**64 - 1)], dtype=np.uint64)
    assert common.hamming_matrix(a, b).tolist() == [[0, 1, 64], [3, 2, 61]]


def test_label_mapping_targets_are_model_labels():
    mapping = common.load_mapping()
    assert set(mapping.values()) <= set(common.LABELS)
    assert sum(1 for (src, _) in mapping if src == "plantvillage") == 38
