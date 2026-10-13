"""
Step 1 of the classical disease-model experiment: collect a small, laptop-sized image set.

  TRAIN  lab:   PlantVillage (HF BrandonFors/Plant-Diseases-PlantVillage-Dataset, split "train"),
                --per-class random images for each of the 38 classes (downloaded).
         field: PlantDoc (HF agyaatcoder/PlantDoc, split "train"), up to --field-photos photos (downloaded),
                every labelled leaf box cropped.
  TEST   lab:   the PlantVillage "test" images already cached by evaluate_disease_model.py (~40 per class).
         field: the whole PlantDoc "test" split already cached by evaluate_disease_model.py, leaf boxes cropped.

Leakage check: any training image whose perceptual hash (under all flips / rotations) is within 3 bits of a test
image is dropped, so the same photo can never be in both train and test.

Run from backend/:   python ml_training/classical/fetch_data.py
Writes ml_training/data/classical/{images/, crops/, manifest.csv, fetch_report.json}   (gitignored)
"""
from __future__ import annotations

import argparse
import ast
import csv
import io
import json
import pathlib
import random
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageOps

HERE = pathlib.Path(__file__).resolve().parent
ML = HERE.parent
sys.path.insert(0, str(ML / "benchmark"))
from common import LABELS, dihedral_phashes, hamming_matrix  # noqa: E402

DATA = ML / "data"
CACHE = DATA / "cache"
OUT = DATA / "classical"
API = "https://datasets-server.huggingface.co"
PV = "BrandonFors/Plant-Diseases-PlantVillage-Dataset"
PD = "agyaatcoder/PlantDoc"
SEED = 42
PHASH_SAME_PHOTO = 3

# PlantDoc category -> our label (same table as ml_training/evaluate_disease_model.py)
PLANTDOC_MAP = {
    "apple scab leaf": "Apple Scab", "apple leaf": "Healthy Apple", "apple rust leaf": "Cedar Apple Rust",
    "bell_pepper leaf": "Healthy Bell Pepper Plant", "bell_pepper leaf spot": "Bell Pepper with Bacterial Spot",
    "blueberry leaf": "Healthy Blueberry Plant", "cherry leaf": "Healthy Cherry Plant",
    "corn gray leaf spot": "Corn (Maize) with Cercospora and Gray Leaf Spot", "corn leaf blight": "Corn (Maize) with Northern Leaf Blight",
    "corn rust leaf": "Corn (Maize) with Common Rust", "peach leaf": "Healthy Peach Plant", "potato leaf": "Healthy Potato Plant",
    "potato leaf early blight": "Potato with Early Blight", "potato leaf late blight": "Potato with Late Blight",
    "raspberry leaf": "Healthy Raspberry Plant", "soyabean leaf": "Healthy Soybean Plant", "soybean leaf": "Healthy Soybean Plant",
    "squash powdery mildew leaf": "Squash with Powdery Mildew", "strawberry leaf": "Healthy Strawberry Plant",
    "tomato early blight leaf": "Tomato with Early Blight", "tomato septoria leaf spot": "Tomato with Septoria Leaf Spot",
    "tomato leaf": "Healthy Tomato Plant", "tomato leaf bacterial spot": "Tomato with Bacterial Spot",
    "tomato leaf late blight": "Tomato with Late Blight", "tomato leaf mosaic virus": "Tomato Mosaic Virus",
    "tomato leaf yellow virus": "Tomato Yellow Leaf Curl Virus", "tomato mold leaf": "Tomato with Leaf Mold",
    "tomato two spotted spider mites leaf": "Tomato with Spider Mites or Two-spotted Spider Mite",
    "grape leaf": "Healthy Grape Plant", "grape leaf black rot": "Grape with Black Rot",
}


# ==================================================================================================
# DOWNLOAD HELPERS
#   talk to the Hugging Face dataset server, save files, crop field leaves
# ==================================================================================================

def get(url: str, retries: int = 6) -> bytes:
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2 + 3 * attempt)


def api(endpoint: str, **params) -> dict:
    url = f"{API}/{endpoint}?{urllib.parse.urlencode(params)}"
    for attempt in range(30):  # the server answers "index is loading" for a minute or two on first use
        try:
            out = json.loads(get(url, retries=2))
            if "error" not in out:
                return out
            msg = out["error"]
        except Exception as e:
            msg = str(e)
        print(f"    server busy ({msg[:60]}), retrying ...", flush=True)
        time.sleep(10)
    raise RuntimeError(f"datasets-server kept failing for {url}")


