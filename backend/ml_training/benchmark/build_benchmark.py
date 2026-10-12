"""
Build and FREEZE the disease-model benchmark (run once, on Colab; see ml_training/COLAB_GUIDE.md).

Output (in --out, e.g. a Google Drive folder):
  images/...                      every image used, as files
  manifest.csv.gz                 one row per image: domain, split, label, leakage group, sha256, quality-gate result
  leakage_report.json             how we verified that nothing leaks across train / val / test
  leakage_*.jpg                   most similar / borderline cross-split pairs, to check by eye
  label_check_field_test.{jpg,csv}  a random 5% sample of the field test set, to check labels by eye
  sizes.json                      counts per domain / split / class, licenses, unmapped source labels

Data (pinned to a dataset revision):
  LAB    PlantVillage original release, mohanty/PlantVillage (CC BY-SA 3.0, Mohanty et al. 2016).
         NOT the Kaggle "New Plant Diseases" copy, which contains flipped/rotated copies of the same photo.
         The release has an official train/test split that keeps photos of the same physical leaf together
         (leaf_grouping/leaf-map.json), but that grouping covers only ~41k of the 54k images. We therefore also
         put identical files and near-duplicates in one group. A group that touches the official test split goes
         entirely to test; val = 10% of the remaining groups (per class).
  FIELD  PlantDoc, agyaatcoder/PlantDoc (CC BY 4.0, Singh et al. 2020). Each labelled leaf box is cropped.
         PlantDoc contains duplicate photos, also across its own train/test split. Photos are grouped by identical
         pixels, near-duplicate whole photo and near-duplicate leaf crop; a group touching the official test split
         goes entirely to test (never used for training or threshold tuning); val = 20% of the remaining groups.
         Optional: FieldPlant (Moupojou et al. 2023) as a Roboflow COCO export (--fieldplant-coco DIR).
  NEGATIVE  non-plant photos (Imagenette), unsupported crops (rice, cotton, cassava, beans), and blurred /
         darkened copies of lab and field images. Split into val (may be used for tuning) and test.
  EXTRA  --extra-dir DIR: your own phone photos, one sub-folder per label name from app/ml/model_labels.json
         (or "negative"). Always test-only.

Run from backend/:  python ml_training/benchmark/build_benchmark.py --out /content/drive/MyDrive/agriverse_bench
Smoke test on the small local cache (no downloads; NOT a benchmark):  ... --smoke --out <scratch dir>
"""
from __future__ import annotations

import argparse
import io
import json
import multiprocessing as mp
import pathlib
import random
import sys
import zipfile
from collections import Counter, defaultdict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "selection"))
from common import (BACKEND, LABELS, UnionFind, dihedral_phashes, hamming_matrix, load_mapping,  # noqa: E402
                    open_rgb, sha256_bytes, write_manifest)

SEED = 20261011
LAB_VAL_FRACTION = 0.10
FIELD_VAL_FRACTION = 0.20
# Near-duplicate rule. pHash alone is not enough: on plain-background leaf photos, clearly different leaves
# reached distance 6 in the smoke test (checked by eye), so looser hash matches also need near-identical features.
PHASH_STRICT = 3              # dihedral pHash distance (of 64 bits) <= 3: same photo (flip / rotate / re-encode)
PHASH_LOOSE = 8               # <= 8 AND feature cosine >= COS_CONFIRM: same photo, e.g. re-cropped or recoloured
COS_CONFIRM = 0.97
PHASH_CANDIDATE = 6           # verification also lists unmerged pairs <= 6, for checking by eye
EXPORT_TRAIN_PER_CLASS = 40   # fixed train sample with exported predictions (out-of-range reference)
PAD = 0.10                    # padding around field bounding boxes

