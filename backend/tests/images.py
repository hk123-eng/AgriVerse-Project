"""Synthetic test images for the quality gate and the detect endpoint (no model needed)."""
import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def to_bytes(img: Image.Image, fmt="JPEG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt, quality=92)
    return buf.getvalue()


def leaf(size=400, spots=True, seed=0) -> Image.Image:
    """Green leaf-shaped ellipse with veins and optional brown lesions on a light background."""
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", (size, size), (215, 212, 205))
    d = ImageDraw.Draw(img)
    d.ellipse([size * 0.15, size * 0.08, size * 0.85, size * 0.92], fill=(58, 128, 48))
    cx = size // 2
    d.line([(cx, int(size * 0.1)), (cx, int(size * 0.9))], fill=(110, 170, 90), width=3)
    for y in range(int(size * 0.2), int(size * 0.85), max(size // 12, 8)):
        d.line([(cx, y), (int(size * 0.27), y - size // 10)], fill=(100, 160, 85), width=2)
        d.line([(cx, y), (int(size * 0.73), y - size // 10)], fill=(100, 160, 85), width=2)
    if spots:
        for _ in range(9):
            x, y = rng.integers(int(size * 0.3), int(size * 0.7), 2)
            r = int(rng.integers(size // 40, size // 18))
            d.ellipse([x - r, y - r, x + r, y + r], fill=(120, 80, 30))
    arr = np.array(img).astype(np.int16) + rng.integers(-6, 7, (size, size, 3))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def noise(size=400, seed=1) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (size, size, 3), dtype=np.uint8))


def dark(size=400) -> Image.Image:
    return Image.fromarray((np.asarray(leaf(size)) * 0.08).astype(np.uint8))


def blank(size=400) -> Image.Image:
    return Image.new("RGB", (size, size), (128, 128, 128))


def blurry(size=400) -> Image.Image:
    return leaf(size).filter(ImageFilter.GaussianBlur(9))


def non_plant(size=400) -> Image.Image:
    """Blue/grey geometric scene - sharp, natural-ish statistics, but no leaf colours."""
    img = Image.new("RGB", (size, size), (70, 90, 160))
    d = ImageDraw.Draw(img)
    for i in range(0, size, 40):
        d.rectangle([i, i // 2, i + 30, i // 2 + 60], fill=(200, 200, 220))
        d.line([(0, i), (size, size - i)], fill=(30, 30, 60), width=3)
    return img


# ------------------------------------------------------------ synthetic soil health card (shared by unit and browser tests)

SOIL_CARD_LINES = [
    "SOIL HEALTH CARD - Test Report",
    "S.No  Parameter                    Value   Unit    Rating",
    "1     pH                           7.9             Slightly alkaline",
    "2     EC                           0.42    dS/m    Normal",
    "3     Organic Carbon (OC)          0.38    %       Low",
    "4     Available Nitrogen (N)       212     kg/ha   Low",
    "5     Available Phosphorus (P2O5)  41      kg/ha   Medium",
    "6     Available Potassium (K)      295     kg/ha   High",
    "7     Available Sulphur (S)        8.5     mg/kg   Low",
    "8     Zinc (Zn)                    0.45    mg/kg   Deficient",
    "9     Iron (Fe)                    6.2     mg/kg   Sufficient",
    "10    Boron (B)                    0.62    mg/kg   Sufficient",
]


def make_pdf(lines) -> bytes:
    """Minimal single-page PDF with a Helvetica text layer (no extra dependency)."""
    content = ["BT", "/F1 10 Tf", "40 800 Td", "14 TL"]
    for line in lines:
        content.append("(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*")
    content.append("ET")
    stream = "\n".join(content).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)
