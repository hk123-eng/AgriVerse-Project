"""
Zip the code Colab needs (backend/app + backend/ml_training + requirements) WITHOUT secrets or data:
.env, databases, uploads, caches, results and model weights are left out.

Run from backend/:  python ml_training/make_colab_bundle.py      -> backend/colab_bundle.zip (upload it to Google Drive)
"""
import pathlib
import zipfile

BACKEND = pathlib.Path(__file__).resolve().parent.parent
INCLUDE = ["app", "ml_training", "requirements.txt"]
EXCLUDE_PARTS = {"__pycache__", ".pytest_cache", "cache", "results", "artifacts", "uploads"}
EXCLUDE_SUFFIX = {".db", ".pyc", ".bak", ".zip", ".npz", ".safetensors", ".joblib"}


def main() -> None:
    out = BACKEND / "colab_bundle.zip"
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in INCLUDE:
            p = BACKEND / item
            files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
            for f in files:
                rel = f.relative_to(BACKEND)
                if set(rel.parts) & EXCLUDE_PARTS or f.suffix in EXCLUDE_SUFFIX or f.name.startswith(".env"):
                    continue
                z.write(f, "backend/" + rel.as_posix())
                n += 1
    print(f"wrote {out} ({n} files, {out.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
