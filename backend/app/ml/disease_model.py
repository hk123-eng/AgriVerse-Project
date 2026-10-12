"""
Plant-health inference pipeline.

Order of operations:
  1. Image quality gate (resolution, exposure, contrast, blur, noise, leaf content)
  2. Classifier inference (pretrained PlantVillage-style model from Hugging Face)
  3. Uncertainty tiering from confidence
  4. Grad-CAM explainability overlay (computed from the real model's gradients)
  5. Affected-area heuristic (OpenCV colour thresholding inside the leaf region - NOT segmentation)
  6. Severity and image health score from documented formulas

NON-NEGOTIABLE: nothing here fabricates a number. If the model cannot load,
ModelUnavailableError is raised and the API returns 503 - there is no fake
fallback prediction.
"""
import base64
import io
import threading
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.config import PLANT_DISEASE_MODEL

MODEL_NAME = PLANT_DISEASE_MODEL
MODEL_VERSION = MODEL_NAME
TRAINED_ON = "PlantVillage-derived 'New Plant Diseases Dataset' (lab photos of single leaves on plain backgrounds)"

_processor = None
_model = None
_lock = threading.Lock()


class ModelUnavailableError(RuntimeError):
    pass


def _load_model():
    global _processor, _model
    if _model is not None:
        return
    with _lock:
        if _model is not None:
            return
        try:
            import torch  # noqa: F401
            from transformers import AutoImageProcessor, AutoModelForImageClassification
        except ImportError as e:
            raise ModelUnavailableError(
                "ML dependencies (torch/transformers) are not installed. Install requirements.txt to enable inference."
            ) from e
        try:
            processor = AutoImageProcessor.from_pretrained(MODEL_NAME)
            model = AutoModelForImageClassification.from_pretrained(MODEL_NAME)
            model.eval()
        except Exception as e:
            raise ModelUnavailableError(
                f"Could not load model '{MODEL_NAME}'. Check internet access on first run (the model is "
                f"downloaded once from Hugging Face and cached) or the PLANT_DISEASE_MODEL setting. Error: {e}"
            ) from e
        _processor, _model = processor, model


def model_labels() -> list[str]:
    _load_model()
    return [_model.config.id2label[i] for i in range(len(_model.config.id2label))]


def is_loaded() -> bool:
    return _model is not None


def prepare(image: Image.Image) -> Image.Image:
    """Apply EXIF orientation (phone photos) and convert to RGB."""
    return ImageOps.exif_transpose(image).convert("RGB")


# ---------------------------------------------------------------------------
# 1. IMAGE QUALITY GATE
# ---------------------------------------------------------------------------

@dataclass
class QualityResult:
    ok: bool
    reason: Optional[str] = None
    code: Optional[str] = None
    metrics: dict = field(default_factory=dict)


MIN_RESOLUTION = 128           # shorter side, px
DARKNESS_THRESHOLD = 40.0      # mean grey level (0-255)
BRIGHTNESS_THRESHOLD = 235.0   # mean grey level - washed out
CONTRAST_THRESHOLD = 18.0      # std of grey level - flat/blank image
BLUR_THRESHOLD = 60.0          # Laplacian variance at a normalized 512 px size
NOISE_CORR_THRESHOLD = 0.25    # adjacent-pixel correlation: random noise ~0; real PlantVillage photos measured >= 0.49 (1st pct)
LEAF_MIN_FRACTION = 0.08       # largest leaf-coloured connected region must cover >= 8% of the image
GREEN_MIN_FRACTION = 0.03      # some green tissue must be present somewhere


def _normalized(image: Image.Image, size: int = 512) -> np.ndarray:
    img = image.copy()
    img.thumbnail((size, size))
    return np.array(img)


def leaf_mask(rgb: np.ndarray) -> np.ndarray:
    """Binary mask of the largest leaf-coloured region (holes filled so lesions are included)."""
    smooth = cv2.medianBlur(rgb, 5)
    hsv = cv2.cvtColor(smooth, cv2.COLOR_RGB2HSV)
    # green -> yellow -> brown hue band (OpenCV hue is 0-179), reasonably saturated, not black
    mask = cv2.inRange(hsv, (8, 40, 35), (95, 255, 255))
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return np.zeros(mask.shape, np.uint8)
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    region = np.where(labels == largest, 255, 0).astype(np.uint8)
    contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(region)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    return filled


