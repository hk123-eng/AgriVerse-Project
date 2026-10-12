"""
Extract soil-test values from an uploaded report.

  PDF with a text layer  -> pypdf text extraction            (method "pdf-text")
  scanned PDF / image    -> RapidOCR (ONNX, no system deps)   (method "image-ocr")

Then a line-based parser finds parameters (pH, EC, OC, N, P, K, S, Zn, Fe, Cu,
Mn, B) and the first plausible number after each label. Every value is
returned with the source line it came from and a confidence level so the
farmer can check and correct it. OCR output is always marked uncertain.
"""
import io
import re

from app.data.fertilizer_rules import PLAUSIBLE, NUTRIENT_LABELS, NUTRIENT_UNITS


class ExtractionError(Exception):
    pass


# (key, label regex). Order matters: more specific patterns first.
PATTERNS = [
    ("ph", r"\bp\.?\s?h\b(?!\w)"),
    ("ec", r"electrical\s*conductivity|\be\.?\s?c\.?\b(?!\w)"),
    ("organic_carbon", r"organic\s*carbon|\bo\.?\s?c\.?\b(?!\w)"),
    ("nitrogen", r"nitrogen|\(\s*n\s*\)"),
    ("phosphorus", r"phosph[oa]rus|p2o5|p₂o₅|\(\s*p\s*\)"),
    ("potassium", r"potassium|potash|k2o|k₂o|\(\s*k\s*\)"),
    ("sulphur", r"sulph?ur|sulfur|\(\s*s\s*\)"),
    ("zinc", r"zinc|\(\s*zn\s*\)|^\W*\d*\W*zn\b"),
    ("iron", r"\biron\b|\(\s*fe\s*\)|^\W*\d*\W*fe\b"),
    ("copper", r"copper|\(\s*cu\s*\)|^\W*\d*\W*cu\b"),
    ("manganese", r"manganese|\(\s*mn\s*\)|^\W*\d*\W*mn\b"),
    ("boron", r"boron|\(\s*b\s*\)"),
]

NUMBER = re.compile(r"(?<![\d.])(\d{1,4}(?:[.,]\d{1,3})?)(?![\d])")  # OCR often drops spaces: "Nitrogen260kg/ha"
P_FROM_P2O5 = 0.4364
K_FROM_K2O = 0.8301
PPM_TO_KG_HA = 2.24  # assumes a 15 cm plough layer (~2.24 million kg soil per hectare)


def extract_text(data: bytes, content_type: str, filename: str = "") -> tuple[str, str]:
    name = (filename or "").lower()
    if content_type == "application/pdf" or name.endswith(".pdf"):
        text = _pdf_text(data)
        if len(re.sub(r"\s", "", text)) >= 20:
            return text, "pdf-text"
        return _ocr_pdf(data), "image-ocr"
    if content_type in ("image/jpeg", "image/jpg", "image/png", "image/webp") or name.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return _ocr_image(data), "image-ocr"
    raise ExtractionError("Unsupported file type. Upload a PDF or a JPG/PNG photo of the soil test report.")


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:10])
    except Exception as e:
        raise ExtractionError(f"Could not read the PDF: {e}") from e


_ENGINE = None


def _ocr_engine():
    global _ENGINE
    if _ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as e:
            raise ExtractionError("OCR engine (rapidocr-onnxruntime) is not installed; enter values manually.") from e
        _ENGINE = RapidOCR()
    return _ENGINE


def _ocr_lines(image) -> str:
    import numpy as np
    result, _ = _ocr_engine()(np.array(image.convert("RGB")))
    if not result:
        return ""
    # result: [[box, text, score], ...]; rebuild lines by grouping boxes with similar vertical centre
    items = sorted(((sum(p[1] for p in box) / 4, min(p[0] for p in box), text) for box, text, _ in result))
    lines, current, last_y = [], [], None
    for y, x, text in items:
        if last_y is not None and abs(y - last_y) > 12:
            lines.append(" ".join(t for _, t in sorted(current)))
            current = []
        current.append((x, text))
        last_y = y
    if current:
        lines.append(" ".join(t for _, t in sorted(current)))
    return "\n".join(lines)


