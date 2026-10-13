"""
Step 2 of the classical disease-model experiment: extract features, train KNN / Random Forest / Logistic Regression /
SVM on them, and evaluate on held-out lab and field photos. Runs on a laptop CPU in a few minutes.

Feature sets
  handcrafted  67 numbers per image a person can explain: colour histograms (HSV), colour mean / spread, and leaf
               texture (Local Binary Patterns at two scales). No neural network involved.
  cnn          1,280 numbers per image from MobileNetV2 pre-trained on ImageNet only (timm mobilenetv2_100.ra_in1k).
               The network has never been trained on plant diseases; it is used as a frozen "image describer" and
               all disease knowledge comes from the classifiers trained here.

Training sets
  lab+field    PlantVillage lab photos + PlantDoc field leaf crops (main experiment)
  lab only     PlantVillage only, to show how lab-only training transfers to field photos

Hyper-parameters are chosen by 5-fold cross-validation on the training set only (crops of one field photo always stay
in one fold). The test images are used once, for the reported numbers.

Reference: the currently deployed model (linkanjarad MobileNetV2, fine-tuned on PlantVillage) on the same test images.
Its lab number is optimistic: it was trained on an augmented PlantVillage copy that may contain these test photos.

Run from backend/ after fetch_data.py:   python ml_training/classical/train_classical.py
Writes ml_training/results/classical/{results.json, *.png} and ml_training/data/classical/models/*.joblib
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import sys
import time
import warnings
from collections import Counter

import numpy as np
from PIL import Image, ImageOps

HERE = pathlib.Path(__file__).resolve().parent
ML = HERE.parent
BACKEND = ML.parent
sys.path.insert(0, str(ML / "benchmark"))
from common import LABELS  # noqa: E402

DATA = ML / "data"
WORK = DATA / "classical"
RESULTS = ML / "results" / "classical"
MODELS = WORK / "models"
SEED = 42
BACKBONE = "mobilenetv2_100.ra_in1k"
REFERENCE_LOCAL = BACKEND / "ml_models" / "mobilenet_v2_plant_disease"
REFERENCE_HF = "linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification"


# ==================================================================================================
# DATA LOADING
#   read the image list written by fetch_data.py
# ==================================================================================================

def stage(title: str) -> None:
    print(f"\n{'=' * 78}\n  {title}\n{'=' * 78}", flush=True)


def load_manifest() -> list[dict]:
    with open(WORK / "manifest.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["abspath"] = DATA / r["path"]
        r["group"] = r["photo"] or r["path"]
    return rows


def open_rgb(path: pathlib.Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


# ==================================================================================================
# FEATURE EXTRACTION
#   turn each photo into numbers: 67 handcrafted features, or 1,280 CNN features
# ==================================================================================================

def _lbp_hist(gray: np.ndarray, r: int) -> np.ndarray:
    """Rotation-invariant uniform LBP (8 neighbours at distance r): 10-bin normalised histogram."""
    g = gray.astype(np.int16)
    c = g[r:-r, r:-r]
    offs = [(-r, -r), (-r, 0), (-r, r), (0, r), (r, r), (r, 0), (r, -r), (0, -r)]
    h, w = g.shape
    bits = np.stack([(g[r + dy:h - r + dy, r + dx:w - r + dx] >= c) for dy, dx in offs]).astype(np.uint8)
    ones = bits.sum(0)
    transitions = (bits != np.roll(bits, 1, axis=0)).sum(0)
    code = np.where(transitions <= 2, ones, 9)
    hist = np.bincount(code.ravel(), minlength=10).astype(np.float32)
    return hist / hist.sum()


def handcrafted(img: Image.Image) -> np.ndarray:
    import cv2
    rgb = np.asarray(img.resize((128, 128), Image.BILINEAR))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    feats = []
    for ch, bins, top in ((0, 18, 180), (1, 8, 256), (2, 8, 256)):  # hue / saturation / brightness histograms
        h = np.histogram(hsv[..., ch], bins=bins, range=(0, top))[0].astype(np.float32)
        feats.append(h / h.sum())
    for arr in (rgb, hsv):  # colour mean and spread per channel
        x = arr.reshape(-1, 3).astype(np.float32) / 255
        feats += [x.mean(0), x.std(0)]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    feats += [_lbp_hist(gray, 1), _lbp_hist(gray, 3)]  # fine and coarse texture
    edges = cv2.Canny(gray, 80, 160)
    feats.append(np.array([edges.mean() / 255], dtype=np.float32))  # edge density
    return np.concatenate(feats)


# same order as handcrafted()
HANDCRAFTED_NAMES = ([f"hue_{i}" for i in range(18)] + [f"saturation_{i}" for i in range(8)] + [f"brightness_{i}" for i in range(8)]
                     + [f"{s}_{c}" for space in ("RGB", "HSV") for s in ("mean", "std") for c in space]
                     + [f"texture_fine_{i}" for i in range(10)] + [f"texture_coarse_{i}" for i in range(10)] + ["edge_density"])


class CNNFeatures:
    def __init__(self):
        import timm
        import torch
        self.torch = torch
        self.model = timm.create_model(BACKBONE, pretrained=True, num_classes=0).eval()  # num_classes=0: pooled features
        cfg = self.model.pretrained_cfg
        self.mean = np.array(cfg["mean"], dtype=np.float32)
        self.std = np.array(cfg["std"], dtype=np.float32)

    def __call__(self, imgs: list[Image.Image]) -> np.ndarray:
        batch = []
        for img in imgs:
            img = ImageOps.fit(img, (256, 256), Image.BICUBIC).crop((16, 16, 240, 240))  # resize + centre crop 224
            batch.append(((np.asarray(img, dtype=np.float32) / 255 - self.mean) / self.std).transpose(2, 0, 1))
        with self.torch.no_grad():
            return self.model(self.torch.from_numpy(np.stack(batch))).numpy()


def extract(rows: list[dict], name: str) -> np.ndarray:
    cache = WORK / f"features_{name}.npz"
    keys = np.array([r["path"] for r in rows])
    if cache.exists():
        z = np.load(cache, allow_pickle=False)
        if len(z["keys"]) == len(keys) and (z["keys"] == keys).all():
            print(f"  {name}: loaded {z['X'].shape} from cache", flush=True)
            return z["X"]
    t0 = time.time()
    if name == "handcrafted":
        X = np.stack([handcrafted(open_rgb(r["abspath"])) for r in rows])
    else:
        fx, X, bs = CNNFeatures(), [], 32
        for s in range(0, len(rows), bs):
            X.append(fx([open_rgb(r["abspath"]) for r in rows[s:s + bs]]))
            print(f"\r  {name}: {min(s + bs, len(rows))}/{len(rows)} images", end="", flush=True)
        X = np.concatenate(X)
        print()
    np.savez_compressed(cache, X=X.astype(np.float32), keys=keys)
    print(f"  {name}: {X.shape[1]} features per image, {len(rows)} images, "
          f"{1000 * (time.time() - t0) / len(rows):.1f} ms per image", flush=True)
    return X.astype(np.float32)


# ==================================================================================================
# CLASSIFIERS AND EVALUATION
#   KNN, Random Forest, Logistic Regression, SVM; test accuracy, F1, 95% intervals; deployed-model reference
# ==================================================================================================

def classifiers() -> dict:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    def scaled(est):
        return Pipeline([("scale", StandardScaler()), ("clf", est)])

    return {
        "KNN": (scaled(KNeighborsClassifier(weights="distance")),
                {"clf__n_neighbors": [1, 3, 5, 9, 15], "clf__metric": ["euclidean", "cosine"]}),
        "Random Forest": (Pipeline([("clf", RandomForestClassifier(n_estimators=400, random_state=SEED, n_jobs=-1,
                                                                   class_weight="balanced"))]),
                          {"clf__max_features": ["sqrt", 0.1], "clf__min_samples_leaf": [1, 3]}),
        "Logistic Regression": (scaled(LogisticRegression(max_iter=3000, class_weight="balanced")),
                                {"clf__C": [0.01, 0.1, 1.0]}),
        "SVM (RBF)": (scaled(SVC(kernel="rbf", probability=True, class_weight="balanced", random_state=SEED)),
                      {"clf__C": [1, 10, 100]}),
    }


def evaluate(model, X: np.ndarray, y: np.ndarray, groups: np.ndarray, bootstrap: int = 1000) -> dict:
    from sklearn.metrics import f1_score
    t0 = time.time()
    proba = model.predict_proba(X)
    ms = 1000 * (time.time() - t0) / len(X)
    classes = model.classes_
    pred = classes[proba.argmax(1)]
    top3 = classes[np.argsort(-proba, 1)[:, :3]]
    correct = pred == y
    present = sorted(set(y))
    # 95% interval for accuracy: resample source photos (several field crops share a photo)
    rng = np.random.default_rng(SEED)
    uniq, inv = np.unique(groups, return_inverse=True)
    per_g_correct = np.bincount(inv, weights=correct)
    per_g_n = np.bincount(inv)
    boots = []
    for _ in range(bootstrap):
        s = rng.integers(0, len(uniq), len(uniq))
        boots.append(per_g_correct[s].sum() / per_g_n[s].sum())
    recall = {c: round(float(correct[y == c].mean()), 3) for c in present}
    return {"n": int(len(y)), "accuracy": round(float(correct.mean()), 4),
            "accuracy_ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
            "macro_f1": round(float(f1_score(y, pred, labels=present, average="macro", zero_division=0)), 4),
            "top3_accuracy": round(float(np.mean([t in row for t, row in zip(y, top3)])), 4),
            "ms_per_image": round(ms, 3), "per_class_recall": recall,
            "_pred": pred}


def reference_model(rows: list[dict]) -> dict:
    """The deployed Hugging Face model on the same test images (no retraining)."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification
    src = str(REFERENCE_LOCAL) if REFERENCE_LOCAL.exists() else REFERENCE_HF
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        proc = AutoImageProcessor.from_pretrained(src)
        model = AutoModelForImageClassification.from_pretrained(src).eval()
    id2label = model.config.id2label
    out = {}
    for domain in ("lab", "field"):
        test = [r for r in rows if r["split"] == "test" and r["domain"] == domain]
        preds = []
        for s in range(0, len(test), 32):
            imgs = [open_rgb(r["abspath"]) for r in test[s:s + 32]]
            with torch.no_grad():
                logits = model(**proc(imgs, return_tensors="pt")).logits
            preds += [id2label[int(i)] for i in logits.argmax(1)]
        y = np.array([r["label"] for r in test])
        out[domain] = {"n": len(y), "accuracy": round(float(np.mean(np.array(preds) == y)), 4)}
    return out


