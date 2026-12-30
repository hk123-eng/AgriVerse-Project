# Running the disease-model benchmark and training on Google Colab

What runs where:

| Step | Where | Why |
|---|---|---|
| Build + freeze the benchmark, export predictions, train candidates | Colab (GPU) | 2.2 GB PlantVillage download, GPU training |
| CPU latency (`bench_latency.py`) | your laptop | the 3-second rule is about a normal laptop CPU |
| Metrics + decision (`evaluate_candidates.py`) | your laptop | reads only the small prediction files, so every candidate is scored by the same code |

**No accounts or tokens are needed.** Every dataset used is public on Hugging Face. If downloads are throttled,
add a free Hugging Face read token in Colab (key icon -> `HF_TOKEN`). FieldPlant is optional and needs a
Roboflow account (see the end); its license from the authors is unverified, so it is left out by default.

Times below are rough estimates for a free T4 runtime. They were **not measured**: this project had no GPU and
too little bandwidth to run them.

## 0. Prepare (on your laptop, once)

```bash
cd backend
python ml_training/make_colab_bundle.py
```

This writes `backend/colab_bundle.zip` (about 0.2 MB of code, no `.env`, database or uploads). Upload it to
Google Drive under `MyDrive/agriverse/`. If you have your own phone photos, put them in
`MyDrive/agriverse/phone_photos/<label>/` with one folder per label name from
`backend/app/ml/model_labels.json` (for example `Tomato with Early Blight`), plus `negative/` for non-plant photos.

## 1. Session setup (run at the start of every Colab session)

Runtime -> Change runtime type -> **T4 GPU**. Then, in a code cell:

```python
from google.colab import drive; drive.mount('/content/drive')
!rm -rf /content/work && mkdir -p /content/work && cd /content/work && unzip -q /content/drive/MyDrive/agriverse/colab_bundle.zip
%cd /content/work/backend
!pip -q install timm==1.0.15 grad-cam==1.5.4 datasets==3.6.0 safetensors
```

(Leave `APP_ENV` unset. The scripts only import the quality gate and treatment table, and any other value makes
the app config demand a production JWT secret.)

## 2. Build and freeze the benchmark (once, ~45-90 min)

```python
!python ml_training/benchmark/build_benchmark.py --out /content/bench --workers 2
# with your phone photos:   ... --extra-dir "/content/drive/MyDrive/agriverse/phone_photos"
!cd /content && tar -cf /content/drive/MyDrive/agriverse/bench.tar bench
```

Read the printed summary. **Stop and send it to me** if any of these is not 0: `groups_in_more_than_one_split`,
`identical_files_in_more_than_one_split`, `leaf_ids_in_more_than_one_split`, `duplicate_pairs_by_merge_rule`.
Never rebuild the benchmark after step 3 has started: it is frozen from here on.

In later sessions, restore it instead of rebuilding:

```python
!cd /content && tar -xf /content/drive/MyDrive/agriverse/bench.tar
```

## 3. Baseline and zero-shot reference predictions (~10 min)

```python
!python ml_training/selection/export_predictions.py --data-root /content/bench --name a_baseline \
    --candidate hf:linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification
!python ml_training/selection/export_predictions.py --data-root /content/bench --name d_clip \
    --candidate clip:openai/clip-vit-base-patch32
!mkdir -p /content/drive/MyDrive/agriverse/predictions && cp /content/bench/predictions/*.npz /content/drive/MyDrive/agriverse/predictions/
```

## 4. Train and export each candidate (one cell per model)

The same recipe is used for every model, and only the train split is read. Each cell saves the checkpoint and the predictions to Drive,
so a disconnected session loses at most one model. Rough times: MobileNetV2 / EfficientNet-B0 20-30 min,
ConvNeXt-Tiny / DeiT-Small 40-70 min.

```python
def run(model, name):
    !python ml_training/selection/train_disease_model.py --data-root /content/bench --model {model} --name {name}
    !python ml_training/selection/export_predictions.py --data-root /content/bench --name {name} --candidate timm:/content/bench/checkpoints/{name}
    !mkdir -p /content/drive/MyDrive/agriverse/checkpoints && cp -r /content/bench/checkpoints/{name} /content/drive/MyDrive/agriverse/checkpoints/
    !cp /content/bench/predictions/{name}.npz /content/drive/MyDrive/agriverse/predictions/

run("mobilenetv2_100.ra_in1k", "b_mobilenetv2")
```
```python
run("efficientnet_b0.ra_in1k", "c_efficientnet_b0")
```
```python
run("convnext_tiny.fb_in1k", "c_convnext_tiny")
```
```python
run("deit_small_patch16_224.fb_in1k", "c_deit_small")
```

If the T4 runs out of memory, add `--batch 32` to the training command. Do not change any other setting for only some
models: every candidate must use the same recipe.

## 5. What to bring back

```python
!cd /content/bench && zip -q -r /content/drive/MyDrive/agriverse/bring_back.zip manifest.csv.gz sizes.json \
    leakage_report.json leakage_*.jpg label_check_field_test.* predictions checkpoints/*/config.json checkpoints/*/history.json
```

Download from Drive:

1. `agriverse/bring_back.zip` (about 50-300 MB). Unzip it into `backend/ml_training/bench/`, which is git-ignored.
2. `agriverse/checkpoints/` (the `model.safetensors` files: about 9, 16, 111 and 87 MB). Only the winner is needed in
   the end; put it in `backend/ml_training/bench/checkpoints/<name>/`.
3. The printed output of steps 2 and 4: copy it into a text file, or keep the notebook.

Also fill in the `label_ok` column of `label_check_field_test.csv` using `label_check_field_test.jpg` if you can.
It is a random 5% sample of the field test set.

## 6. On your laptop: latency and the decision

```bash
cd backend
python ml_training/selection/bench_latency.py
python ml_training/selection/evaluate_candidates.py --data-root ml_training/bench
```

The second command refuses to run if the decision rule in `docs/DISEASE_MODEL_SELECTION.md` was edited after it
was registered.

## Optional: FieldPlant

Only if you confirm that FieldPlant's license allows our use. Create a free Roboflow account, open the FieldPlant project on Roboflow
Universe, choose Download -> format **COCO** -> "show download code", and run that code in Colab. Then fill in the
FieldPlant rows of `ml_training/benchmark/label_mapping.csv`: the builder prints the category names it could
not map. Finally run step 2 with `--fieldplant-coco <download folder>`. This has to happen **before** step 3,
because the benchmark is frozen after that.
