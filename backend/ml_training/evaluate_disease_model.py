"""
Evaluate the plant-disease pipeline (quality gate + classifier + uncertainty tiers) on real images.

Data (fetched through the Hugging Face datasets-server rows API and cached in
ml_training/data/cache/, gitignored):
  - PlantVillage test split (lab photos, same 38 classes and class order as the model):
      HF dataset BrandonFors/Plant-Diseases-PlantVillage-Dataset, split "test"
      NOTE: the model was trained on an augmented PlantVillage dataset, so these images are
      close to (possibly overlapping with) its training distribution - an optimistic estimate.
  - PlantDoc test split (real field photos, Singh et al. 2020), HF dataset agyaatcoder/PlantDoc,
      split "test". Each labeled leaf bounding box is cropped and evaluated.
  - Bad images: PlantVillage samples made blurry / dark, random noise, and non-plant photos.

Run from backend/:
    python ml_training/evaluate_disease_model.py [--per-class 20]
Writes ml_training/results/disease_eval.json
"""
import argparse
import io
import json
import pathlib
import sys
import time
from collections import Counter, defaultdict

import urllib.request

import numpy as np
from PIL import Image, ImageFilter

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from app.data.treatments import TREATMENTS  # noqa: E402
from app.ml import disease_model as ml  # noqa: E402

DATA = ROOT / "data"
OUT = ROOT / "results" / "disease_eval.json"
SEED = 42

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


ROWS_API = "https://datasets-server.huggingface.co/rows"
CACHE = DATA / "cache"
PV = "BrandonFors/Plant-Diseases-PlantVillage-Dataset"
PD = "agyaatcoder/PlantDoc"


def _get(url: str, retries: int = 8) -> bytes:
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2 + attempt * 2)


def fetch_rows(dataset: str, split: str = "test") -> list[dict]:
    """All rows (metadata + image URL) of a split, cached as JSON. Image URLs are re-fetched if they expire."""
    cache = CACHE / dataset.replace("/", "__") / f"{split}_rows.json"
    if cache.exists():
        return json.loads(cache.read_text())
    rows, offset = [], 0
    while True:
        page = json.loads(_get(f"{ROWS_API}?dataset={dataset}&config=default&split={split}&offset={offset}&length=100"))
        rows += [dict(r["row"], _idx=r["row_idx"]) for r in page["rows"]]
        offset += 100
        if offset >= page["num_rows_total"]:
            break
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rows))
    return rows


def load_image(dataset: str, row: dict) -> Image.Image:
    path = CACHE / dataset.replace("/", "__") / "images" / f"{row['_idx']}.img"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(_get(row["image"]["src"]))
        tmp.replace(path)  # atomic: a half-written file is never read as an image
    return ml.prepare(Image.open(io.BytesIO(path.read_bytes())))


def run(img: Image.Image, true_label: str | None) -> dict:
    q = ml.check_image_quality(img)
    rec = {"true": true_label, "quality_ok": q.ok, "quality_code": q.code}
    if not q.ok:
        return rec
    preds = ml.predict(img, top_k=3)
    conf = preds[0]["confidence"]
    ood = ml.ood_similarity(img)
    unfamiliar = bool(ood and not ood["in_distribution"])
    rec.update({"pred": preds[0]["label"], "conf": conf, "top3": [p["label"] for p in preds], "unfamiliar": unfamiliar,
                "tier": "low" if unfamiliar else ml.uncertainty_tier(conf)["level"]})
    return rec


def summarize(records: list[dict]) -> dict:
    n = len(records)
    passed = [r for r in records if r["quality_ok"]]
    out = {"images": n, "quality_passed": len(passed), "rejected_as_unfamiliar": sum(1 for r in passed if r.get("unfamiliar")), "quality_pass_rate": round(len(passed) / n, 3) if n else None,
           "quality_rejections": dict(Counter(r["quality_code"] for r in records if not r["quality_ok"]))}
    labeled = [r for r in passed if r["true"]]
    if not labeled:
        tiers = Counter(r["tier"] for r in passed)
        out["tiers_of_passed"] = dict(tiers)
        out["answered_rate_of_all"] = round(sum(1 for r in passed if r["tier"] != "low") / n, 3) if n else None
        return out
    top1 = np.mean([r["pred"] == r["true"] for r in labeled])
    top3 = np.mean([r["true"] in r["top3"] for r in labeled])
    healthy_ok = np.mean([(TREATMENTS[r["pred"]]["status"] == "healthy") == (TREATMENTS[r["true"]]["status"] == "healthy") for r in labeled])
    crop_ok = np.mean([TREATMENTS[r["pred"]]["crop"] == TREATMENTS[r["true"]]["crop"] for r in labeled])
    answered = [r for r in labeled if r["tier"] != "low"]
    high = [r for r in labeled if r["tier"] == "high"]
    out.update({
        "top1_accuracy": round(float(top1), 3), "top3_accuracy": round(float(top3), 3),
        "healthy_vs_diseased_accuracy": round(float(healthy_ok), 3), "crop_accuracy": round(float(crop_ok), 3),
        "answered_rate": round(len(answered) / len(labeled), 3),
        "inconclusive_rate": round(1 - len(answered) / len(labeled), 3),
        "accuracy_when_answered": round(float(np.mean([r["pred"] == r["true"] for r in answered])), 3) if answered else None,
        "wrong_diagnosis_rate_when_answered": round(float(np.mean([r["pred"] != r["true"] for r in answered])), 3) if answered else None,
        "accuracy_high_confidence": round(float(np.mean([r["pred"] == r["true"] for r in high])), 3) if high else None,
        "high_confidence_share": round(len(high) / len(labeled), 3),
    })
    per_class = defaultdict(lambda: [0, 0])
    for r in labeled:
        per_class[r["true"]][0] += r["pred"] == r["true"]
        per_class[r["true"]][1] += 1
    out["per_class_top1"] = {k: {"correct": v[0], "n": v[1]} for k, v in sorted(per_class.items())}
    return out