def check_image_quality(image: Image.Image) -> QualityResult:
    w, h = image.size
    if min(w, h) < MIN_RESOLUTION:
        return QualityResult(False, f"Image resolution is too low ({w}x{h}). Use at least {MIN_RESOLUTION} px on the shorter side.", "low_resolution")

    rgb = _normalized(image)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float64)
    brightness = float(gray.mean())
    contrast = float(gray.std())
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    a, b = gray[:, :-1].ravel(), gray[:, 1:].ravel()
    neighbour_corr = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 1.0

    hsv = cv2.cvtColor(cv2.medianBlur(rgb, 5), cv2.COLOR_RGB2HSV)
    green = cv2.inRange(hsv, (30, 40, 35), (90, 255, 255))
    green_fraction = float(np.count_nonzero(green)) / green.size
    leaf = leaf_mask(rgb)
    leaf_fraction = float(np.count_nonzero(leaf)) / leaf.size

    metrics = {
        "brightness": round(brightness, 1), "contrast": round(contrast, 1), "blur_score": round(blur, 1),
        "neighbour_correlation": round(neighbour_corr, 3), "leaf_fraction": round(leaf_fraction, 3),
        "green_fraction": round(green_fraction, 3),
    }

    def fail(reason, code):
        return QualityResult(False, reason, code, metrics)

    if brightness < DARKNESS_THRESHOLD:
        return fail("Image is too dark. Take the photo in daylight, without shadow on the leaf.", "too_dark")
    if brightness > BRIGHTNESS_THRESHOLD:
        return fail("Image is overexposed (too bright). Avoid direct glare on the leaf.", "too_bright")
    if contrast < CONTRAST_THRESHOLD:
        return fail("Image has almost no detail (blank or flat). Photograph a single leaf filling most of the frame.", "low_contrast")
    if neighbour_corr < NOISE_CORR_THRESHOLD:
        return fail("Image looks like noise or is heavily corrupted, not a photo of a leaf.", "noise")
    if blur < BLUR_THRESHOLD:
        return fail("Image is too blurry. Hold the camera steady and tap the leaf to focus.", "blurry")
    if leaf_fraction < LEAF_MIN_FRACTION or green_fraction < GREEN_MIN_FRACTION:
        return fail("No leaf was found in this image. Photograph one leaf, close up, filling most of the frame.", "no_plant")
    return QualityResult(True, metrics=metrics)


# ---------------------------------------------------------------------------
# 2 & 3. CLASSIFIER + UNCERTAINTY
# ---------------------------------------------------------------------------

def predict(image: Image.Image, top_k: int = 3) -> list[dict]:
    """[{'label': str, 'confidence': float 0-1}, ...] sorted by confidence."""
    _load_model()
    import torch

    inputs = _processor(images=image, return_tensors="pt")
    with torch.no_grad():
        probs = torch.nn.functional.softmax(_model(**inputs).logits, dim=-1)[0]
    top = torch.topk(probs, k=min(top_k, probs.shape[-1]))
    return [
        {"label": _model.config.id2label[idx], "confidence": round(float(score), 4)}
        for score, idx in zip(top.values.tolist(), top.indices.tolist())
    ]


# ---------------------------------------------------------------------------
# OUT-OF-DISTRIBUTION CHECK (see ml_training/build_ood_reference.py)
# ---------------------------------------------------------------------------

_OOD_PATH = __import__("pathlib").Path(__file__).resolve().parent / "artifacts" / "ood_reference.npz"
_ood = None


def embedding(image: Image.Image) -> np.ndarray:
    """L2-normalized pooled MobileNetV2 features (1280-d) of the classifier's backbone."""
    _load_model()
    import torch
    x = _processor(images=image, return_tensors="pt")["pixel_values"]
    with torch.no_grad():
        e = _model.mobilenet_v2(pixel_values=x).pooler_output[0].numpy()
    return e / np.linalg.norm(e)


def ood_similarity(image: Image.Image) -> Optional[dict]:
    """Best cosine similarity to the 38 class centroids, and whether it is below the threshold.
    None if the reference file is missing (check skipped, reported in the response)."""
    global _ood
    if _ood is None:
        if not _OOD_PATH.exists():
            return None
        data = np.load(_OOD_PATH)
        _ood = (data["centroids"], float(data["threshold"]))
    centroids, threshold = _ood
    sim = float((centroids @ embedding(image)).max())
    return {"similarity": round(sim, 3), "threshold": round(threshold, 3), "in_distribution": sim >= threshold}


HIGH_CONFIDENCE = 0.85
MEDIUM_CONFIDENCE = 0.60


def uncertainty_tier(confidence: float) -> dict:
    if confidence >= HIGH_CONFIDENCE:
        return {"level": "high", "message": "The model is confident about this result. Still confirm with an expert before treating."}
    if confidence >= MEDIUM_CONFIDENCE:
        return {"level": "medium", "message": "The model is moderately confident. Take a second photo of another affected leaf to confirm."}
    return {"level": "low", "message": "The result is inconclusive. No diagnosis is given."}


