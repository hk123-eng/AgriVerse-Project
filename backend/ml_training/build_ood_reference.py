"""
Build the out-of-distribution (OOD) reference used by the disease pipeline.

Idea: the classifier always picks one of its 38 classes, even for a photo of a building.
We compare the image's embedding (MobileNetV2 pooled features, 1280-d, L2-normalized) with the
mean embedding of each class computed from PlantVillage leaves. If the best cosine similarity is
below a threshold, the image does not look like anything the model was trained on and the API
answers "inconclusive" instead of diagnosing.

Reference images: 15 per class from the PlantVillage test split, chosen with a different seed and
EXCLUDING the 20 per class used by evaluate_disease_model.py, so the evaluation stays unbiased.
Threshold: 1st percentile of similarity on a further 5-per-class held-out set.

Run from backend/:  python ml_training/build_ood_reference.py
Writes app/ml/artifacts/ood_reference.npz
"""
import json
import pathlib
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

import evaluate_disease_model as ev  # noqa: E402
from app.ml import disease_model as ml  # noqa: E402

OUT = ROOT.parent / "app" / "ml" / "artifacts" / "ood_reference.npz"
REF_PER_CLASS, HOLDOUT_PER_CLASS = 15, 5


def main() -> int:
    rows = ev.fetch_rows(ev.PV)
    by = defaultdict(list)
    for r in rows:
        by[int(r["label"])].append(r)

    # reproduce the evaluation sample so it can be excluded
    eval_rng = np.random.default_rng(ev.SEED)
    excluded = set()
    for label in sorted(by):
        g = by[label]
        for i in eval_rng.choice(len(g), size=min(20, len(g)), replace=False):
            excluded.add(g[int(i)]["_idx"])

    rng = np.random.default_rng(7)
    ref, hold = [], []
    for label in sorted(by):
        pool = [r for r in by[label] if r["_idx"] not in excluded]
        pick = rng.choice(len(pool), size=min(REF_PER_CLASS + HOLDOUT_PER_CLASS, len(pool)), replace=False)
        chosen = [pool[int(i)] for i in pick]
        ref += [(label, r) for r in chosen[:REF_PER_CLASS]]
        hold += [(label, r) for r in chosen[REF_PER_CLASS:]]

    with ThreadPoolExecutor(12) as ex:  # download in parallel; embedding runs sequentially below
        list(ex.map(lambda lr: ev.load_image(ev.PV, lr[1]), ref + hold))

    def embed(pairs):
        return np.array([ml.embedding(ev.load_image(ev.PV, r)) for _, r in pairs])

    E_ref, E_hold = embed(ref), embed(hold)
    L_ref = np.array([l for l, _ in ref])
    centroids = np.array([E_ref[L_ref == c].mean(0) for c in range(len(by))])
    centroids /= np.linalg.norm(centroids, axis=1, keepdims=True)
    sims = (E_hold @ centroids.T).max(1)
    threshold = float(np.round(np.percentile(sims, 1), 3))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT, centroids=centroids.astype(np.float32), threshold=np.float32(threshold))
    info = {"reference_images": len(ref), "holdout_images": len(hold), "threshold": round(threshold, 3),
            "holdout_similarity": {k: round(float(v), 3) for k, v in {"p1": np.percentile(sims, 1), "p5": np.percentile(sims, 5), "median": np.median(sims)}.items()}}
    (OUT.with_suffix(".json")).write_text(json.dumps(info, indent=2))
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