PV_REPO, PV_REV = "mohanty/PlantVillage", "9e97599868962bd0079b8db4b7f1efa9185fa1e7"
PD_REPO, PD_REV = "agyaatcoder/PlantDoc", "ace645742b6af1b0df9aaefc2c9b0c988e141814"
NEGATIVE_SOURCES = {
    # name: (hub id, config, {benchmark split: (hub split, n)}, kind, crop, license); "split" = half val, half test
    "imagenette": ("Sijuade/ImageNette", None, {"val": ("train", 150), "test": ("validation", 300)}, "non_plant", "",
                   "MIT (dataset card); the photos are an ImageNet subset - internal evaluation only, never redistributed or trained on"),
    "rice": ("Project-AgML/rice_leaf_disease_classification_india", None, {"split": ("train", 300)}, "unsupported_crop", "rice", "CC BY 4.0"),
    "cotton": ("Project-AgML/cotton_leaf_disease_classification_bangladesh_2", "raw", {"split": ("train", 300)}, "unsupported_crop", "cotton", "CC BY 4.0"),
    "cassava": ("andrewkatumba/cassava_leaf_diseases_dsa_2023", None, {"val": ("train", 150), "test": ("test", 150)}, "unsupported_crop", "cassava", "CC BY-SA 4.0"),
    "beans": ("AI-Lab-Makerere/beans", None, {"val": ("validation", 133), "test": ("test", 128)}, "unsupported_crop", "beans", "MIT"),
}
LICENSES = {
    "plantvillage": "CC BY-SA 3.0 (mohanty/PlantVillage dataset card; Mohanty, Hughes & Salathe 2016)",
    "plantdoc": "CC BY 4.0 (github.com/pratikkayal/PlantDoc-Dataset LICENSE.txt)",
    "fieldplant": "UNVERIFIED - a Roboflow mirror lists CC BY 4.0; no license found from the authors. Confirm before use.",
    **{k: v[5] for k, v in NEGATIVE_SOURCES.items()},
}


class Bench:
    def __init__(self, out: pathlib.Path):
        self.out = out
        (out / "images").mkdir(parents=True, exist_ok=True)
        self.rows: list[dict] = []
        self.official: dict[str, str] = {}          # row id -> official split of the source dataset
        self.leaf: dict[str, str] = {}              # lab row id -> leaf id
        self.photo_hash: dict[str, list[int]] = {}  # field photo id -> dihedral hashes of the whole photo
        self.photo_sha: dict[str, str] = {}
        self.unmapped: dict[str, Counter] = defaultdict(Counter)

    def save(self, rel: str, data: bytes | Image.Image) -> tuple[str, bytes]:
        p = self.out / "images" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, Image.Image):
            buf = io.BytesIO()
            data.save(buf, format="JPEG", quality=95)
            data = buf.getvalue()
        p.write_bytes(data)
        return "images/" + rel, data

    def add(self, **row) -> dict:
        from app.data.treatments import TREATMENTS
        data = row.pop("_bytes")
        img = open_rgb(data)
        row.setdefault("kind", "")
        row.setdefault("photo", row["id"])
        row.setdefault("group", row["id"])
        if row.get("label") and not row.get("crop"):
            row["crop"] = TREATMENTS[row["label"]]["crop"].lower()
        row.update(sha256=sha256_bytes(data), width=img.width, height=img.height)
        row["_hash"] = dihedral_phashes(img)
        self.rows.append(row)
        return row


# ------------------------------------------------------------------------------------------ sources

def _pv_leaf_id(file_name: str, class_name: str, leaf_map: dict) -> str:
    """Same rule as the dataset's own loader (plant_village.py in mohanty/PlantVillage)."""
    ident = file_name.replace("_final_masked", "")
    if "___" in ident:
        ident = ident.split("___")[-1]
    ident = ident.split("copy")[0]
    for ext in (".jpg", ".JPG", ".png", ".PNG", ".jpeg", ".JPEG"):
        ident = ident.replace(ext, "")
    sugg = leaf_map.get(ident.strip().lower())
    if sugg:
        if len(sugg) == 1:
            return sugg[0]
        for s in sugg:
            if class_name in s:
                return s
    return f"fallback:{class_name}:{ident.strip()}"


def add_plantvillage(b: Bench, mapping: dict, limit_per_class: int | None) -> None:
    from huggingface_hub import hf_hub_download
    dl = lambda f: hf_hub_download(PV_REPO, f, repo_type="dataset", revision=PV_REV)  # noqa: E731
    leaf_map = json.loads(pathlib.Path(dl("leaf_grouping/leaf-map.json")).read_text())
    official = {}
    for split in ("train", "test"):
        for line in pathlib.Path(dl(f"splits/color_{split}.txt")).read_text().splitlines():
            if line.strip():
                official[line.strip().split("raw/color/", 1)[-1]] = split
    print(f"PlantVillage: {len(official)} images in the official split files; opening data.zip (2.2 GB)")
    zf = zipfile.ZipFile(dl("data.zip"))
    members = {n.split("raw/color/", 1)[1]: n for n in zf.namelist() if "raw/color/" in n and not n.endswith("/")}
    missing = [k for k in official if k not in members]
    if missing:
        print(f"  WARNING: {len(missing)} split entries not found in data.zip, e.g. {missing[:3]}")
    per_class = Counter()
    keys = sorted(k for k in official if k in members)
    random.Random(SEED).shuffle(keys)
    for i, rel in enumerate(keys):
        class_name, file_name = rel.split("/", 1)
        label = mapping.get(("plantvillage", class_name.lower()))
        if label is None:
            b.unmapped["plantvillage"][class_name] += 1
            continue
        if limit_per_class and per_class[label] >= limit_per_class:
            continue
        per_class[label] += 1
        path, data = b.save(f"plantvillage/{rel}", zf.read(members[rel]))
        rid = f"pv:{rel}"
        b.add(id=rid, domain="lab", source="plantvillage", label=label, path=path, _bytes=data)
        b.official[rid] = official[rel]
        b.leaf[rid] = _pv_leaf_id(file_name, class_name, leaf_map)
        if i % 5000 == 0:
            print(f"  {i}/{len(keys)}")