def download(url: str, path: pathlib.Path) -> pathlib.Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(get(url))
        tmp.replace(path)  # atomic: a half-written file is never read
    return path


def open_rgb(path: pathlib.Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(io.BytesIO(path.read_bytes()))).convert("RGB")


def crop_leaves(img: Image.Image, objects: dict) -> list[tuple[str, Image.Image]]:
    """Each labelled PlantDoc box (COCO x, y, w, h), padded by 10%; unmapped categories and tiny boxes skipped."""
    out = []
    for bbox, cat in zip(objects["bbox"], objects["category"]):
        label = PLANTDOC_MAP.get(str(cat).strip().lower())
        x, y, w, h = [float(v) for v in bbox]
        if label is None or w < 1 or h < 1:
            continue
        px, py = 0.1 * w, 0.1 * h
        crop = img.crop((max(0, x - px), max(0, y - py), min(img.width, x + w + px), min(img.height, y + h + py)))
        if min(crop.size) >= 32:
            out.append((label, crop))
    return out


def save_crop(crop: Image.Image, path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        crop.thumbnail((512, 512))
        crop.save(path, quality=92)


# ==================================================================================================
# DATA SOURCES
#   lab photos (PlantVillage) and field photos (PlantDoc), for training and for testing
# ==================================================================================================

def lab_train(per_class: int, pool: ThreadPoolExecutor) -> list[dict]:
    # The train split is stored sorted by class and has ~4x the rows of each class in the (cached) test split, so the
    # test-split class counts give each class's approximate row range. We read one page of 100 rows from the middle
    # of that range, keep the rows that really have this class, and take a random subset.
    rng = random.Random(SEED)
    test_counts = Counter(int(r["label"]) for r in json.loads((CACHE / PV.replace("/", "__") / "test_rows.json").read_text()))
    n_train = api("rows", dataset=PV, config="default", split="train", offset=0, length=1)["num_rows_total"]
    scale = n_train / sum(test_counts.values())
    jobs, start = [], 0
    for c, label in enumerate(LABELS):
        size = test_counts[c] * scale
        centre = int(start + size / 2)
        start += size
        rows, tries = [], 0
        while len(rows) < per_class and tries < 3:
            page = api("rows", dataset=PV, config="default", split="train", offset=max(0, centre - 50 + 100 * tries * (-1) ** tries), length=100)
            rows += [r for r in page["rows"] if r["row"]["label"] == c and r["row_idx"] not in {x["row_idx"] for x in rows}]
            tries += 1
        for r in rng.sample(rows, min(per_class, len(rows))):
            jobs.append((r["row"]["image"]["src"], OUT / "images" / "pv_train" / f"{r['row_idx']}.jpg", label))
        print(f"  [{c + 1:2d}/38] {label:<55s} ~{int(size):5d} in train split, taking {min(per_class, len(rows))}", flush=True)
    paths = list(pool.map(lambda j: download(j[0], j[1]), jobs))
    return [{"path": p, "label": j[2], "domain": "lab", "split": "train", "source": "plantvillage"} for p, j in zip(paths, jobs)]


def lab_test() -> list[dict]:
    d = CACHE / PV.replace("/", "__")
    rows = json.loads((d / "test_rows.json").read_text())
    out = []
    for r in rows:
        p = d / "images" / f"{r['_idx']}.img"
        if p.exists():
            out.append({"path": p, "label": LABELS[int(r["label"])], "domain": "lab", "split": "test", "source": "plantvillage"})
    return out


def field_rows(split: str) -> list[dict]:
    cache = OUT / f"plantdoc_{split}_rows.json"
    if cache.exists():
        return json.loads(cache.read_text())
    rows, offset = [], 0
    while True:
        page = api("rows", dataset=PD, config="default", split=split, offset=offset, length=100)
        rows += [dict(r["row"], _idx=r["row_idx"]) for r in page["rows"]]
        offset += 100
        if offset >= page["num_rows_total"]:
            break
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rows))
    return rows