# ==================================================================================================
# CHARTS
#   PNG figures for slides: comparison, confusion matrices, learning curve, feature importance, feature map
# ==================================================================================================

def short(label: str) -> str:
    return (label.replace("Healthy ", "").replace(" Plant", "") + (" (healthy)" if label.startswith("Healthy") else "")) \
        .replace("Corn (Maize)", "Corn").replace("Spider Mites or Two-spotted Spider Mite", "Spider Mites")


def fig_comparison(res: dict, ref: dict, path: pathlib.Path) -> None:
    import matplotlib.pyplot as plt
    names = list(res["lab+field"]["cnn"].keys())
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), sharey=True)
    for ax, domain, title in ((axes[0], "lab", "Lab photos (PlantVillage test)"), (axes[1], "field", "Field photos (PlantDoc test)")):
        x = np.arange(len(names))
        for k, (feat, color) in enumerate((("handcrafted", "#9aa5b1"), ("cnn", "#2f7d4f"))):
            vals = [res["lab+field"][feat][n]["test"][domain]["accuracy"] for n in names]
            ci = np.array([res["lab+field"][feat][n]["test"][domain]["accuracy_ci95"] for n in names])
            bars = ax.bar(x + (k - 0.5) * 0.38, vals, 0.38, color=color, label=f"{feat} features",
                          yerr=[np.array(vals) - ci[:, 0], ci[:, 1] - np.array(vals)], capsize=3, error_kw={"lw": 1})
            for b, v in zip(bars, vals):
                ax.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.0%}", ha="center", fontsize=8)
        ax.axhline(ref[domain]["accuracy"], color="#c0392b", ls="--", lw=1.2, label=f"deployed model ({ref[domain]['accuracy']:.0%})")
        ax.set_xticks(x, names)
        ax.set_title(title)
        ax.set_ylim(0, 1.08)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Test accuracy (top-1)")
    axes[1].legend(loc="upper right", fontsize=8, frameon=False)
    fig.suptitle("Classical classifiers trained on lab + field photos (bars: 95% interval)", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_confusion(y: np.ndarray, pred: np.ndarray, title: str, path: pathlib.Path) -> None:
    import matplotlib.pyplot as plt
    from sklearn.metrics import confusion_matrix
    labels = sorted(set(y) | set(pred))
    cm = confusion_matrix(y, pred, labels=labels).astype(float)
    cm = np.divide(cm, cm.sum(1, keepdims=True), out=np.zeros_like(cm), where=cm.sum(1, keepdims=True) > 0)
    n = len(labels)
    fig, ax = plt.subplots(figsize=(0.32 * n + 3, 0.32 * n + 2))
    ax.imshow(cm, cmap="Greens", vmin=0, vmax=1)
    ax.set_xticks(range(n), [short(l) for l in labels], rotation=90, fontsize=7)
    ax.set_yticks(range(n), [short(l) for l in labels], fontsize=7)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_learning_curve(curve: dict, path: pathlib.Path) -> None:
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    colors = {"KNN": "#e67e22", "Random Forest": "#2f7d4f", "Logistic Regression": "#2c6fbb", "SVM (RBF)": "#8e44ad"}
    for ax, domain in zip(axes, ("lab", "field")):
        for name, pts in curve.items():
            ax.plot([p["train_images"] for p in pts], [p[domain] for p in pts], "o-", color=colors[name], label=name, ms=4)
        ax.set_title(f"{domain.capitalize()} test accuracy vs training-set size")
        ax.set_xlabel("Training images")
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.grid(alpha=0.3)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Accuracy")
    axes[0].legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_importance(imp: list, path: pathlib.Path) -> None:
    import matplotlib.pyplot as plt
    names, vals = zip(*imp[:15][::-1])
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.barh(names, vals, color="#2f7d4f")
    ax.set_xlabel("Importance (mean decrease in impurity)")
    ax.set_title("Random Forest: most useful handcrafted features", fontsize=10)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_embedding(X: np.ndarray, rows: list[dict], path: pathlib.Path) -> None:
    """2-D map of the CNN features (PCA then t-SNE), coloured by crop, lab vs field marked."""
    import matplotlib.pyplot as plt
    from sklearn.decomposition import PCA
    from sklearn.manifold import TSNE
    Z = TSNE(n_components=2, random_state=SEED, init="pca", perplexity=30).fit_transform(PCA(50, random_state=SEED).fit_transform(X))
    crops = np.array([short(r["label"]).split(" ")[0].replace("(healthy)", "") for r in rows])
    domain = np.array([r["domain"] for r in rows])
    fig, ax = plt.subplots(figsize=(8.5, 6.5))
    cmap = plt.get_cmap("tab20")
    for k, c in enumerate(sorted(set(crops))):
        for d, marker in (("lab", "o"), ("field", "^")):
            m = (crops == c) & (domain == d)
            ax.scatter(Z[m, 0], Z[m, 1], s=9 if d == "lab" else 18, marker=marker, color=cmap(k % 20), alpha=0.7,
                       label=c if d == "lab" else None, edgecolors="none")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("CNN features of the training images (t-SNE), circles = lab, triangles = field", fontsize=10)
    ax.legend(fontsize=7, markerscale=2, frameon=False, loc="center left", bbox_to_anchor=(1, 0.5))
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ==================================================================================================
# MAIN PIPELINE
#   runs stages 1-6: data, features, training with cross-validation, reference, analyses, saving
# ==================================================================================================

def main() -> int:
    import joblib
    from sklearn.base import clone
    from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold

    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-reference", action="store_true", help="do not evaluate the deployed model")
    args = ap.parse_args()
    t_start = time.time()
    RESULTS.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)

    stage("1. Data")
    rows = load_manifest()
    counts = Counter((r["domain"], r["split"]) for r in rows)
    for (d, s), n in sorted(counts.items()):
        print(f"  {d:6s} {s:5s} {n:5d} images, {len({r['label'] for r in rows if r['domain'] == d and r['split'] == s})} classes")
    y_all = np.array([r["label"] for r in rows])
    g_all = np.array([r["group"] for r in rows])
    is_train = np.array([r["split"] == "train" for r in rows])
    dom = np.array([r["domain"] for r in rows])

    stage("2. Feature extraction")
    feats = {"handcrafted": extract(rows, "handcrafted"), "cnn": extract(rows, "cnn")}

    stage("3. Training (5-fold cross-validation picks the hyper-parameters)")
    res, best_models, preds = {}, {}, {}
    for train_set, train_mask in (("lab+field", is_train), ("lab only", is_train & (dom == "lab"))):
        res[train_set] = {}
        for feat, X in feats.items():
            res[train_set][feat] = {}
            for name, (est, grid) in classifiers().items():
                t0 = time.time()
                cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")  # classes with < 5 field examples
                    search = GridSearchCV(est, grid, cv=cv, scoring="f1_macro", n_jobs=-1)
                    search.fit(X[train_mask], y_all[train_mask], groups=g_all[train_mask])
                train_s = time.time() - t0
                model = search.best_estimator_
                entry = {"best_params": {k.replace("clf__", ""): v for k, v in search.best_params_.items()},
                         "cv_macro_f1": round(float(search.best_score_), 4), "train_seconds": round(train_s, 1),
                         "train_images": int(train_mask.sum()), "cv_grid": [
                             {"params": {k.replace("clf__", ""): v for k, v in p.items()}, "macro_f1": round(float(s), 4)}
                             for p, s in zip(search.cv_results_["params"], search.cv_results_["mean_test_score"])],
                         "test": {}}
                for domain in ("lab", "field"):
                    m = ~is_train & (dom == domain)
                    ev = evaluate(model, X[m], y_all[m], g_all[m])
                    preds[(train_set, feat, name, domain)] = ev.pop("_pred")
                    entry["test"][domain] = ev
                res[train_set][feat][name] = entry
                best_models[(train_set, feat, name)] = model
                print(f"  [{train_set:9s}] {feat:11s} {name:20s} CV F1 {entry['cv_macro_f1']:.3f} | "
                      f"test lab {entry['test']['lab']['accuracy']:.1%}  field {entry['test']['field']['accuracy']:.1%} | "
                      f"{train_s:5.1f}s  {entry['best_params']}", flush=True)

    stage("4. Reference: the currently deployed model on the same test images")
    ref = {"lab": {"accuracy": float("nan")}, "field": {"accuracy": float("nan")}}
    if not args.skip_reference:
        ref = reference_model(rows)
        print(f"  lab {ref['lab']['accuracy']:.1%}   field {ref['field']['accuracy']:.1%}   "
              "(lab is optimistic: it was trained on PlantVillage)")

    stage("5. Extra analyses for the report")
    main_res = res["lab+field"]["cnn"]
    best_name = max(main_res, key=lambda n: (main_res[n]["cv_macro_f1"]))  # chosen by CV, not by test score
    print(f"  best classifier by cross-validation (cnn features, lab+field): {best_name}")
    # learning curve with the chosen hyper-parameters
    rng = np.random.default_rng(SEED)
    tr_idx = np.nonzero(is_train)[0]
    curve = {}
    Xc = feats["cnn"]
    for name in main_res:
        curve[name] = []
        for frac in (0.1, 0.25, 0.5, 0.75, 1.0):
            sub = tr_idx if frac == 1.0 else rng.choice(tr_idx, int(frac * len(tr_idx)), replace=False)
            m = clone(best_models[("lab+field", "cnn", name)])
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m.fit(Xc[sub], y_all[sub])
            pt = {"train_images": int(len(sub))}
            for domain in ("lab", "field"):
                mm = ~is_train & (dom == domain)
                pt[domain] = round(float(np.mean(m.predict(Xc[mm]) == y_all[mm])), 4)
            curve[name].append(pt)
        print(f"  learning curve {name:20s} " + "  ".join(f"{p['train_images']}:{p['field']:.0%}" for p in curve[name]))
    rf = best_models[("lab+field", "handcrafted", "Random Forest")].named_steps["clf"]
    importance = sorted(zip(HANDCRAFTED_NAMES, rf.feature_importances_.round(4).tolist()), key=lambda t: -t[1])

    stage("6. Saving results, figures and models")
    fig_comparison(res, ref, RESULTS / "comparison.png")
    for domain in ("lab", "field"):
        m = ~is_train & (dom == domain)
        fig_confusion(y_all[m], preds[("lab+field", "cnn", best_name, domain)],
                      f"{best_name} on CNN features: {domain} test photos (row-normalised)", RESULTS / f"confusion_{domain}.png")
    fig_learning_curve(curve, RESULTS / "learning_curve.png")
    fig_importance(importance, RESULTS / "rf_feature_importance.png")
    fig_embedding(Xc[is_train], [r for r in rows if r["split"] == "train"], RESULTS / "feature_map.png")
    for (ts, feat, name), model in best_models.items():
        if ts == "lab+field":
            joblib.dump({"model": model, "features": feat, "backbone": BACKBONE if feat == "cnn" else None},
                        MODELS / f"{feat}_{name.split(' ')[0].lower()}.joblib", compress=3)
    fetch = json.loads((WORK / "fetch_report.json").read_text())
    out = {"created": time.strftime("%Y-%m-%d %H:%M"), "data": {f"{d}_{s}": n for (d, s), n in counts.items()},
           "fetch": fetch, "backbone": BACKBONE, "results": res, "reference": ref, "best_by_cv": best_name,
           "learning_curve": curve, "rf_handcrafted_importance": importance[:20],
           "total_seconds": round(time.time() - t_start)}
    (RESULTS / "results.json").write_text(json.dumps(out, indent=2))
    print(f"  wrote {RESULTS.relative_to(BACKEND)}/ (results.json + 6 figures), models in {MODELS.relative_to(BACKEND)}/")
    print(f"  total time {out['total_seconds']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
