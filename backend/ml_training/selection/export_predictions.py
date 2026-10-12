"""
Run one candidate over every exported row of the frozen benchmark and save its raw outputs.

All metrics are computed later, locally and identically for every candidate, by evaluate_candidates.py
from these files - so the GPU only has to produce logits and embeddings.

Run from backend/:
  python ml_training/selection/export_predictions.py --data-root /content/drive/MyDrive/agriverse_bench \
      --candidate hf:linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification --name a_baseline
Writes <data-root>/predictions/<name>.npz  (ids, logits over app/ml/model_labels.json order, embeddings, meta)
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "benchmark"))
import candidates  # noqa: E402
from common import LABELS, open_rgb, read_manifest  # noqa: E402


class _Images:
    def __init__(self, root, rows, cand):
        self.root, self.rows, self.cand = root, rows, cand

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        return self.cand.preprocess(open_rgb(self.root / self.rows[i]["path"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True, type=pathlib.Path)
    ap.add_argument("--manifest", type=pathlib.Path, help="default: <data-root>/manifest.csv.gz")
    ap.add_argument("--candidate", required=True, help="spec, see candidates.py")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=pathlib.Path, help="default: <data-root>/predictions/<name>.npz")
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rows = [r for r in read_manifest(args.manifest or args.data_root / "manifest.csv.gz") if r["export"] == "1"]
    cand = candidates.load(args.candidate).to(device)
    loader = torch.utils.data.DataLoader(_Images(args.data_root, rows, cand), batch_size=args.batch,
                                         num_workers=args.workers if sys.platform != "win32" else 0)
    t0 = time.time()
    logits, embs = [], []
    for k, batch in enumerate(loader):
        lo, em = cand.forward(batch)
        logits.append(lo)
        embs.append(em.astype(np.float16))
        if k % 20 == 0:
            print(f"  {k * args.batch}/{len(rows)}", flush=True)
    meta = {"name": args.name, "candidate": args.candidate, "labels": LABELS, "n_params": cand.n_params(),
            "device": device, "torch": torch.__version__, "seconds": round(time.time() - t0, 1),
            "exported": time.strftime("%Y-%m-%d %H:%M:%S")}
    out = args.out or args.data_root / "predictions" / f"{args.name}.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, ids=np.array([r["id"] for r in rows]), logits=np.concatenate(logits).astype(np.float32),
                        emb=np.concatenate(embs), meta=json.dumps(meta))
    print(f"wrote {out} ({len(rows)} rows, {meta['seconds']} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
