# Model card - AgriVerse plant disease pipeline

## Summary

| | |
|---|---|
| Classifier | [`linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification`](https://huggingface.co/linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification) (MobileNetV2, 38 classes, pretrained third-party model, not trained by this project) |
| Training data (per model author) | "New Plant Diseases Dataset" - an augmented copy of PlantVillage: lab photos of one detached leaf on a plain background. Author-reported accuracy 95.4% (not independently verifiable). |
| Crops covered | Apple, Bell pepper, Blueberry, Cherry, Citrus, Grape, Maize, Peach, Potato, Raspberry, Soybean, Squash, Strawberry, Tomato. Blueberry, Raspberry and Soybean have **healthy classes only**. No rice, wheat, cotton, pulses, sugarcane or onion. |
| Pipeline around it | quality gate -> classifier -> out-of-distribution (OOD) check -> confidence tiers -> Grad-CAM -> colour-based affected area -> severity / health formulas -> treatment table |
| Intended use | A first hint for a farmer about a leaf problem on a covered crop, always followed by confirmation with the local Krishi Vigyan Kendra / agriculture officer. Not a diagnosis. |

## Evaluation (measured, 9 October 2026)

Command: `python ml_training/evaluate_disease_model.py --per-class 20` (full output in
`backend/ml_training/results/disease_eval.json`). "Answered" = passed the quality gate, passed the OOD check
and had confidence >= 0.60; everything else is shown to the user as **inconclusive** with retake guidance.

| Test set | Images | Pass quality gate | Top-1 | Top-3 | Answered | Accuracy when answered | Wrong answers when answered |
|---|---|---|---|---|---|---|---|
| PlantVillage test split, 20/class (lab photos) | 760 | 95.5% | 94.9% | 99.4% | 95.9% | **96.4%** | 3.6% |
| PlantDoc test split, leaf crops (real field photos) | 451 | 77.8% | 33.9% | 59.3% | 29.3% | **53.4%** | 46.6% |

Caveats:
- The PlantVillage numbers are optimistic: the model was trained on (augmented) PlantVillage, and the
  "test" split used here may overlap with its training images. Treat ~95% as an upper bound.
- PlantDoc is the realistic case. **On field photos the model is unreliable**: even among the answers it gives,
  almost half are wrong. Some classes are never recognised in the field (e.g. Healthy Tomato 0/19, Tomato
  Bacterial Spot 0/11, Grape Black Rot 0/8, Potato Late Blight 1/7).
- Healthy-vs-diseased (ignoring which disease) is better: 99.3% lab, 85.5% field.

### Quality gate and OOD check on bad inputs

| Input | Images | Rejected by quality gate | Rejected as unfamiliar (OOD) | Given a diagnosis |
|---|---|---|---|---|
| Blurred PlantVillage leaves (Gaussian radius 6) | 30 | 30 | - | 0 |
| Darkened PlantVillage leaves (12% brightness) | 30 | 30 | - | 0 |
| Random noise | 30 | 30 | - | 0 |
| Non-plant photo crops (building, trees, sky) | 30 | 7 | 23 | 0 |
| Flower photo crops (plant, but not a crop leaf) | 21 | 0 | 21 | 0 |

Before the OOD check was added, 14 of the 30 non-plant crops received a confident diagnosis, and 26 genuine
PlantVillage photos were wrongly rejected as "noise". Both were fixed using these measurements (noise
threshold relaxed from 0.60 to 0.25, OOD check added).

### Quality gate rules (`backend/app/ml/disease_model.py`)

| Check | Rule |
|---|---|
| Resolution | shorter side >= 128 px |
| Exposure | mean grey 40-235 |
| Contrast | grey std >= 18 |
| Noise | adjacent-pixel correlation >= 0.25 (random noise ~0; real photos >= 0.49 at the 1st percentile) |
| Blur | Laplacian variance >= 60 at 512 px |
| Leaf content | largest leaf-coloured region >= 8% of image and green tissue >= 3% |

### OOD check (`backend/ml_training/build_ood_reference.py`)

Cosine similarity between the image's MobileNetV2 embedding and the 38 class centroids, built from 565
PlantVillage images that are **not** in the evaluation sample. Threshold 0.713 = 1st percentile on 185 further
held-out PlantVillage images, so about 1% of genuine lab photos are turned away as "unfamiliar".

## Derived outputs (heuristics, labeled as such in the API and UI)

- **Affected area %**: share of the leaf region that is not healthy green (OpenCV HSV thresholds). It is not
  lesion segmentation and misses lesions that stay green (e.g. apple scab scored 1.9% on a clearly scabbed leaf).
- **Severity**: `affected% x (0.5 + 0.5 x confidence)`; < 10 Mild, 10-30 Moderate, > 30 Severe.
- **Leaf health score**: healthy `100 - 0.5 x affected%` (min 70); diseased `100 - affected% - 30 x (1 - confidence)`,
  capped at 70 so that a detected disease is never reported as "good".
- **Plant Health Score**: weighted mean of leaf score (0.50), growth-stage-adjusted score (0.15), soil test
  (0.20) and weather disease risk (0.15); missing components are excluded and shown as such.
- **Grad-CAM**: computed from the real model's last 1x1 convolution. It shows what drove the prediction,
  not the outline of the disease.

## Limitations and what would improve it

1. Lab-to-field gap (see PlantDoc results). The next step is fine-tuning on field images, for example the
   PlantDoc train split (2,342 images) plus locally collected photos of Indian crops, and evaluating on held-out
   field photos. This was **not** done in this iteration: it needs a GPU and a larger, licensed field dataset,
   and the slow network here made even the 900 MB PlantDoc download impractical.
2. Crop coverage misses most Indian staple crops. Selecting an uncovered crop returns "inconclusive".
3. Insects other than spider mites, nutrient deficiencies, herbicide damage and abiotic stress are not classes:
   the model maps them to the nearest known class - the confidence and OOD checks reduce but do not remove this.
4. Treatment guidance is a reference table of control types and active-ingredient classes (no brands, no
   doses); registration of products differs by country and crop.
