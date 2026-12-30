# Plant-disease classifiers trained on a laptop

KNN, Random Forest, Logistic Regression and SVM trained to recognise 38 plant-disease classes from leaf photos,
on a normal laptop CPU (no GPU). Results: [`../results/classical/report.html`](../results/classical/report.html).

## Which file does what

| Step | File | Functionality |
|---|---|---|
| 1 | [`fetch_data.py`](fetch_data.py) | **Data collection**: downloads lab photos (PlantVillage) and field photos (PlantDoc), crops each leaf, removes training photos that duplicate test photos |
| 2 | [`train_classical.py`](train_classical.py) | **Training**: feature extraction, the 4 classifiers, cross-validation, testing, charts, saved models |
| 3 | [`build_report.py`](build_report.py) + [`report_template.html`](report_template.html) | **Report**: turns the results into the presentation page |
| 4 | [`predict_demo.py`](predict_demo.py) | **Live demo**: classifies one leaf photo with all 8 trained models |

## Inside `fetch_data.py` (data collection)

| Section | Functions | What it does |
|---|---|---|
| DOWNLOAD HELPERS | `get`, `api`, `download`, `crop_leaves` | Fetch from the Hugging Face dataset server, save files, cut each labelled leaf out of a field photo |
| DATA SOURCES | `lab_train`, `field_train`, `lab_test`, `field_test` | Build the four image sets: lab/field × train/test |
| LEAKAGE CHECK | `drop_leaks` | Perceptual hash of every photo (also flipped/rotated); drop training photos that match a test photo |

## Inside `train_classical.py` (training)

| Section | Functions | What it does |
|---|---|---|
| DATA LOADING | `load_manifest` | Read the image list and labels |
| FEATURE EXTRACTION | `handcrafted`, `_lbp_hist`, `CNNFeatures`, `extract` | Photo -> numbers. Handcrafted: colour histograms, colour mean/spread, texture (LBP), edges (67). CNN: MobileNetV2 pre-trained on ImageNet only (1,280) |
| CLASSIFIERS AND EVALUATION | `classifiers`, `evaluate`, `reference_model` | The 4 classifiers and the settings cross-validation chooses from; accuracy, macro F1, top-3, 95% intervals; the deployed model on the same test photos |
| CHARTS | `fig_comparison`, `fig_confusion`, `fig_learning_curve`, `fig_importance`, `fig_embedding` | PNG charts for slides |
| MAIN PIPELINE | `main` | Runs the 6 printed stages: data, features, training, reference, analyses, saving |

## Where the data and outputs go

| Folder | Contents |
|---|---|
| `../data/classical/images/` | Downloaded training photos (`pv_train` = lab, `pd_train` = field) |
| `../data/classical/crops/` | Field leaf crops (`pd_train`, `pd_test`) |
| `../data/classical/manifest.csv` | Every image with its label, lab/field and train/test |
| `../data/classical/models/` | The 8 trained models (`.joblib`) |
| `../results/classical/` | `results.json`, `training_log.txt`, PNG charts, `report.html` |

`../data/` is git-ignored; run step 1 to recreate it.

## Run it

In VS Code: **Terminal -> Run Task…** and pick a numbered task (they are defined in `disease-training.code-workspace`).
Or from `backend/`:

```bash
python ml_training/classical/fetch_data.py        # 1. ~8 min on a slow connection
python ml_training/classical/train_classical.py   # 2. ~9 min on CPU
python ml_training/classical/build_report.py      # 3. a second
python ml_training/classical/predict_demo.py ml_training/data/classical/crops/pd_test/1_0.jpg   # 4.
```
