# Disease model selection - protocol and decision rule

Status: **written 11 October 2026, before any candidate other than the baseline was trained or compared.**
The rule section below is fingerprinted: `ml_training/selection/evaluate_candidates.py` prints the SHA-256 of
the text between the two `RULE` markers and refuses to apply the rule if it differs from
`rule_sha256` in `ml_training/selection/selection_config.json`. Any later change to the rule is therefore visible.

## Benchmark (frozen once, then never changed)

Built by `backend/ml_training/benchmark/build_benchmark.py`; see that file's docstring for sources, licenses and
the leakage checks. Splits: train (training only), val (model selection, temperature, thresholds, out-of-range
threshold), test (reported only). The field test split is PlantDoc's own test split plus any photos grouped with
it as duplicates; it is never used for training or tuning.

## Candidates

| Id | Model | Start weights (license) |
|---|---|---|
| a_baseline | current `linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification`, weights unchanged | third party, license "other" with no text |
| b_mobilenetv2 | MobileNetV2 fine-tuned on lab + field train | `timm/mobilenetv2_100.ra_in1k` (Apache-2.0) |
| c_efficientnet_b0 | EfficientNet-B0, same recipe | `timm/efficientnet_b0.ra_in1k` (Apache-2.0) |
| c_convnext_tiny | ConvNeXt-Tiny, same recipe | `timm/convnext_tiny.fb_in1k` (Apache-2.0) |
| c_deit_small | DeiT-Small ViT, same recipe (only if CPU latency allows) | `timm/deit_small_patch16_224.fb_in1k` (Apache-2.0) |
| d_clip | zero-shot CLIP ViT-B/32 - **reference only, cannot win** | `openai/clip-vit-base-patch32` (MIT) |

Every candidate is evaluated by the same code from exported logits and embeddings. The baseline gets the same
calibration and threshold procedure as the others (its weights are unchanged); its *currently deployed*
behaviour (raw softmax, fixed 0.60 / 0.85 thresholds, current out-of-range file) is reported as an extra row.

## Per-candidate procedure (identical for all)

1. Out-of-range check: class centroids of embeddings from the fixed train sample (lab + field);
   threshold = 2nd percentile of best-centroid similarity on val images that passed the quality gate.
2. Temperature T fitted on **field val** logits (quality-gate-passed images) by minimising NLL.
3. Answer threshold: smallest calibrated confidence with accuracy-when-answered >= **0.85** on field val
   (at least 30 answers), counting only images that pass the quality gate and the out-of-range check.
   High threshold: same with target **0.95**. Medium = answered but below High. No threshold reachable = never answers
   / never says High.
4. Test metrics, lab and field separately, with 95% bootstrap intervals (2,000 resamples of source photos /
   leaf groups): top-1, macro F1, per-class recall; ECE before and after T; coverage (answered / all test images),
   accuracy when answered, wrong-but-answered rate (answered and wrong / all), share and accuracy of High.
   Mode "no crop given" is primary; "farmer selected the correct crop" (crop-mismatch rejection on) is also reported.
5. Negative test set (no crop given): share of images that receive a diagnosis, overall and per kind.
6. CPU: median wall time per image for preprocess + one forward pass (logits + embedding) + Grad-CAM, on the
   development laptop (AMD Ryzen 5 8640HS, 15 GB RAM), all threads; 2-thread figure reported as well. Peak memory, parameters, file size.

<!-- RULE START -->
## Decision rule

Let B be a_baseline evaluated by the procedure above. Only b and c candidates can win.

A candidate X is **eligible** only if all hold:
- E1 License: the licenses of its start weights and of every training dataset allow our use (recorded in
  `selection_config.json`; unverified counts as not allowed).
- E2 Speed: median CPU time per image (step 6, all threads) is at most 3.0 seconds.
- E3 Negatives: X gives a diagnosis to no larger a share of the negative test set than B (point estimates).
- E4 Field: on the field test set, X's accuracy-when-answered is >= B's and X's coverage is >= B's (point
  estimates). If B answers no field test image, X's accuracy-when-answered must instead be >= 0.85.

An eligible X is **distinguishable** from B if its 95% interval for field coverage or for field
accuracy-when-answered lies entirely above B's interval for the same metric (non-overlapping). If an
eligible X's intervals overlap B's on both metrics, B is kept for that comparison, because it is the simpler choice
(no change).

If no candidate is eligible and distinguishable, **B stays**. Otherwise take the distinguishable candidate with the
highest field coverage; if a smaller candidate (fewer parameters) among the distinguishable ones has
intervals overlapping it on both field coverage and field accuracy-when-answered, take the smallest such
candidate instead. Lab metrics, calibration error and the zero-shot reference are reported but do not decide.
<!-- RULE END -->

## What is fixed in advance

Answer target 0.85 and High target 0.95 were proposed on 11 October 2026 and are stored in `selection_config.json`.
They may be changed by the project owner **before** the comparison is run; the fingerprint then changes and the
change is listed in the final report.