def field_train(max_photos: int, pool: ThreadPoolExecutor) -> list[dict]:
    rows = field_rows("train")
    rng = random.Random(SEED)
    # round-robin over the label of each photo's first mapped box, so rare classes are not crowded out
    by_label = defaultdict(list)
    for r in rows:
        cats = [PLANTDOC_MAP.get(str(c).strip().lower()) for c in r["objects"]["category"]]
        cats = [c for c in cats if c]
        if cats:
            by_label[cats[0]].append(r)
    for v in by_label.values():
        rng.shuffle(v)
    chosen = []
    while len(chosen) < max_photos and any(by_label.values()):
        for k in sorted(by_label):
            if by_label[k] and len(chosen) < max_photos:
                chosen.append(by_label[k].pop())
    print(f"  downloading {len(chosen)} of {len(rows)} PlantDoc training photos ...", flush=True)
    done = Counter()

    def one(r):
        p = download(r["image"]["src"], OUT / "images" / "pd_train" / f"{r['_idx']}.jpg")
        done["n"] += 1
        if done["n"] % 25 == 0:
            print(f"    {done['n']}/{len(chosen)}", flush=True)
        return r, p

    out = []
    for r, p in pool.map(one, chosen):
        for k, (label, crop) in enumerate(crop_leaves(open_rgb(p), r["objects"])):
            cp = OUT / "crops" / "pd_train" / f"{r['_idx']}_{k}.jpg"
            save_crop(crop, cp)
            out.append({"path": cp, "label": label, "domain": "field", "split": "train", "source": "plantdoc",
                        "photo": f"pd_train_{r['_idx']}"})
    return out


def field_test() -> list[dict]:
    d = CACHE / PD.replace("/", "__")
    rows = json.loads((d / "test_rows.json").read_text())
    out = []
    for r in rows:
        p = d / "images" / f"{r['_idx']}.img"
        if not p.exists():
            continue
        objs = r["objects"] if isinstance(r["objects"], dict) else ast.literal_eval(r["objects"])
        for k, (label, crop) in enumerate(crop_leaves(open_rgb(p), objs)):
            cp = OUT / "crops" / "pd_test" / f"{r['_idx']}_{k}.jpg"
            save_crop(crop, cp)
            out.append({"path": cp, "label": label, "domain": "field", "split": "test", "source": "plantdoc",
                        "photo": f"pd_test_{r['_idx']}"})
    return out


# ==================================================================================================
# LEAKAGE CHECK
#   make sure no test photo (or a flipped / rotated copy of it) is also in training
# ==================================================================================================

def drop_leaks(items: list[dict]) -> tuple[list[dict], int]:
    """Drop training items that are (a flipped / rotated copy of) a test image. Field crops are compared by their
    source photo, so a training photo that duplicates a test photo loses all of its crops."""
    def key(it):
        return it.get("photo") or str(it["path"])

    hashes = {}
    for it in items:
        k = key(it)
        if k not in hashes:
            src = it["path"]
            if it.get("photo"):  # hash the whole photo, not the crop
                split, idx = it["photo"].split("_")[1], it["photo"].split("_")[2]
                src = (OUT / "images" / "pd_train" / f"{idx}.jpg") if split == "train" else \
                    (CACHE / PD.replace("/", "__") / "images" / f"{idx}.img")
            hashes[k] = dihedral_phashes(open_rgb(src))
    train_keys = sorted({key(i) for i in items if i["split"] == "train"})
    test_keys = sorted({key(i) for i in items if i["split"] == "test"})
    test_h = np.array([hashes[k][0] for k in test_keys], dtype=np.uint64)
    leaked = set()
    for v in range(8):
        tr = np.array([hashes[k][v] for k in train_keys], dtype=np.uint64)
        ham = hamming_matrix(tr, test_h)
        leaked |= {train_keys[i] for i in np.nonzero((ham <= PHASH_SAME_PHOTO).any(1))[0]}
    kept = [i for i in items if not (i["split"] == "train" and key(i) in leaked)]
    return kept, len(leaked)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=40, help="lab training images per class")
    ap.add_argument("--field-photos", type=int, default=400, help="PlantDoc training photos to download")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as pool:
        print("Lab training images (PlantVillage):", flush=True)
        items = lab_train(args.per_class, pool)
        print("Field training images (PlantDoc):", flush=True)
        items += field_train(args.field_photos, pool)
    print("Test images (already cached):", flush=True)
    items += lab_test() + field_test()

    print("Leakage check (perceptual hash, all flips / rotations) ...", flush=True)
    items, n_leaked = drop_leaks(items)

    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "domain", "split", "source", "photo"])
        w.writeheader()
        for it in items:
            w.writerow({**it, "path": pathlib.Path(it["path"]).relative_to(DATA).as_posix(), "photo": it.get("photo", "")})
    counts = Counter(f"{i['domain']}_{i['split']}" for i in items)
    report = {"images": dict(counts), "train_photos_dropped_as_duplicates_of_test": n_leaked,
              "classes_per_set": {k: len({i["label"] for i in items if f"{i['domain']}_{i['split']}" == k}) for k in counts},
              "seconds": round(time.time() - t0)}
    (OUT / "fetch_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
