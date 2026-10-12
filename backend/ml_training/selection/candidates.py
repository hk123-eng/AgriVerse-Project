"""
One interface for every candidate so they are evaluated identically.

Spec strings:
  hf:<hub id or local dir>        a transformers image classifier, e.g. the current baseline
                                  hf:linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification
  timm:<checkpoint dir>           a model trained by train_disease_model.py (config.json + model.safetensors)
  timm-arch:<timm model name>     architecture only, random weights (CPU latency / memory measurement)
  timm-imagenet:<timm model name> ImageNet-pretrained features only, no plant logits (used for de-duplication)
  clip:<hub id>                   zero-shot CLIP reference, e.g. clip:openai/clip-vit-base-patch32

Every candidate returns logits over app/ml/model_labels.json order (38) and an L2-normalised embedding.
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "benchmark"))
from common import LABELS, LABEL_INDEX  # noqa: E402

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def _torch():
    import torch
    return torch


class Candidate:
    name: str
    has_logits = True

    def preprocess(self, img: Image.Image):
        raise NotImplementedError

    def forward(self, batch):
        """batch: float tensor (N,3,H,W) -> (logits np (N,38) or None, embedding np (N,D) L2-normalised)."""
        raise NotImplementedError

    def to(self, device):
        self.device = device
        self.model.to(device)
        return self

    def n_params(self) -> int:
        return int(sum(p.numel() for p in self.model.parameters()))

    def gradcam_target_layer(self):
        """Layer used for Grad-CAM (last spatial feature map)."""
        raise NotImplementedError

    def logits_module(self):
        """nn.Module mapping pixel tensor -> logits in LABELS order (for Grad-CAM)."""
        raise NotImplementedError


def _resize_center_crop(img: Image.Image, size: int, crop_pct: float, mean, std):
    torch = _torch()
    short = int(round(size / crop_pct))
    w, h = img.size
    scale = short / min(w, h)
    img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.BICUBIC)
    w, h = img.size
    left, top = (w - size) // 2, (h - size) // 2
    img = img.crop((left, top, left + size, top + size))
    x = torch.from_numpy(np.asarray(img, dtype=np.float32) / 255.0).permute(2, 0, 1)
    m = torch.tensor(mean).view(3, 1, 1)
    s = torch.tensor(std).view(3, 1, 1)
    return (x - m) / s


def _l2(e: np.ndarray) -> np.ndarray:
    return e / np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)


class HFCandidate(Candidate):
    def __init__(self, model_id: str):
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        self.name = model_id
        self.processor = AutoImageProcessor.from_pretrained(model_id)
        self.model = AutoModelForImageClassification.from_pretrained(model_id).eval()
        id2label = self.model.config.id2label
        names = [id2label[i] for i in range(len(id2label))]
        missing = [l for l in LABELS if l not in names]
        if missing:
            raise ValueError(f"{model_id} does not output these labels: {missing}")
        self.order = [names.index(l) for l in LABELS]
        self.device = "cpu"

    def preprocess(self, img):
        return self.processor(images=img, return_tensors="pt")["pixel_values"][0]

    def _base(self):
        return getattr(self.model, self.model.base_model_prefix)

    def forward(self, batch):
        torch = _torch()
        with torch.no_grad():
            base_out = self._base()(pixel_values=batch.to(self.device))
            pooled = base_out.pooler_output
            if pooled.dim() > 2:
                pooled = pooled.flatten(1)
            logits = self.model.classifier(self.model.dropout(pooled)) if hasattr(self.model, "dropout") \
                else self.model.classifier(pooled)
        logits = logits.float().cpu().numpy()[:, self.order]
        return logits, _l2(pooled.float().cpu().numpy())

    def gradcam_target_layer(self):
        torch = _torch()
        base = self._base()
        if hasattr(base, "conv_1x1"):  # MobileNetV2
            return base.conv_1x1
        return [m for m in self.model.modules() if isinstance(m, torch.nn.Conv2d)][-1]

    def logits_module(self):
        torch = _torch()
        model, order = self.model, self.order

        class _M(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.m = model

            def forward(self, x):
                return self.m(pixel_values=x).logits[:, order]
        return _M()


class TimmCandidate(Candidate):
    def __init__(self, arch: str, num_classes: int, pretrained: bool = False, checkpoint: pathlib.Path | None = None,
                 img_size: int = 224, crop_pct: float = 0.875, mean=IMAGENET_MEAN, std=IMAGENET_STD, name=None):
        import timm
        self.name = name or arch
        self.arch = arch
        self.model = timm.create_model(arch, pretrained=pretrained, num_classes=num_classes).eval()
        if checkpoint is not None:
            from safetensors.torch import load_file
            self.model.load_state_dict(load_file(str(checkpoint)))
        self.img_size, self.crop_pct, self.mean, self.std = img_size, crop_pct, mean, std
        self.has_logits = num_classes == len(LABELS)
        self.device = "cpu"

    @classmethod
    def from_dir(cls, d: pathlib.Path):
        cfg = json.loads((d / "config.json").read_text())
        if cfg["labels"] != LABELS:
            raise ValueError(f"{d}: label order differs from app/ml/model_labels.json")
        return cls(cfg["arch"], len(LABELS), checkpoint=d / "model.safetensors", img_size=cfg["img_size"],
                   crop_pct=cfg["crop_pct"], mean=tuple(cfg["mean"]), std=tuple(cfg["std"]), name=cfg.get("name", d.name))

    def preprocess(self, img):
        return _resize_center_crop(img, self.img_size, self.crop_pct, self.mean, self.std)

    def forward(self, batch):
        torch = _torch()
        with torch.no_grad():
            feats = self.model.forward_features(batch.to(self.device))
            pooled = self.model.forward_head(feats, pre_logits=True)
            logits = self.model.get_classifier()(pooled) if self.has_logits else None
        emb = _l2(pooled.float().cpu().numpy())
        return (logits.float().cpu().numpy() if logits is not None else None), emb

    def gradcam_target_layer(self):
        return gradcam_layer_for_timm(self.model)

    def logits_module(self):
        return self.model


def gradcam_layer_for_timm(model):
    """Last spatial block for CNNs. ViTs need a reshape transform (see vit_reshape_transform)."""
    if getattr(model, "conv_head", None) is not None:   # MobileNetV2 / EfficientNet in timm
        return model.conv_head
    if hasattr(model, "stages"):          # ConvNeXt
        return model.stages[-1]
    if hasattr(model, "blocks"):          # ViT / DeiT: last block's first norm
        return model.blocks[-1].norm1
    if hasattr(model, "features"):
        return model.features[-1]
    raise ValueError(f"no Grad-CAM layer rule for {type(model).__name__}")


def vit_reshape_transform(tensor, grid: int = 14):
    """(N, 1 + grid*grid, C) tokens -> (N, C, grid, grid), dropping the class token."""
    t = tensor[:, -grid * grid:, :]
    return t.reshape(t.size(0), grid, grid, t.size(2)).permute(0, 3, 1, 2)


class ClipCandidate(Candidate):
    """Zero-shot reference only: logits = CLIP image-text similarity to one prompt per label."""

    def __init__(self, model_id: str):
        from transformers import CLIPModel, CLIPProcessor
        from app.data.treatments import TREATMENTS
        torch = _torch()
        self.name = model_id
        self.model = CLIPModel.from_pretrained(model_id).eval()
        self.processor = CLIPProcessor.from_pretrained(model_id)
        prompts = []
        for l in LABELS:
            t = TREATMENTS[l]
            prompts.append(f"a photo of a healthy {t['crop'].lower()} leaf" if t["status"] == "healthy"
                           else f"a photo of a {t['crop'].lower()} leaf with {t['condition'].lower()}")
        self.prompts = prompts
        with torch.no_grad():
            tok = self.processor(text=prompts, return_tensors="pt", padding=True)
            te = self.model.get_text_features(**tok)
        self.text = te / te.norm(dim=-1, keepdim=True)
        self.scale = float(self.model.logit_scale.exp())
        self.device = "cpu"

    def to(self, device):
        self.device = device
        self.model.to(device)
        self.text = self.text.to(device)
        return self

    def preprocess(self, img):
        return self.processor(images=img, return_tensors="pt")["pixel_values"][0]

    def forward(self, batch):
        torch = _torch()
        with torch.no_grad():
            ie = self.model.get_image_features(pixel_values=batch.to(self.device))
            ie = ie / ie.norm(dim=-1, keepdim=True)
            logits = self.scale * ie @ self.text.T
        return logits.float().cpu().numpy(), ie.float().cpu().numpy()


def load(spec: str) -> Candidate:
    kind, _, arg = spec.partition(":")
    if kind == "hf":
        return HFCandidate(arg)
    if kind == "timm":
        return TimmCandidate.from_dir(pathlib.Path(arg))
    if kind == "timm-arch":
        return TimmCandidate(arg, len(LABELS), pretrained=False, name=f"{arg} (random weights)")
    if kind == "timm-imagenet":
        return TimmCandidate(arg, 0, pretrained=True, name=f"{arg} (ImageNet features)")
    if kind == "clip":
        return ClipCandidate(arg)
    raise ValueError(f"unknown candidate spec {spec!r}")


def run_images(cand: Candidate, images, batch_size: int = 64, device: str = "cpu"):
    """Iterate PIL images (any iterable) -> stacked (logits | None, embeddings)."""
    torch = _torch()
    logits, embs, buf = [], [], []

    def flush():
        lo, em = cand.forward(torch.stack(buf))
        if lo is not None:
            logits.append(lo)
        embs.append(em)
        buf.clear()

    for img in images:
        buf.append(cand.preprocess(img))
        if len(buf) == batch_size:
            flush()
    if buf:
        flush()
    lo = np.concatenate(logits) if logits else None
    return lo, (np.concatenate(embs) if embs else np.zeros((0, 0), np.float32))


__all__ = ["load", "run_images", "Candidate", "LABELS", "LABEL_INDEX", "vit_reshape_transform", "gradcam_layer_for_timm"]
