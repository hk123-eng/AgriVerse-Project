"""
Live demo: classify one leaf photo with every classifier trained by train_classical.py (top-3 each).

Run from backend/:   python ml_training/classical/predict_demo.py path/to/leaf.jpg
"""
import argparse
import pathlib
import sys
import time
import warnings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import train_classical as T  # noqa: E402


def main() -> int:
    import joblib
    import numpy as np
    ap = argparse.ArgumentParser()
    ap.add_argument("image", type=pathlib.Path)
    args = ap.parse_args()
    files = sorted(T.MODELS.glob("*.joblib"))
    if not files:
        print("No trained models found. Run ml_training/classical/train_classical.py first.")
        return 1
    img = T.open_rgb(args.image)
    t0 = time.time()
    feats = {"handcrafted": T.handcrafted(img)[None], "cnn": T.CNNFeatures()([img])}
    print(f"\n{args.image.name}: features extracted in {1000 * (time.time() - t0):.0f} ms\n")
    for f in files:
        bundle = joblib.load(f)
        model = bundle["model"]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            p = model.predict_proba(feats[bundle["features"]])[0]
        top = np.argsort(-p)[:3]
        feat, clf = f.stem.split("_", 1)
        name = f"{feat} / " + {"knn": "KNN", "random": "Random Forest", "logistic": "Logistic Regression", "svm": "SVM"}.get(clf, clf)
        print(f"  {name:<34s} " + " | ".join(f"{model.classes_[i]} {p[i]:.0%}" for i in top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