def _ocr_image(data: bytes) -> str:
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:
        raise ExtractionError("The uploaded file could not be read as an image.") from e
    return _ocr_lines(img)


def _ocr_pdf(data: bytes) -> str:
    try:
        import pypdfium2 as pdfium
    except ImportError as e:
        raise ExtractionError("This PDF has no text layer and the PDF renderer (pypdfium2) is not installed; enter values manually.") from e
    pdf = pdfium.PdfDocument(data)
    texts = []
    for i in range(min(len(pdf), 3)):
        texts.append(_ocr_lines(pdf[i].render(scale=2.5).to_pil()))
    return "\n".join(texts)


def parse_values(text: str, method: str) -> dict:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    found = {}
    for i, line in enumerate(lines):
        low = line.lower()
        for key, pattern in PATTERNS:
            if key in found:
                continue
            m = re.search(pattern, low)
            if not m:
                continue
            after = line[m.end():]
            value, src, next_line = _first_plausible(key, after), line, False
            if value is None and i + 1 < len(lines) and not _has_label(lines[i + 1]):
                value, src, next_line = _first_plausible(key, lines[i + 1]), f"{line} / {lines[i + 1]}", True
            if value is None:
                continue
            value, notes = _normalize_units(key, value, low + " " + (lines[i + 1].lower() if next_line else ""))
            lo, hi = PLAUSIBLE[key]
            if not lo <= value <= hi:
                continue
            confidence = "high" if method == "pdf-text" else "medium"
            if next_line or notes:
                confidence = "low"
            found[key] = {
                "value": round(value, 3), "unit": NUTRIENT_UNITS[key], "label": NUTRIENT_LABELS[key],
                "source_text": src[:160], "confidence": confidence, "notes": notes,
            }
            break  # one parameter per line
    return found


def _has_label(line: str) -> bool:
    low = line.lower()
    return any(re.search(p, low) for _, p in PATTERNS)


FORMULAS = re.compile(r"p2o5|k2o|p₂o₅|k₂o|co2|h2o", re.IGNORECASE)


def _first_plausible(key: str, text: str):
    lo, hi = PLAUSIBLE[key]
    text = FORMULAS.sub(" ", text)  # don't read the '2' in 'P2O5' as a value
    for m in NUMBER.finditer(text):
        try:
            v = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        if key == "ph" and not 3 <= v <= 11:
            continue
        if lo <= v <= hi * 3:  # allow headroom before unit conversion
            return v
    return None


def _normalize_units(key: str, value: float, context: str) -> tuple[float, list[str]]:
    notes = []
    if key == "phosphorus" and ("p2o5" in context or "p₂o₅" in context):
        value *= P_FROM_P2O5
        notes.append("converted from P2O5 to P (x0.4364)")
    if key == "potassium" and ("k2o" in context or "k₂o" in context):
        value *= K_FROM_K2O
        notes.append("converted from K2O to K (x0.8301)")
    if key in ("nitrogen", "phosphorus", "potassium") and re.search(r"\bppm\b|mg\s*/\s*kg", context) and "kg/ha" not in context:
        value *= PPM_TO_KG_HA
        notes.append("converted from mg/kg to kg/ha assuming a 15 cm soil layer (x2.24)")
    if key == "organic_carbon" and "g/kg" in context:
        value /= 10
        notes.append("converted from g/kg to %")
    return value, notes


def extract(data: bytes, content_type: str, filename: str = "") -> dict:
    text, method = extract_text(data, content_type, filename)
    values = parse_values(text, method)
    uncertain = method == "image-ocr" or any(v["confidence"] != "high" for v in values.values()) or len(values) < 3
    return {
        "method": method,
        "values": values,
        "uncertain": uncertain,
        "message": (
            "Values were read automatically and may be wrong. Check every value against your report and correct it before saving."
            if uncertain else "Values were read from the PDF text. Please still check them against your report before saving."
        ),
        "raw_text_preview": text[:1500],
        "basis": f"{'text extraction from PDF' if method == 'pdf-text' else 'OCR (RapidOCR)'} followed by rule-based label matching",
    }