def _crop_boxes(b: Bench, mapping: dict, source: str, photo_id: str, img: Image.Image, boxes, cats, official_split):
    for k, (bbox, cat) in enumerate(zip(boxes, cats)):
        label = mapping.get((source, str(cat).strip().lower()))
        if label is None:
            b.unmapped[source][str(cat)] += 1
            continue
        x, y, w, h = [float(v) for v in bbox]          # COCO [x, y, width, height]
        if w < 1 or h < 1:
            continue
        px, py = PAD * w, PAD * h
        box = (max(0, x - px), max(0, y - py), min(img.width, x + w + px), min(img.height, y + h + py))
        crop = img.crop(tuple(int(round(v)) for v in box))
        if min(crop.size) < 32:
            continue
        path, data = b.save(f"{source}/{photo_id.replace(':', '_')}_{k}.jpg", crop)
        rid = f"{photo_id}#{k}"
        b.add(id=rid, domain="field", source=source, label=label, path=path, photo=photo_id, group=photo_id, _bytes=data)
        if official_split:
            b.official[rid] = official_split


def _register_photo(b: Bench, photo_id: str, img: Image.Image) -> None:
    b.photo_hash[photo_id] = dihedral_phashes(img)
    b.photo_sha[photo_id] = sha256_bytes(np.asarray(img).tobytes())


def add_plantdoc(b: Bench, mapping: dict) -> None:
    from datasets import load_dataset
    ds = load_dataset(PD_REPO, revision=PD_REV)
    for split in ("train", "test"):
        for idx, row in enumerate(ds[split]):
            img = row["image"].convert("RGB")
            pid = f"pd:{split}:{idx}"
            _register_photo(b, pid, img)
            _crop_boxes(b, mapping, "plantdoc", pid, img, row["objects"]["bbox"], row["objects"]["category"], split)
        print(f"PlantDoc {split}: {len(ds[split])} photos")


def add_fieldplant_coco(b: Bench, mapping: dict, root: pathlib.Path) -> None:
    """Roboflow 'COCO' export: <root>/{train,valid,test}/_annotations.coco.json. Roboflow's own split is
    ignored (exports can contain augmented copies); we re-split by de-duplicated photo groups."""
    n = 0
    for ann in sorted(root.glob("*/_annotations.coco.json")):
        coco = json.loads(ann.read_text())
        cats = {c["id"]: c["name"] for c in coco["categories"]}
        by_img = defaultdict(list)
        for a in coco["annotations"]:
            by_img[a["image_id"]].append(a)
        for im in coco["images"]:
            img = open_rgb((ann.parent / im["file_name"]).read_bytes())
            pid = f"fp:{ann.parent.name}:{im['id']}"
            _register_photo(b, pid, img)
            anns = by_img.get(im["id"], [])
            _crop_boxes(b, mapping, "fieldplant", pid, img, [a["bbox"] for a in anns], [cats[a["category_id"]] for a in anns], None)
            n += 1
    print(f"FieldPlant: {n} photos")


def add_negatives(b: Bench) -> None:
    from datasets import load_dataset
    rng = random.Random(SEED)
    for name, (hub, cfg, plan, kind, crop, _lic) in NEGATIVE_SOURCES.items():
        for bench_split, (hub_split, n) in plan.items():
            ds = load_dataset(hub, cfg, split=hub_split) if cfg else load_dataset(hub, split=hub_split)
            idx = sorted(rng.sample(range(len(ds)), min(n, len(ds))))
            for j, i in enumerate(idx):
                img = ds[i]["image"].convert("RGB")
                path, data = b.save(f"negative/{name}/{hub_split}_{i}.jpg", img)
                r = b.add(id=f"neg:{name}:{hub_split}:{i}", domain="negative", source=name, label="", kind=kind,
                          crop=crop, path=path, _bytes=data)
                r["split"] = bench_split if bench_split != "split" else ("val" if j % 2 == 0 else "test")
            print(f"negatives {name}/{hub_split}: {len(idx)}")