RETAKE_GUIDANCE = [
    "Photograph a single leaf that shows the symptoms, filling most of the frame.",
    "Use daylight without harsh shadows or glare; avoid flash.",
    "Hold the camera steady and tap the leaf to focus.",
    "Place the leaf against a plain background (e.g. a sheet of paper) if possible.",
    "If unsure, show the plant to your local Krishi Vigyan Kendra or agriculture officer.",
]


# ---------------------------------------------------------------------------
# 4. GRAD-CAM
# ---------------------------------------------------------------------------

def gradcam_overlay_base64(image: Image.Image, class_index: Optional[int] = None) -> Optional[str]:
    """Base64 PNG of the Grad-CAM heatmap blended over the image, or None if it
    can't be computed for the loaded architecture (never a fake heatmap)."""
    try:
        _load_model()
        import torch
        from pytorch_grad_cam import GradCAM
        from pytorch_grad_cam.utils.image import show_cam_on_image
        from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget

        class _LogitsOnly(torch.nn.Module):
            def __init__(self, m):
                super().__init__()
                self.m = m

            def forward(self, x):
                return self.m(pixel_values=x).logits

        backbone = getattr(_model, "mobilenet_v2", None)
        if backbone is not None and hasattr(backbone, "conv_1x1"):
            target_layer = backbone.conv_1x1
        else:
            convs = [m for m in _model.modules() if isinstance(m, torch.nn.Conv2d)]
            if not convs:
                return None
            target_layer = convs[-1]

        inputs = _processor(images=image, return_tensors="pt")
        pixel_values = inputs["pixel_values"]
        size = pixel_values.shape[-1]
        rgb_img = np.array(image.resize((size, size))).astype(np.float32) / 255.0

        wrapper = _LogitsOnly(_model)
        targets = [ClassifierOutputTarget(class_index)] if class_index is not None else None
        with GradCAM(model=wrapper, target_layers=[target_layer]) as cam:
            grayscale = cam(input_tensor=pixel_values, targets=targets)[0]
        overlay = show_cam_on_image(rgb_img, grayscale, use_rgb=True, image_weight=0.55)

        buf = io.BytesIO()
        Image.fromarray(overlay).save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def label_index(label: str) -> Optional[int]:
    _load_model()
    for i, name in _model.config.id2label.items():
        if name == label:
            return int(i)
    return None


# ---------------------------------------------------------------------------
# 5. AFFECTED AREA (heuristic)
# ---------------------------------------------------------------------------

def affected_area_percent(image: Image.Image) -> Optional[float]:
    """% of the leaf region that is not healthy green (yellow, brown, dark or pale spots).
    Prototype colour heuristic - not true lesion segmentation."""
    rgb = _normalized(image)
    leaf = leaf_mask(rgb)
    leaf_pixels = int(np.count_nonzero(leaf))
    if leaf_pixels == 0:
        return None
    hsv = cv2.cvtColor(cv2.GaussianBlur(rgb, (3, 3), 0), cv2.COLOR_RGB2HSV)
    healthy = cv2.inRange(hsv, (30, 45, 45), (90, 255, 255))
    lesion = cv2.bitwise_and(cv2.bitwise_not(healthy), leaf)
    return round(100.0 * np.count_nonzero(lesion) / leaf_pixels, 1)


# ---------------------------------------------------------------------------
# 6. SEVERITY + IMAGE HEALTH SCORE (documented formulas)
# ---------------------------------------------------------------------------

SEVERITY_FORMULA = "score = affected_area_% x (0.5 + 0.5 x confidence); < 10 Mild, 10-30 Moderate, > 30 Severe"
HEALTH_FORMULA = ("healthy prediction: 100 - 0.5 x affected_area_% (minimum 70); "
                  "diseased prediction: 100 - affected_area_% - 30 x (1 - confidence), capped at 70 and minimum 0 "
                  "(the colour heuristic can miss lesions, e.g. olive-green scab, so a detected disease never scores as 'good')")
DISEASED_SCORE_CAP = 70


def severity_level(affected_pct: float, confidence: float) -> str:
    score = affected_pct * (0.5 + 0.5 * confidence)
    if score < 10:
        return "Mild"
    if score <= 30:
        return "Moderate"
    return "Severe"


def health_score(affected_pct: float, confidence: float, is_healthy: bool) -> int:
    if is_healthy:
        return round(max(100 - affected_pct * 0.5, 70))
    return round(min(max(100 - affected_pct - 30 * (1 - confidence), 0), DISEASED_SCORE_CAP))
