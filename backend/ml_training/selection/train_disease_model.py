"""
Fine-tune an ImageNet-pretrained timm backbone on the frozen benchmark's TRAIN split (lab + field), selecting the
epoch on the VAL split. The test split is never read. Same recipe for every candidate. Needs a GPU (Colab T4 is enough).

Run from backend/ (see ml_training/COLAB_GUIDE.md):
  python ml_training/selection/train_disease_model.py --data-root /content/drive/MyDrive/agriverse_bench \
      --model mobilenetv2_100.ra_in1k --name b_mobilenetv2
Writes <data-root>/checkpoints/<name>/{model.safetensors, config.json, history.json}

Recipe: 38 classes in app/ml/model_labels.json order; AdamW, cosine schedule with 1 warm-up epoch, label
smoothing 0.1, mixed precision; each "epoch" draws --samples-per-epoch images with replacement so that field
crops make up --field-share of them and classes are balanced within each domain (field data is ~20x smaller
than lab data). Strong augmentation: random resized crop (30-100% of the image), flips, TrivialAugmentWide,
colour jitter, occasional blur, random erasing. Epoch selection: best macro F1 on FIELD val.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import sys
import time
from collections import Counter

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "benchmark"))
import candidates  # noqa: E402
import metrics as M  # noqa: E402
from common import LABEL_INDEX, LABELS, open_rgb, read_manifest  # noqa: E402

DEFAULT_LR = {"mobilenetv2": 1e-3, "efficientnet": 1e-3, "convnext": 2e-4, "deit": 2e-4, "vit": 2e-4}
IMG_SIZE, CROP_PCT = 224, 0.875


def build_transforms(mean, std):
    from torchvision import transforms as T
    train = T.Compose([
        T.RandomResizedCrop(IMG_SIZE, scale=(0.3, 1.0), interpolation=T.InterpolationMode.BICUBIC),
        T.RandomHorizontalFlip(), T.RandomVerticalFlip(),
        T.TrivialAugmentWide(interpolation=T.InterpolationMode.BICUBIC),
        T.ColorJitter(0.3, 0.3, 0.3, 0.03),
        T.RandomApply([T.GaussianBlur(5, sigma=(0.1, 2.0))], p=0.2),
        T.ToTensor(), T.Normalize(mean, std),
        T.RandomErasing(p=0.25, value="random"),
    ])
    # evaluation preprocessing is exactly the one used at export / inference time
    evalt = lambda img: candidates._resize_center_crop(img, IMG_SIZE, CROP_PCT, mean, std)  # noqa: E731
    return train, evalt


class Rows:
    def __init__(self, root, rows, tf):
        self.root, self.rows, self.tf = root, rows, tf

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        return self.tf(open_rgb(self.root / r["path"])), LABEL_INDEX[r["label"]]


def sampler_weights(rows, field_share: float) -> np.ndarray:
    count = Counter((r["domain"], r["label"]) for r in rows)
    classes = Counter(r["domain"] for r in {(r["domain"], r["label"]): r for r in rows}.values())
    share = {"lab": 1 - field_share, "field": field_share}
    return np.array([share[r["domain"]] / (classes[r["domain"]] * count[(r["domain"], r["label"])]) for r in rows])


def evaluate(model, loader, device):
    import torch
    model.eval()
    ys, ps = [], []
    with torch.no_grad(), torch.autocast(device_type=device, enabled=device == "cuda"):
        for x, y in loader:
            ps.append(model(x.to(device)).argmax(1).cpu().numpy())
            ys.append(y.numpy())
    y, p = np.concatenate(ys), np.concatenate(ps)
    return {"top1": round(float((y == p).mean()), 4), "macro_f1": round(float(M.macro_f1(y, p, np.ones(len(y)))[0]), 4)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True, type=pathlib.Path)
    ap.add_argument("--model", required=True, help="timm name with pretrained tag, e.g. convnext_tiny.fb_in1k")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--samples-per-epoch", type=int, default=24000)
    ap.add_argument("--field-share", type=float, default=0.4)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float)
    ap.add_argument("--weight-decay", type=float, default=0.05)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seed", type=int, default=20261011)
    ap.add_argument("--max-train-rows", type=int, help="smoke tests only")
    ap.add_argument("--no-pretrained", action="store_true", help="smoke tests only")
    args = ap.parse_args()

    import timm
    import torch
    from safetensors.torch import save_file

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rows = read_manifest(args.data_root / "manifest.csv.gz")
    train = [r for r in rows if r["split"] == "train" and r["domain"] in ("lab", "field") and r["label"]]
    if args.max_train_rows:
        train = random.Random(args.seed).sample(train, min(args.max_train_rows, len(train)))
    val = {d: [r for r in rows if r["split"] == "val" and r["domain"] == d and r["label"]] for d in ("field", "lab")}
    assert not any(r["split"] == "test" for r in train)

    model = timm.create_model(args.model, pretrained=not args.no_pretrained, num_classes=len(LABELS),
                              drop_path_rate=0.1 if any(k in args.model for k in ("convnext", "deit", "vit", "efficientnet")) else 0.0)
    cfg = timm.data.resolve_data_config({}, model=model)
    mean, std = tuple(cfg["mean"]), tuple(cfg["std"])
    tf_train, tf_eval = build_transforms(mean, std)
    model.to(device)
    lr = args.lr or next((v for k, v in DEFAULT_LR.items() if k in args.model), 5e-4)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=args.weight_decay)
    steps_per_epoch = args.samples_per_epoch // args.batch
    total = steps_per_epoch * args.epochs
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=total, pct_start=1 / args.epochs,
                                                anneal_strategy="cos", div_factor=25, final_div_factor=1e3)
    scaler = torch.cuda.amp.GradScaler(enabled=device == "cuda")
    loss_fn = torch.nn.CrossEntropyLoss(label_smoothing=0.1)
    w = sampler_weights(train, args.field_share)
    sampler = torch.utils.data.WeightedRandomSampler(torch.as_tensor(w, dtype=torch.double), args.samples_per_epoch, replacement=True,
                                                     generator=torch.Generator().manual_seed(args.seed))
    train_loader = torch.utils.data.DataLoader(Rows(args.data_root, train, tf_train), batch_size=args.batch, sampler=sampler,
                                               num_workers=args.workers, drop_last=True, pin_memory=device == "cuda")
    val_loaders = {d: torch.utils.data.DataLoader(Rows(args.data_root, v, tf_eval), batch_size=128, num_workers=args.workers)
                   for d, v in val.items() if v}
    out = args.out or args.data_root / "checkpoints" / args.name
    out.mkdir(parents=True, exist_ok=True)
    history, best = [], (-1.0, None)
    print(f"train rows {len(train)} ({Counter(r['domain'] for r in train)}), val {[(d, len(v)) for d, v in val.items()]}, "
          f"lr {lr}, device {device}")
    for epoch in range(args.epochs):
        model.train()
        t0, run_loss, n = time.time(), 0.0, 0
        for x, y in train_loader:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast(device_type=device, enabled=device == "cuda"):
                loss = loss_fn(model(x), y)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            run_loss += float(loss) * len(y)
            n += len(y)
        ev = {d: evaluate(model, l, device) for d, l in val_loaders.items()}
        rec = {"epoch": epoch + 1, "train_loss": round(run_loss / max(n, 1), 4), "val": ev, "seconds": round(time.time() - t0)}
        history.append(rec)
        print(json.dumps(rec), flush=True)
        score = ev.get("field", ev.get("lab"))["macro_f1"]
        if score > best[0]:
            best = (score, epoch + 1)
            save_file({k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()}, str(out / "model.safetensors"))
    config = {"name": args.name, "arch": args.model, "labels": LABELS, "img_size": IMG_SIZE, "crop_pct": CROP_PCT,
              "mean": list(mean), "std": list(std), "best_epoch": best[1], "best_field_val_macro_f1": best[0],
              "recipe": {k: v for k, v in vars(args).items() if k not in ("data_root", "out")} | {"lr": lr},
              "train_rows": dict(Counter(r["domain"] for r in train)),
              "start_weights": f"timm/{args.model} (ImageNet-1k, Apache-2.0)" if not args.no_pretrained else "random (smoke test)",
              "training_data": "PlantVillage train split (CC BY-SA 3.0) + PlantDoc train split (CC BY 4.0) of the frozen benchmark"}
    (out / "config.json").write_text(json.dumps(config, indent=1))
    (out / "history.json").write_text(json.dumps(history, indent=1))
    print(f"best epoch {best[1]} (field val macro F1 {best[0]}); saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
