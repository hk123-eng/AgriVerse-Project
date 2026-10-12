"""Shared helpers for the frozen disease-model benchmark (manifest I/O, labels, perceptual hashes)."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import pathlib
import sys

import numpy as np
from PIL import Image, ImageOps

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

LABELS: list[str] = json.loads((BACKEND / "app" / "ml" / "model_labels.json").read_text())["labels"]
LABEL_INDEX = {l: i for i, l in enumerate(LABELS)}
MAPPING_CSV = HERE / "label_mapping.csv"

MANIFEST_FIELDS = [
    "id",          # unique, stable
    "domain",      # lab | field | negative | extra
    "source",      # plantvillage | plantdoc | fieldplant | imagenette | rice | cotton | cassava | beans | derived | extra
    "split",       # train | val | test
    "label",       # one of LABELS, or "" for negatives / unknown
    "kind",        # for negatives: non_plant | unsupported_crop | blurry | dark ; else ""
    "crop",        # crop name for the "farmer selected the crop" mode ("" if unknown)
    "group",       # leakage group: images in one group always share a split
    "photo",       # source photo id (several field crops can come from one photo; bootstrap resamples photos)
    "path",        # relative to the data root
    "sha256",
    "width", "height",
    "quality",     # quality-gate result: "ok" or the rejection code (model-independent, computed once)
    "export",      # 1 = predictions are exported for this row (all val/test + a fixed train sample)
]


def load_mapping() -> dict[tuple[str, str], str]:
    out = {}
    with open(MAPPING_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["our_label"]:
                assert row["our_label"] in LABEL_INDEX, f"mapping to unknown label: {row}"
                out[(row["source"], row["source_label"].strip().lower())] = row["our_label"]
    return out


def write_manifest(rows: list[dict], path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in MANIFEST_FIELDS})


def read_manifest(path: pathlib.Path) -> list[dict]:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def open_rgb(path_or_bytes) -> Image.Image:
    if isinstance(path_or_bytes, (bytes, bytearray)):
        img = Image.open(io.BytesIO(path_or_bytes))
    else:
        img = Image.open(path_or_bytes)
    return ImageOps.exif_transpose(img).convert("RGB")


# ----------------------------------------------------------------------- perceptual hash

def _phash_gray(gray32: np.ndarray) -> int:
    import cv2
    d = cv2.dct(gray32.astype(np.float32))[:8, :8].flatten()
    med = np.median(d[1:])
    bits = d > med
    bits[0] = False
    return int("".join("1" if b else "0" for b in bits), 2)


def dihedral_phashes(img: Image.Image) -> list[int]:
    """pHash of the image under all 8 flips/rotations (index 0 = original). Comparing image A's
    8 hashes with image B's original hash catches flipped/rotated copies, which is how the Kaggle
    'New Plant Diseases' set augmented PlantVillage."""
    g = np.asarray(img.convert("L").resize((32, 32), Image.BILINEAR), dtype=np.float32)
    variants = []
    for k in range(4):
        r = np.rot90(g, k)
        variants += [r, np.fliplr(r)]
    return [_phash_gray(v) for v in variants]


_POPCOUNT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def hamming_matrix(a: np.ndarray, b: np.ndarray, chunk: int = 256) -> np.ndarray:
    """Pairwise Hamming distance between two uint64 hash vectors -> (len(a), len(b)) uint8."""
    a = np.asarray(a, dtype=np.uint64)
    b = np.asarray(b, dtype=np.uint64)
    out = np.empty((len(a), len(b)), dtype=np.uint8)
    for s in range(0, len(a), chunk):
        x = np.bitwise_xor(a[s:s + chunk, None], b[None, :])
        out[s:s + chunk] = _POPCOUNT[x.view(np.uint8).reshape(x.shape + (8,))].sum(axis=-1)
    return out


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, i: int, j: int) -> None:
        ri, rj = self.find(i), self.find(j)
        if ri != rj:
            self.p[max(ri, rj)] = min(ri, rj)