def add_derived_negatives(b: Bench) -> None:
    """Blurred and darkened copies of already-split lab/field images (same split as their original)."""
    rng = random.Random(SEED + 1)
    for split, n in (("val", 50), ("test", 100)):
        for domain in ("lab", "field"):
            pool = [r for r in b.rows if r["domain"] == domain and r.get("split") == split]
            for r in rng.sample(pool, min(n, len(pool))):
                img = open_rgb(b.out / r["path"])
                for kind, out in (("blurry", img.filter(ImageFilter.GaussianBlur(4))),
                                  ("dark", Image.fromarray((np.asarray(img) * 0.15).astype(np.uint8)))):
                    safe = r["id"].replace(":", "_").replace("/", "_").replace("#", "_")
                    path, data = b.save(f"negative/derived/{kind}/{safe}.jpg", out)
                    d = b.add(id=f"neg:{kind}:{r['id']}", domain="negative", source="derived", label="", kind=kind,
                              crop=r["crop"], path=path, group=r["group"], photo=r["photo"], _bytes=data)
                    d["split"] = split


def add_extra(b: Bench, root: pathlib.Path) -> None:
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        label = "" if sub.name.lower() == "negative" else sub.name
        if label and label not in LABELS:
            print(f"  skipping folder '{sub.name}': not a label in app/ml/model_labels.json")
            continue
        for f in sorted(sub.iterdir()):
            if f.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            path, data = b.save(f"extra/{sub.name}/{f.name}", f.read_bytes())
            r = b.add(id=f"extra:{sub.name}/{f.name}", domain="extra", source="extra", label=label,
                      kind="" if label else "non_plant", path=path, _bytes=data)
            r["split"] = "test"


def add_smoke_sources(b: Bench, mapping: dict) -> None:
    """Local smoke test: the small cache from evaluate_disease_model.py (no downloads). NOT a benchmark."""
    cache = BACKEND / "ml_training" / "data" / "cache"
    pv_dir = cache / "BrandonFors__Plant-Diseases-PlantVillage-Dataset"
    for r in json.loads((pv_dir / "test_rows.json").read_text()):
        f = pv_dir / "images" / f"{r['_idx']}.img"
        if not f.exists():
            continue
        path, data = b.save(f"smoke_lab/{r['_idx']}.jpg", f.read_bytes())
        rid = f"smokelab:{r['_idx']}"
        b.add(id=rid, domain="lab", source="plantvillage", label=LABELS[int(r["label"])], path=path, _bytes=data)
        b.official[rid] = "test" if r["_idx"] % 2 else "train"
        b.leaf[rid] = rid
    pd_dir = cache / "agyaatcoder__PlantDoc"
    for r in json.loads((pd_dir / "test_rows.json").read_text()):
        img = open_rgb((pd_dir / "images" / f"{r['_idx']}.img").read_bytes())
        pid = f"pd:smoke:{r['_idx']}"
        _register_photo(b, pid, img)
        _crop_boxes(b, mapping, "plantdoc", pid, img, r["objects"]["bbox"], r["objects"]["category"],
                    "test" if r["_idx"] % 3 else "train")
    from sklearn.datasets import load_sample_image
    rng = np.random.default_rng(SEED)
    for name in ("china.jpg", "flower.jpg"):
        big = Image.fromarray(load_sample_image(name))
        for k in range(20):
            x, y = int(rng.integers(0, big.width - 256)), int(rng.integers(0, big.height - 256))
            path, data = b.save(f"negative/smoke/{name}_{k}.jpg", big.crop((x, y, x + 256, y + 256)))
            r = b.add(id=f"neg:smoke:{name}:{k}", domain="negative", source="sklearn_sample", label="",
                      kind="non_plant", path=path, _bytes=data)
            r["split"] = "val" if k % 2 == 0 else "test"


# ------------------------------------------------------------------------------------------ near duplicates

def compute_embeddings(b: Bench, cand, rows: list[dict], emb: dict) -> None:
    import candidates
    rows = [r for r in rows if r["id"] not in emb]
    _, e = candidates.run_images(cand, (open_rgb(b.out / r["path"]) for r in rows), batch_size=128)
    for r, v in zip(rows, e):
        emb[r["id"]] = v.astype(np.float16)


def _min_dihedral_hamming(qs: list[dict], ts: list[dict]) -> np.ndarray:
    canon = np.array([t["_hash"][0] for t in ts], dtype=np.uint64)
    ham = np.full((len(qs), len(ts)), 255, np.uint8)
    for v in range(8):
        ham = np.minimum(ham, hamming_matrix(np.array([x["_hash"][v] for x in qs], dtype=np.uint64), canon))
    return ham