def plantvillage(per_class: int) -> tuple[list[dict], list[Image.Image]]:
    rows = fetch_rows(PV)
    labels = ml.model_labels()
    rng = np.random.default_rng(SEED)
    by_label = defaultdict(list)
    for r in rows:
        by_label[int(r["label"])].append(r)
    records, kept = [], []
    for label in sorted(by_label):
        group = by_label[label]
        for i in rng.choice(len(group), size=min(per_class, len(group)), replace=False):
            img = load_image(PV, group[int(i)])
            records.append(run(img, labels[label]))
            if len(kept) < 60 and label % 2 == 0:
                kept.append(img)
    return records, kept


def plantdoc() -> tuple[list[dict], list[str]]:
    records, unmapped = [], Counter()
    for row in fetch_rows(PD):
        img = load_image(PD, row)
        objs = row["objects"]
        for bbox, cat in zip(objs["bbox"], objs["category"]):
            label = PLANTDOC_MAP.get(str(cat).strip().lower())
            if label is None:
                unmapped[str(cat)] += 1
                continue
            x, y, w, h = [float(v) for v in bbox]
            if w < 1 or h < 1:
                continue
            # COCO-style [x, y, w, h]; pad 10%
            px, py = 0.1 * w, 0.1 * h
            box = (max(0, x - px), max(0, y - py), min(img.width, x + w + px), min(img.height, y + h + py))
            crop = img.crop(box)
            if min(crop.size) < 32:
                continue
            records.append(run(crop, label))
    return records, dict(unmapped)


def bad_images(source: list[Image.Image]) -> dict:
    rng = np.random.default_rng(SEED)
    sets = {
        "blurry": [i.filter(ImageFilter.GaussianBlur(6)) for i in source[:30]],
        "dark": [Image.fromarray((np.asarray(i) * 0.12).astype(np.uint8)) for i in source[:30]],
        "noise": [Image.fromarray(rng.integers(0, 256, (256, 256, 3), dtype=np.uint8)) for _ in range(30)],
    }
    try:
        from sklearn.datasets import load_sample_image
        china = Image.fromarray(load_sample_image("china.jpg"))  # building photo, no plants in most crops
        crops = []
        for _ in range(30):
            x, y = int(rng.integers(0, china.width - 256)), int(rng.integers(0, china.height - 256))
            crops.append(china.crop((x, y, x + 256, y + 256)))
        sets["non_plant_photo_crops"] = crops
        flower = Image.fromarray(load_sample_image("flower.jpg"))  # a flower close-up: plant, but not a crop leaf
        sets["flower_photo_crops"] = [flower.crop((x, y, x + 256, y + 256)) for x in range(0, 380, 60) for y in range(0, 170, 60)]
    except Exception:
        pass
    return {name: summarize([run(img, None) for img in imgs]) for name, imgs in sets.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=20)
    args = ap.parse_args()
    t0 = time.time()
    ml.model_labels()
    pv_records, pv_imgs = plantvillage(args.per_class)
    pd_records, unmapped = plantdoc()
    result = {
        "model": ml.MODEL_NAME,
        "thresholds": {"high": ml.HIGH_CONFIDENCE, "medium": ml.MEDIUM_CONFIDENCE},
        "plantvillage_lab": summarize(pv_records),
        "plantdoc_field_crops": summarize(pd_records),
        "plantdoc_unmapped_categories": unmapped,
        "bad_images": bad_images(pv_imgs),
        "seconds": round(time.time() - t0, 1),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    brief = {k: ({kk: vv for kk, vv in v.items() if kk != "per_class_top1"} if isinstance(v, dict) else v) for k, v in result.items()}
    print(json.dumps(brief, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
