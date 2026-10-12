"""
CPU latency, memory and size per candidate, on THIS machine (run locally, not on Colab).

Per image, as the API would do it for a phone photo (4000 x 3000 px):
  quality gate  +  preprocess  +  one forward pass (logits + embedding)  +  Grad-CAM (forward + backward).
Trained candidates are timed with random weights of the same architecture (time does not depend on weight
values), so this can run before training finishes. The current baseline is timed with its real weights.

Run from backend/:  python ml_training/selection/bench_latency.py
Writes ml_training/results/selection/latency.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import platform
import statistics
import sys
import time

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(BACKEND))
import candidates  # noqa: E402

DEFAULT = {
    "a_baseline": "hf:linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification",
    "b_mobilenetv2": "timm-arch:mobilenetv2_100",
    "c_efficientnet_b0": "timm-arch:efficientnet_b0",
    "c_convnext_tiny": "timm-arch:convnext_tiny",
    "c_deit_small": "timm-arch:deit_small_patch16_224",
}


def cpu_name() -> str:
    try:
        if sys.platform == "win32":
            import subprocess
            out = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
                                 capture_output=True, text=True, timeout=30).stdout.strip()
            if out:
                return out
    except Exception:
        pass
    return platform.processor() or platform.machine()


def phone_photo():
    from PIL import Image
    cache = BACKEND / "ml_training" / "data" / "cache" / "agyaatcoder__PlantDoc" / "images" / "0.img"
    img = Image.open(cache).convert("RGB") if cache.exists() else \
        Image.fromarray(np.random.default_rng(0).integers(0, 255, (600, 800, 3), dtype=np.uint8))
    return img.resize((4000, 3000))


def time_candidate(spec: str, threads: int, repeats: int) -> dict:
    import psutil
    import torch
    from pytorch_grad_cam import GradCAM
    from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget
    from app.ml.disease_model import check_image_quality

    torch.set_num_threads(threads)
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    cand = candidates.load(spec)
    rss_loaded = proc.memory_info().rss
    img = phone_photo()
    layer = cand.gradcam_target_layer()
    reshape = candidates.vit_reshape_transform if "deit" in spec or "vit" in spec else None
    module = cand.logits_module()
    parts = {"quality_gate": [], "preprocess": [], "forward": [], "gradcam": []}
    peak = rss_loaded
    for k in range(repeats + 2):
        t0 = time.perf_counter()
        check_image_quality(img)
        t1 = time.perf_counter()
        x = cand.preprocess(img).unsqueeze(0)
        t2 = time.perf_counter()
        logits, _ = cand.forward(x)
        t3 = time.perf_counter()
        with GradCAM(model=module, target_layers=[layer], reshape_transform=reshape) as cam:
            heat = cam(input_tensor=x, targets=[ClassifierOutputTarget(int(np.argmax(logits[0])))])
        t4 = time.perf_counter()
        assert heat.shape[-1] == x.shape[-1]
        peak = max(peak, proc.memory_info().rss)
        if k >= 2:   # 2 warm-up runs
            for name, a, b in (("quality_gate", t0, t1), ("preprocess", t1, t2), ("forward", t2, t3), ("gradcam", t3, t4)):
                parts[name].append(b - a)
    totals = [sum(v[i] for v in parts.values()) for i in range(repeats)]
    return {"median_s": round(statistics.median(totals), 3), "p90_s": round(float(np.percentile(totals, 90)), 3),
            "parts_median_s": {k: round(statistics.median(v), 3) for k, v in parts.items()},
            "params": cand.n_params(), "fp32_size_mb": round(cand.n_params() * 4 / 1e6, 1),
            "rss_model_loaded_mb": round((rss_loaded - rss0) / 1e6, 1), "rss_peak_mb": round(peak / 1e6, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", action="append", help="name=spec (default: all from DEFAULT)")
    ap.add_argument("--repeats", type=int, default=15)
    ap.add_argument("--out", type=pathlib.Path, default=BACKEND / "ml_training" / "results" / "selection" / "latency.json")
    args = ap.parse_args()
    import torch
    specs = dict(c.split("=", 1) for c in args.candidate) if args.candidate else DEFAULT
    out = json.loads(args.out.read_text()) if args.out.exists() else {}
    all_threads = torch.get_num_threads()
    for name, spec in specs.items():
        r_all = time_candidate(spec, all_threads, args.repeats)
        r_two = time_candidate(spec, 2, args.repeats)
        out[name] = {"spec": spec, "machine": f"{cpu_name()}, {all_threads} torch threads",
                     "median_s_all_threads": r_all["median_s"], "median_s_2_threads": r_two["median_s"],
                     "all_threads": r_all, "two_threads": r_two,
                     "measured": time.strftime("%Y-%m-%d %H:%M"),
                     "note": "random weights of the same architecture" if spec.startswith("timm-arch:") else "real weights"}
        print(name, json.dumps({k: out[name][k] for k in ("median_s_all_threads", "median_s_2_threads")}),
              r_all["parts_median_s"], f"params {r_all['params']}", f"peak RSS {r_all['rss_peak_mb']} MB")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