def pair_scan(qs: list[dict], ts: list[dict], emb: dict | None, same: bool = False, max_ham: int = PHASH_LOOSE):
    """Pairs (i in qs, j in ts, hamming, cosine) with dihedral pHash distance <= max_ham.
    same=True: qs is ts, only i < j. cosine is None when emb is None."""
    out = []
    if not qs or not ts:
        return out
    for s in range(0, len(qs), 512):
        ham = _min_dihedral_hamming(qs[s:s + 512], ts)
        for i, j in zip(*np.nonzero(ham <= max_ham)):
            gi, j = int(i) + s, int(j)
            if same and gi >= j:
                continue
            cos = None if emb is None else float(np.dot(emb[qs[gi]["id"]].astype(np.float32), emb[ts[j]["id"]].astype(np.float32)))
            out.append((gi, j, int(ham[i, j]), cos))
    return out


def is_duplicate(ham: int, cos: float | None) -> bool:
    return ham <= PHASH_STRICT or (cos is not None and ham <= PHASH_LOOSE and cos >= COS_CONFIRM)


# ------------------------------------------------------------------------------------------ grouping + splits

def assign_groups_and_splits(b: Bench, emb: dict) -> dict:
    stats = {}
    rng = random.Random(SEED)

    # LAB: leaf id + identical files + near duplicates (within class)
    lab = [r for r in b.rows if r["domain"] == "lab"]
    index = {r["id"]: i for i, r in enumerate(lab)}
    uf = UnionFind(len(lab))
    first = {}
    for r in lab:
        for key in (("leaf", b.leaf[r["id"]]), ("sha", r["sha256"])):
            if key in first:
                uf.union(index[r["id"]], index[first[key]])
            else:
                first[key] = r["id"]
    by_label = defaultdict(list)
    for r in lab:
        by_label[r["label"]].append(r)
    merges = 0
    for members in by_label.values():
        for i, j, ham, cos in pair_scan(members, members, emb, same=True):
            a, c = index[members[i]["id"]], index[members[j]["id"]]
            if is_duplicate(ham, cos) and uf.find(a) != uf.find(c):
                uf.union(a, c)
                merges += 1
    stats["lab_near_duplicate_merges"] = merges
    for r in lab:
        r["group"] = f"lab-g{uf.find(index[r['id']])}"
    stats["lab_images_without_leaf_grouping"] = sum(1 for r in lab if b.leaf[r["id"]].startswith("fallback:"))
    stats.update(_split_groups(lab, b.official, LAB_VAL_FRACTION, rng, "lab"))

    # FIELD: photos merged by identical pixels, near-duplicate whole photo, or near-duplicate leaf crop (any class)
    for source, prefix in (("plantdoc", "pd:"), ("fieldplant", "fp:")):
        rows = [r for r in b.rows if r["domain"] == "field" and r["source"] == source]
        if not rows:
            continue
        photos = sorted({r["photo"] for r in rows} | {p for p in b.photo_hash if p.startswith(prefix)})
        pindex = {p: i for i, p in enumerate(photos)}
        puf = UnionFind(len(photos))
        first = {}
        for p in photos:
            s = b.photo_sha.get(p)
            if s in first:
                puf.union(pindex[p], pindex[first[s]])
            elif s:
                first[s] = p
        prow = [{"id": p, "_hash": b.photo_hash[p]} for p in photos]
        photo_merges = crop_merges = 0
        for i, j, ham, _ in pair_scan(prow, prow, None, same=True, max_ham=PHASH_STRICT):
            if puf.find(i) != puf.find(j):
                puf.union(i, j)
                photo_merges += 1
        for i, j, ham, cos in pair_scan(rows, rows, emb, same=True):
            a, c = pindex[rows[i]["photo"]], pindex[rows[j]["photo"]]
            if is_duplicate(ham, cos) and puf.find(a) != puf.find(c):
                puf.union(a, c)
                crop_merges += 1
        stats[f"{source}_near_duplicate_photo_merges"] = photo_merges
        stats[f"{source}_near_duplicate_crop_merges"] = crop_merges
        root = {p: f"{source}-g{puf.find(pindex[p])}" for p in photos}
        for r in rows:
            r["group"] = root[r["photo"]]
        official = b.official if source == "plantdoc" else {}
        if source == "fieldplant":   # no trusted official split: 20% of groups to test first
            groups = sorted({r["group"] for r in rows})
            rng.shuffle(groups)
            test_groups = set(groups[: max(1, len(groups) // 5)])
            official = {r["id"]: ("test" if r["group"] in test_groups else "train") for r in rows}
        stats.update(_split_groups(rows, official, FIELD_VAL_FRACTION, rng, source))

    # CROSS-DOMAIN: a lab training group that duplicates a field val/test image is excluded from training
    lab_train = [r for r in lab if r["split"] == "train"]
    field_held = [r for r in b.rows if r["domain"] == "field" and r["split"] in ("val", "test")]
    bad = {lab_train[j]["group"] for i, j, ham, cos in pair_scan(field_held, lab_train, emb) if is_duplicate(ham, cos)}
    for r in lab:
        if r["group"] in bad:
            r["split"] = "excluded"
    stats["lab_train_images_excluded_as_duplicates_of_field_val_test"] = sum(1 for r in lab if r["split"] == "excluded")
    return stats


def _split_groups(rows: list[dict], official: dict, val_fraction: float, rng: random.Random, name: str) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    moved = 0
    train_groups_by_label = defaultdict(list)
    for g, members in groups.items():
        if any(official.get(m["id"], "train") == "test" for m in members):
            moved += sum(1 for m in members if official.get(m["id"], "train") != "test")
            for m in members:
                m["split"] = "test"
        else:
            majority = Counter(m["label"] for m in members).most_common(1)[0][0]
            train_groups_by_label[majority].append(g)
    for label, gs in sorted(train_groups_by_label.items()):
        gs = sorted(gs)
        rng.shuffle(gs)
        total = sum(len(groups[g]) for g in gs)
        taken = 0
        for g in gs:
            to_val = taken < val_fraction * total
            if to_val:
                taken += len(groups[g])
            for m in groups[g]:
                m["split"] = "val" if to_val else "train"
    sizes_ = sorted((len(v) for v in groups.values()), reverse=True)
    return {f"{name}_groups": len(groups), f"{name}_largest_groups": sizes_[:5],
            f"{name}_images_moved_from_official_train_to_test_because_their_group_touches_test": moved}


def mark_exports(b: Bench) -> None:
    rng = random.Random(SEED + 2)
    by = defaultdict(list)
    for r in b.rows:
        r["export"] = 1 if r["split"] in ("val", "test") else 0
        if r["split"] == "train":
            by[(r["domain"], r["source"], r["label"])].append(r)
    for _, rs in sorted(by.items()):
        for r in rng.sample(rs, min(EXPORT_TRAIN_PER_CLASS, len(rs))):
            r["export"] = 1


def _quality(path: str) -> str:
    from app.ml.disease_model import check_image_quality
    q = check_image_quality(open_rgb(path))
    return "ok" if q.ok else q.code


def compute_quality(b: Bench, workers: int) -> None:
    todo = [r for r in b.rows if r["export"]]
    with mp.Pool(workers) as pool:
        codes = pool.map(_quality, [str(b.out / r["path"]) for r in todo], chunksize=32)
    for r, c in zip(todo, codes):
        r["quality"] = c


# ------------------------------------------------------------------------------------------ verification

def contact_sheet(pairs: list[dict], out: pathlib.Path) -> None:
    if not pairs:
        return
    t = 150
    sheet = Image.new("RGB", (2 * t + 10, len(pairs) * (t + 28)), "white")
    d = ImageDraw.Draw(sheet)
    for k, p in enumerate(pairs):
        y = k * (t + 28)
        for c, path in enumerate((p["a"], p["b"])):
            im = open_rgb(path)
            im.thumbnail((t, t))
            sheet.paste(im, (c * (t + 10), y))
        d.text((2, y + t + 4), p["cap"], fill="black")
    sheet.save(out, quality=90)


def _pct(a):
    if not a:
        return None
    return {**{f"p{p}": round(float(np.percentile(a, p)), 4) for p in (50, 90, 99)}, "max": round(float(max(a)), 4)}


def verify(b: Bench, emb: dict) -> dict:
    report = {"method": (
        "1) every image belongs to one leakage group (lab: PlantVillage leaf id + identical files + near-duplicates; "
        "field: identical/near-duplicate whole photos and near-duplicate leaf crops) and a group never spans two splits. "
        f"Near-duplicate = dihedral pHash distance <= {PHASH_STRICT}, or <= {PHASH_LOOSE} with ImageNet-feature cosine "
        f">= {COS_CONFIRM}; 'dihedral' = minimum over the 8 flips/rotations, which is how the Kaggle copy augmented. "
        "2) Independent re-check of every val/test image against every train image (same class for lab, any class for "
        f"field): pairs meeting the rule must be 0; looser pairs (pHash <= {PHASH_CANDIDATE}) are counted and saved as "
        "contact sheets for checking by eye. 3) Nearest-train cosine of val/test images vs the same statistic between "
        "train images of different groups: leaked val/test images would sit clearly closer to train. "
        "4) Cross-domain: field val/test vs lab train.")}
    for domain in ("lab", "field"):
        rows = [r for r in b.rows if r["domain"] == domain]
        split_of_group, sha_split = defaultdict(set), defaultdict(set)
        for r in rows:
            split_of_group[r["group"]].add(r["split"])
            sha_split[r["sha256"]].add(r["split"])
        rep = {"groups_in_more_than_one_split": sum(1 for s in split_of_group.values() if len(s - {"excluded"}) > 1),
               "identical_files_in_more_than_one_split": sum(1 for s in sha_split.values() if len(s - {"excluded"}) > 1)}
        if domain == "lab":
            leaf_split = defaultdict(set)
            for r in rows:
                if not b.leaf[r["id"]].startswith("fallback:"):
                    leaf_split[b.leaf[r["id"]]].add(r["split"])
            rep["leaf_ids_in_more_than_one_split"] = sum(1 for s in leaf_split.values() if len(s - {"excluded"}) > 1)
        train = [r for r in rows if r["split"] == "train"]
        for held in ("val", "test"):
            q = [r for r in rows if r["split"] == held]
            if not q or not train:
                continue
            blocks = defaultdict(lambda: ([], []))
            for r in q:
                blocks[r["label"] if domain == "lab" else "*"][0].append(r)
            for r in train:
                key = r["label"] if domain == "lab" else "*"
                if key in blocks:
                    blocks[key][1].append(r)
            dup, cands, nn, top = 0, [], [], []
            for qs, ts in blocks.values():
                if not ts:
                    continue
                for i, j, ham, cos in pair_scan(qs, ts, emb):
                    dup += is_duplicate(ham, cos)
                    if ham <= PHASH_CANDIDATE:
                        cands.append((ham, cos, qs[i], ts[j]))
                te = np.stack([emb[t["id"]] for t in ts]).astype(np.float32)
                qe = np.stack([emb[x["id"]] for x in qs]).astype(np.float32)
                for s in range(0, len(qs), 1024):
                    sims = qe[s:s + 1024] @ te.T
                    for k, j in enumerate(sims.argmax(axis=1)):
                        nn.append(float(sims[k, j]))
                        top.append((float(sims[k, j]), qs[s + k], ts[j]))
            top.sort(key=lambda t: -t[0])
            cands.sort(key=lambda t: (t[0], -t[1]))
            rep[f"{held}_vs_train"] = {
                "images": len(q), "duplicate_pairs_by_merge_rule": dup,
                f"unmerged_pairs_pHash_le_{PHASH_CANDIDATE}_to_check_by_eye": len(cands),
                "nearest_train_cosine": _pct(nn),
                "top_cosine_pairs": [[a["id"], t["id"], round(s, 4)] for s, a, t in top[:10]]}
            contact_sheet([{"a": b.out / a["path"], "b": b.out / t["path"], "cap": f"cos {s:.3f} {a['label'][:20]}|{t['label'][:20]}"}
                           for s, a, t in top[:24]], b.out / f"leakage_top_cosine_{domain}_{held}.jpg")
            contact_sheet([{"a": b.out / a["path"], "b": b.out / t["path"], "cap": f"ham {h} cos {c:.3f} {a['label'][:16]}|{t['label'][:16]}"}
                           for h, c, a, t in cands[:30]], b.out / f"leakage_phash_pairs_{domain}_{held}.jpg")
        if len(train) > 1:   # what "not leaked" looks like: a train image's nearest train image from another group
            rng = np.random.default_rng(SEED)
            te = np.stack([emb[t["id"]] for t in train]).astype(np.float32)
            groups = np.array([t["group"] for t in train])
            labels = np.array([t["label"] for t in train])
            ref = []
            for k in rng.choice(len(train), size=min(2000, len(train)), replace=False):
                mask = groups != groups[k]
                if domain == "lab":
                    mask &= labels == labels[k]
                if mask.any():
                    ref.append(float((te[mask] @ te[k]).max()))
            rep["reference_train_vs_other_group_nearest_cosine"] = _pct(ref)
        report[domain] = rep
    lab_train = [r for r in b.rows if r["domain"] == "lab" and r["split"] == "train"]
    field_held = [r for r in b.rows if r["domain"] == "field" and r["split"] in ("val", "test")]
    pairs = pair_scan(field_held, lab_train, emb)
    near = sorted((p for p in pairs if p[2] <= PHASH_CANDIDATE), key=lambda p: p[2])
    report["field_val_test_vs_lab_train"] = {
        "duplicate_pairs_by_merge_rule": sum(1 for _, _, h, c in pairs if is_duplicate(h, c)),
        f"unmerged_pairs_pHash_le_{PHASH_CANDIDATE}_to_check_by_eye": len(near)}
    contact_sheet([{"a": b.out / field_held[i]["path"], "b": b.out / lab_train[j]["path"], "cap": f"ham {h} cos {c:.3f}"}
                   for i, j, h, c in near[:30]], b.out / "leakage_phash_pairs_field_vs_lab_train.jpg")
    return report


def label_check_sample(b: Bench) -> None:
    rng = random.Random(SEED + 3)
    by = defaultdict(list)
    for r in b.rows:
        if r["domain"] == "field" and r["split"] == "test":
            by[r["label"]].append(r)
    sample = []
    for _, rs in sorted(by.items()):
        sample += rng.sample(rs, min(len(rs), max(2, round(0.05 * len(rs)))))
    t, cols = 180, 6
    sheet = Image.new("RGB", (cols * t, max(1, (len(sample) + cols - 1) // cols) * (t + 30)), "white")
    d = ImageDraw.Draw(sheet)
    for k, r in enumerate(sample):
        im = open_rgb(b.out / r["path"])
        im.thumbnail((t - 4, t - 4))
        x, y = (k % cols) * t, (k // cols) * (t + 30)
        sheet.paste(im, (x + 2, y + 2))
        d.text((x + 2, y + t), f"{k} {r['label'][:28]}", fill="black")
    sheet.save(b.out / "label_check_field_test.jpg", quality=90)
    with open(b.out / "label_check_field_test.csv", "w", encoding="utf-8") as f:
        f.write("n,id,label,label_ok(y/n),comment\n")
        for k, r in enumerate(sample):
            f.write(f"{k},{r['id']},{r['label']},,\n")


def sizes(b: Bench, stats: dict) -> dict:
    out = {"stats": stats, "licenses": LICENSES, "unmapped_source_labels": {k: dict(v) for k, v in b.unmapped.items()}}
    tab = defaultdict(lambda: defaultdict(Counter))
    for r in b.rows:
        tab[r["domain"]][r["label"] or f"[{r['kind']}:{r['source']}]"][r["split"]] += 1
    out["per_class"] = {d: {k: dict(v) for k, v in sorted(t.items())} for d, t in tab.items()}
    out["totals"] = {d: dict(Counter(r["split"] for r in b.rows if r["domain"] == d)) for d in tab}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--fieldplant-coco", type=pathlib.Path)
    ap.add_argument("--extra-dir", type=pathlib.Path)
    ap.add_argument("--lab-limit-per-class", type=int, default=None, help="quick trials only; the frozen benchmark uses all")
    ap.add_argument("--embedder", default="timm-imagenet:mobilenetv2_100.ra_in1k")
    ap.add_argument("--workers", type=int, default=max(1, mp.cpu_count()))
    ap.add_argument("--smoke", action="store_true", help="tiny local run on ml_training/data/cache (no downloads)")
    args = ap.parse_args()

    import torch
    import candidates
    device = "cuda" if torch.cuda.is_available() else "cpu"
    embedder = candidates.load(args.embedder).to(device)
    emb: dict = {}

    mapping = load_mapping()
    b = Bench(args.out)
    if args.smoke:
        add_smoke_sources(b, mapping)
    else:
        add_plantvillage(b, mapping, args.lab_limit_per_class)
        add_plantdoc(b, mapping)
        if args.fieldplant_coco:
            add_fieldplant_coco(b, mapping, args.fieldplant_coco)
    print(f"embeddings for {len(b.rows)} lab/field images ...")
    compute_embeddings(b, embedder, b.rows, emb)
    stats = assign_groups_and_splits(b, emb)
    if not args.smoke:
        add_negatives(b)
    add_derived_negatives(b)
    if args.extra_dir:
        add_extra(b, args.extra_dir)
    compute_embeddings(b, embedder, b.rows, emb)
    mark_exports(b)
    print("quality gate on exported rows ...")
    compute_quality(b, args.workers)
    print("leakage verification ...")
    report = verify(b, emb)
    report["embedder"] = args.embedder
    report["smoke_test_only"] = bool(args.smoke)
    (args.out / "leakage_report.json").write_text(json.dumps(report, indent=2, default=str))
    label_check_sample(b)
    sz = sizes(b, stats)
    (args.out / "sizes.json").write_text(json.dumps(sz, indent=2))
    write_manifest(b.rows, args.out / "manifest.csv.gz")
    print(json.dumps({k: v for k, v in report.items() if k != "method"}, indent=1, default=str)[:6000])
    print(json.dumps({"stats": stats, "totals": sz["totals"]}, indent=1))
    print(f"wrote {len(b.rows)} rows to {args.out / 'manifest.csv.gz'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
