"""
Evaluate every candidate identically from its exported predictions and apply the pre-registered decision rule
(docs/DISEASE_MODEL_SELECTION.md). Runs on CPU in a few minutes; no images are read.

Run from backend/:
  python ml_training/selection/evaluate_candidates.py --data-root <benchmark folder> \
      [--latency ml_training/results/selection/latency.json] [--out ml_training/results/selection]
Reads  <data-root>/manifest.csv.gz and <data-root>/predictions/<candidate name>.npz
Writes comparison.json, comparison.md, reliability_<name>.png, risk_coverage.png, deploy_config_<name>.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import re
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "benchmark"))
sys.path.insert(0, str(BACKEND))
import metrics as M  # noqa: E402
from common import LABEL_INDEX, LABELS, read_manifest  # noqa: E402

from app.data.treatments import SUPPORTED_CROPS, TREATMENTS  # noqa: E402
from app.ml import calibration as cal  # noqa: E402

CONFIG = HERE / "selection_config.json"
RULE_DOC = BACKEND.parent / "docs" / "DISEASE_MODEL_SELECTION.md"
DEPLOYED_OOD = BACKEND / "app" / "ml" / "artifacts" / "ood_reference.npz"
PRED_CROP = np.array([TREATMENTS[l]["crop"].lower() for l in LABELS])
SUPPORTED = {c.lower() for c in SUPPORTED_CROPS}
# fixed categorical order (dataviz reference palette, light mode), one slot per candidate, never cycled
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]


def rule_fingerprint() -> str:
    text = RULE_DOC.read_text(encoding="utf-8")
    m = re.search(r"<!-- RULE START -->(.*?)<!-- RULE END -->", text, re.S)
    return hashlib.sha256(m.group(1).strip().replace("\r\n", "\n").encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------------------ loading

class Data:
    """Manifest rows that have predictions, sorted by id (so every candidate is aligned identically)."""

    def __init__(self, rows: list[dict]):
        rows = sorted((r for r in rows if r["export"] == "1"), key=lambda r: r["id"])
        self.ids = np.array([r["id"] for r in rows])
        self.domain = np.array([r["domain"] for r in rows])
        self.split = np.array([r["split"] for r in rows])
        self.y = np.array([LABEL_INDEX.get(r["label"], -1) for r in rows])
        self.kind = np.array([r["kind"] for r in rows])
        self.crop = np.array([r["crop"].lower() for r in rows])
        self.q_ok = np.array([r["quality"] == "ok" for r in rows])
        # bootstrap unit: the source photo for field crops, the leakage group (leaf) otherwise
        self.unit = np.array([r["photo"] if r["domain"] == "field" else r["group"] for r in rows])

    def mask(self, domain=None, split=None, labeled=True):
        m = np.ones(len(self.ids), bool)
        if domain is not None:
            m &= np.isin(self.domain, [domain] if isinstance(domain, str) else domain)
        if split is not None:
            m &= self.split == split
        if labeled:
            m &= self.y >= 0
        return m


def load_predictions(path: pathlib.Path, data: Data):
    z = np.load(path, allow_pickle=False)
    order = {i: k for k, i in enumerate(z["ids"])}
    missing = [i for i in data.ids if i not in order]
    if missing:
        raise ValueError(f"{path.name}: {len(missing)} manifest rows have no prediction, e.g. {missing[:3]}")
    idx = np.array([order[i] for i in data.ids])
    meta = json.loads(str(z["meta"]))
    if meta["labels"] != LABELS:
        raise ValueError(f"{path.name}: label order differs from app/ml/model_labels.json")
    return z["logits"][idx].astype(np.float64), z["emb"][idx].astype(np.float32), meta


# ------------------------------------------------------------------------------------------ procedure

def out_of_range(emb, data: Data, pct: float, deployed: bool):
    if deployed:
        ref = np.load(DEPLOYED_OOD)
        cent, thr = ref["centroids"], float(ref["threshold"])
    else:
        tr = data.mask(split="train")
        cent = np.stack([emb[tr & (data.y == c)].mean(0) if (tr & (data.y == c)).any() else np.zeros(emb.shape[1])
                         for c in range(len(LABELS))])
        cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-12)
        val = data.mask(split="val") & data.q_ok
        thr = float(np.percentile((emb[val] @ cent.T).max(1), pct))
    sim = (emb @ cent.T).max(1)
    return sim >= thr, thr


def evaluate(name: str, logits, emb, data: Data, cfg: dict, deployed: bool = False) -> dict:
    t = cfg["targets"]
    in_range, ood_thr = out_of_range(emb, data, cfg["ood_percentile"], deployed)
    fv = data.mask("field", "val") & data.q_ok
    if deployed:
        T, t_ans, t_high = 1.0, 0.60, 0.85
    else:
        T = cal.fit_temperature(logits[fv], data.y[fv])
    raw = cal.softmax(logits)
    probs = cal.softmax(logits, T)
    conf, pred = probs.max(1), probs.argmax(1)
    correct = pred == data.y
    eligible = data.q_ok & in_range
    if not deployed:
        t_ans = cal.choose_threshold(conf[fv], correct[fv], t["answer_accuracy"], eligible[fv], t["min_answered_val"])
        t_high = cal.choose_threshold(conf[fv], correct[fv], t["high_accuracy"], eligible[fv], t["min_answered_val"])
    answered = eligible & (conf >= t_ans)
    high = answered & (conf >= t_high)
    crop_ok = (PRED_CROP[pred] == data.crop) & np.isin(data.crop, list(SUPPORTED))
    res = {"name": name, "temperature": round(T, 4), "answer_threshold": _num(t_ans), "high_threshold": _num(t_high),
           "ood_threshold": round(ood_thr, 4), "deployed_settings": deployed}
    B, seed = cfg["bootstrap"]["n"], cfg["bootstrap"]["seed"]
    boot = {}
    for domain in ("lab", "field", "extra"):
        m = data.mask(domain, "test")
        if not m.any():
            continue
        W = M.group_weights(data.unit[m], B, seed)
        one = np.ones(m.sum())
        y, p, c = data.y[m], pred[m], correct[m]
        d = {"images": int(m.sum()), "photos_or_leaf_groups": int(len(np.unique(data.unit[m]))),
             "quality_gate_pass": round(float(data.q_ok[m].mean()), 4),
             "out_of_range_rejected": round(float((data.q_ok[m] & ~in_range[m]).mean()), 4),
             "top1": M.with_ci(M.accuracy(c, one), M.accuracy(c, W)),
             "macro_f1": M.with_ci(M.macro_f1(y, p, one)[0], M.macro_f1(y, p, W)),
             "per_class_recall": {LABELS[k]: v for k, v in M.per_class_recall(y, p).items()}}
        q = m & data.q_ok
        d["ece_before_temperature"] = round(cal.expected_calibration_error(raw[q].max(1), (raw[q].argmax(1) == data.y[q])), 4)
        d["ece_after_temperature"] = round(cal.expected_calibration_error(conf[q], correct[q]), 4)
        d["reliability_before"] = cal.reliability_bins(raw[q].max(1), raw[q].argmax(1) == data.y[q], 10)
        d["reliability_after"] = cal.reliability_bins(conf[q], correct[q], 10)
        for mode, ans in (("no_crop", answered), ("crop_given", answered & crop_ok)):
            pt = M.selective(c, ans[m], high[m], one)
            bs = M.selective(c, ans[m], high[m], W)
            d[mode] = {k: M.with_ci(pt[k], bs[k]) for k in pt}
            boot[(domain, mode)] = bs
        # risk-coverage curve (no crop): answer the k most confident eligible test images
        e = eligible[m]
        order = np.argsort(-np.where(e, conf[m], -1))
        n_e = int(e.sum())
        cum = np.cumsum(c[order][:n_e])
        ks = np.unique(np.linspace(1, max(n_e, 1), 50).astype(int)) if n_e else []
        d["risk_coverage"] = [[round(k / m.sum(), 4), round(float(cum[k - 1] / k), 4)] for k in ks]
        res[domain] = d
    neg = data.mask("negative", "test", labeled=False)
    if neg.any():
        Wn = M.group_weights(data.ids[neg], B, seed)
        a = answered[neg]
        res["negative"] = {"images": int(neg.sum()),
                           "diagnosis_given": M.with_ci(M.accuracy(a, np.ones(neg.sum())), M.accuracy(a, Wn)),
                           "by_kind": {k: {"images": int((data.kind[neg] == k).sum()),
                                           "diagnosis_given": round(float(a[data.kind[neg] == k].mean()), 4)}
                                       for k in sorted(set(data.kind[neg]))}}
    vm = fv
    res["field_val"] = {"images": int(vm.sum()), "coverage": round(float(answered[vm].mean()), 4),
                        "accuracy_when_answered": round(float(correct[vm & answered].mean()), 4) if (vm & answered).any() else None}
    res["_boot"] = boot
    return res


def _num(x):
    return None if x is None or math.isinf(x) else round(float(x), 4)


# ------------------------------------------------------------------------------------------ decision

def decide(results: dict, cfg: dict, latency: dict) -> dict:
    base = results.get("a_baseline")
    if base is None:
        return {"decision": "not applied: a_baseline predictions missing"}
    bf = base["field"]["no_crop"]
    log, eligible = [], []
    for name, r in results.items():
        c = cfg["candidates"].get(name, {})
        if not c.get("can_win"):
            continue
        f = r["field"]["no_crop"]
        reasons = []
        if not c.get("license_ok"):
            reasons.append(f"E1 license not confirmed ({c.get('license_note', 'no note')})")
        lat = latency.get(name, {}).get("median_s_all_threads")
        if lat is None:
            reasons.append("E2 CPU latency not measured")
        elif lat > cfg["latency_limit_s"]:
            reasons.append(f"E2 CPU latency {lat:.2f} s > {cfg['latency_limit_s']} s")
        if "negative" in r and "negative" in base and \
                r["negative"]["diagnosis_given"]["value"] > base["negative"]["diagnosis_given"]["value"]:
            reasons.append(f"E3 negatives diagnosed {r['negative']['diagnosis_given']['value']} > baseline "
                           f"{base['negative']['diagnosis_given']['value']}")
        if f["coverage"]["value"] < bf["coverage"]["value"]:
            reasons.append(f"E4 field coverage {f['coverage']['value']} < baseline {bf['coverage']['value']}")
        acc, bacc = f["accuracy_when_answered"]["value"], bf["accuracy_when_answered"]["value"]
        floor = bacc if bacc is not None else cfg["targets"]["answer_accuracy"]
        if acc is None or acc < floor:
            reasons.append(f"E4 field accuracy-when-answered {acc} < {floor}")
        distinguishable = (not M.ci_overlap(f["coverage"], bf["coverage"]) and f["coverage"]["value"] > bf["coverage"]["value"]) or \
            (bacc is not None and acc is not None and not M.ci_overlap(f["accuracy_when_answered"], bf["accuracy_when_answered"]) and acc > bacc)
        if not reasons and not distinguishable:
            reasons.append("intervals overlap the baseline on both field coverage and accuracy-when-answered -> keep the simpler baseline")
        log.append({"candidate": name, "eligible_and_distinguishable": not reasons, "reasons": reasons})
        if not reasons:
            eligible.append(name)
    if not eligible:
        return {"decision": "a_baseline", "why": "no candidate is eligible and distinguishable", "log": log}
    best = max(eligible, key=lambda n: results[n]["field"]["no_crop"]["coverage"]["value"])
    bfield = results[best]["field"]["no_crop"]
    simpler = [n for n in eligible if cfg["candidates"][n]["params"] < cfg["candidates"][best]["params"]
               and M.ci_overlap(results[n]["field"]["no_crop"]["coverage"], bfield["coverage"])
               and M.ci_overlap(results[n]["field"]["no_crop"]["accuracy_when_answered"], bfield["accuracy_when_answered"])]
    winner = min(simpler, key=lambda n: cfg["candidates"][n]["params"]) if simpler else best
    why = f"highest field coverage among eligible+distinguishable: {best}"
    if winner != best:
        why += f"; {winner} is smaller and its intervals overlap {best}'s on both field metrics"
    return {"decision": winner, "why": why, "log": log}


def paired_differences(results: dict) -> dict:
    out = {}
    base = results.get("a_baseline")
    if not base:
        return out
    for name, r in results.items():
        if name == "a_baseline":
            continue
        d = {}
        for metric in ("coverage", "accuracy_when_answered", "wrong_answered_rate"):
            diff = r["_boot"][("field", "no_crop")][metric] - base["_boot"][("field", "no_crop")][metric]
            pt_a, pt_b = r["field"]["no_crop"][metric]["value"], base["field"]["no_crop"][metric]["value"]
            d[metric] = M.with_ci(None if pt_a is None or pt_b is None else pt_a - pt_b, diff)
        out[name] = d
    return out


# ------------------------------------------------------------------------------------------ report

def plots(results: dict, out: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#8a8984",
                         "axes.labelcolor": "#52514e", "xtick.color": "#52514e", "ytick.color": "#52514e",
                         "font.size": 9})
    for name, r in results.items():
        fig, axes = plt.subplots(1, 2, figsize=(9, 4), sharey=True)
        for ax, domain in zip(axes, ("field", "lab")):
            ax.plot([0, 1], [0, 1], color="#b5b4ad", lw=1, ls="--", label="perfect calibration")
            if domain in r:
                for key, col, lab in (("reliability_before", SERIES[0], "before temperature"),
                                      ("reliability_after", SERIES[1], f"after T = {r['temperature']}")):
                    pts = [(b["confidence"], b["accuracy"], b["n"]) for b in r[domain][key] if b["n"]]
                    if pts:
                        xs, ys, ns = zip(*pts)
                        ax.plot(xs, ys, color=col, lw=2, marker="o", ms=4, label=lab)
                ax.set_title(f"{domain} test - ECE {r[domain]['ece_before_temperature']} -> {r[domain]['ece_after_temperature']}",
                             fontsize=9, color="#0b0b0b", loc="left")
            ax.set_xlabel("model confidence")
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.grid(color="#e6e5e0", lw=0.6)
        axes[0].set_ylabel("observed accuracy")
        axes[0].legend(frameon=False, loc="upper left")
        fig.suptitle(f"Reliability - {name}", x=0.01, ha="left", fontsize=10)
        fig.tight_layout()
        fig.savefig(out / f"reliability_{name}.png", dpi=130)
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(9, 4), sharey=True)
    for ax, domain in zip(axes, ("field", "lab")):
        for k, (name, r) in enumerate(results.items()):
            if domain in r and r[domain]["risk_coverage"]:
                xs, ys = zip(*r[domain]["risk_coverage"])
                ax.plot(xs, ys, color=SERIES[k % len(SERIES)], lw=2, label=name)
                op = r[domain]["no_crop"]
                if op["coverage"]["value"] and op["accuracy_when_answered"]["value"] is not None:
                    ax.plot([op["coverage"]["value"]], [op["accuracy_when_answered"]["value"]], "o", ms=8,
                            color=SERIES[k % len(SERIES)], markeredgecolor="white", markeredgewidth=2)
        ax.set_title(f"{domain} test: answering the most confident images first", fontsize=9, loc="left")
        ax.set_xlabel("coverage (share of all test images answered)")
        ax.set_xlim(0, 1)
        ax.grid(color="#e6e5e0", lw=0.6)
    axes[0].set_ylabel("accuracy when answered")
    axes[0].legend(frameon=False, fontsize=8)
    fig.text(0.01, 0.01, "dot = operating point chosen on validation", fontsize=8, color="#52514e")
    fig.tight_layout()
    fig.savefig(out / "risk_coverage.png", dpi=130)
    plt.close(fig)


def _fmt(x):
    if x is None or x.get("value") is None:
        return "-"
    v = x["value"]
    if x.get("ci95"):
        return f"{v:.3f} [{x['ci95'][0]:.3f}, {x['ci95'][1]:.3f}]"
    return f"{v:.3f}"


def markdown(results: dict, cfg: dict, latency: dict, decision: dict, paired: dict, fp: str) -> str:
    lines = [f"# Candidate comparison", "", f"Rule fingerprint: `{fp}`", "",
             "Values are test-set point estimates with [95% bootstrap interval]. Field = PlantDoc test leaf crops.", "",
             "| Candidate | Field top-1 | Field macro F1 | Field coverage | Field acc. when answered | Field wrong-answered | "
             "Lab top-1 | Lab acc. when answered | Negatives diagnosed | ECE field before -> after | CPU s/img | Params (M) |",
             "|---|" + "---|" * 11]
    for name, r in results.items():
        f, l = r.get("field", {}), r.get("lab", {})
        lat = latency.get(name.replace("_as_deployed", ""), {}).get("median_s_all_threads")
        params = cfg["candidates"].get(name.replace("_as_deployed", ""), {}).get("params")
        lines.append("| " + " | ".join([
            name, _fmt(f.get("top1")), _fmt(f.get("macro_f1")), _fmt(f.get("no_crop", {}).get("coverage")),
            _fmt(f.get("no_crop", {}).get("accuracy_when_answered")), _fmt(f.get("no_crop", {}).get("wrong_answered_rate")),
            _fmt(l.get("top1")), _fmt(l.get("no_crop", {}).get("accuracy_when_answered")),
            _fmt(r.get("negative", {}).get("diagnosis_given")),
            f"{f.get('ece_before_temperature', '-')} -> {f.get('ece_after_temperature', '-')}",
            "-" if lat is None else f"{lat:.2f}", "-" if params is None else f"{params / 1e6:.1f}"]) + " |")
    lines += ["", "## Decision", "", f"**{decision.get('decision')}** - {decision.get('why', '')}", ""]
    for entry in decision.get("log", []):
        lines.append(f"- {entry['candidate']}: " + ("eligible and distinguishable" if entry["eligible_and_distinguishable"]
                                                   else "; ".join(entry["reasons"])))
    if paired:
        lines += ["", "## Paired difference vs baseline (field, no crop; same bootstrap resamples)", "",
                  "| Candidate | coverage | accuracy when answered | wrong-answered rate |", "|---|---|---|---|"]
        for n, d in paired.items():
            lines.append(f"| {n} | {_fmt(d['coverage'])} | {_fmt(d['accuracy_when_answered'])} | {_fmt(d['wrong_answered_rate'])} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True, type=pathlib.Path)
    ap.add_argument("--latency", type=pathlib.Path, default=BACKEND / "ml_training" / "results" / "selection" / "latency.json")
    ap.add_argument("--out", type=pathlib.Path, default=BACKEND / "ml_training" / "results" / "selection")
    ap.add_argument("--allow-rule-change", action="store_true", help="smoke tests only")
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text())
    fp = rule_fingerprint()
    if fp != cfg["rule_sha256"] and not args.allow_rule_change:
        print(f"Decision rule text changed since it was registered ({fp} != {cfg['rule_sha256']}). Refusing.")
        return 2
    data = Data(read_manifest(args.data_root / "manifest.csv.gz"))
    latency = json.loads(args.latency.read_text()) if args.latency.exists() else {}
    results = {}
    for name in cfg["candidates"]:
        p = args.data_root / "predictions" / f"{name}.npz"
        if not p.exists():
            print(f"(no predictions for {name})")
            continue
        logits, emb, meta = load_predictions(p, data)
        results[name] = evaluate(name, logits, emb, data, cfg)
        if name == "a_baseline" and DEPLOYED_OOD.exists():
            results["a_baseline_as_deployed"] = evaluate("a_baseline_as_deployed", logits, emb, data, cfg, deployed=True)
        print(f"evaluated {name}")
    decision = decide(results, cfg, latency)
    paired = paired_differences({k: v for k, v in results.items() if k != "a_baseline_as_deployed"})
    args.out.mkdir(parents=True, exist_ok=True)
    plots(results, args.out)
    clean = {n: {k: v for k, v in r.items() if k != "_boot"} for n, r in results.items()}
    (args.out / "comparison.json").write_text(json.dumps(
        {"rule_sha256": fp, "config": cfg, "latency": latency, "results": clean, "paired_vs_baseline": paired,
         "decision": decision}, indent=1))
    (args.out / "comparison.md").write_text(markdown(results, cfg, latency, decision, paired, fp), encoding="utf-8")
    for name, r in results.items():
        if name.endswith("_as_deployed"):
            continue
        (args.out / f"deploy_config_{name}.json").write_text(json.dumps({
            "candidate": name, "temperature": r["temperature"], "answer_threshold": r["answer_threshold"],
            "high_threshold": r["high_threshold"], "ood_threshold": r["ood_threshold"],
            "targets": cfg["targets"]}, indent=1))
    print((args.out / "comparison.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
