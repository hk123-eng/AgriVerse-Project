# AgriVerse

[![CI](https://github.com/hk123-eng/AgriVerse-Project/actions/workflows/ci.yml/badge.svg)](https://github.com/hk123-eng/AgriVerse-Project/actions/workflows/ci.yml)

A mobile-first farming assistant: plant disease detection with treatment guidance, soil-report reading and
fertilizer planning, weather intelligence, crop planning, and small marketplace tools (equipment rental,
input order requests, storage tracking, market prices, government schemes, complaints to the district office).

Stack: **FastAPI + SQLAlchemy** backend, **vanilla HTML/CSS/JS** frontend (ES modules, no build step), served
by the backend on one origin.

> Honesty rule used throughout: every output carries a short badge saying what kind of answer it is ("Computer
> guess", "Rule-based", "Live data", "Reference data", "Estimate"). Nothing invents brand names or exact
> pesticide/fertilizer doses.
>
> Data abstraction: screens and API responses show results and what to do next, never how they are computed -
> no model names, training data, accuracy figures, formulas, thresholds or outside service names. Those are
> documented for developers in `docs/MODEL_CARD.md` and the code; `backend/tests/test_data_abstraction.py`
> sweeps every public endpoint and fails on a leak.

## Screenshots

| Home | The same screen in Telugu | Soil report result | Weather advice | What to grow |
|---|---|---|---|---|
| ![Home screen with five large buttons: plant check, soil, weather, what to grow and market prices](docs/screenshots/home.png) | ![Home screen in Telugu](docs/screenshots/telugu.png) | ![Soil result listing the nutrients the soil is low in](docs/screenshots/soil.png) | ![Weather result with watering and spraying advice](docs/screenshots/weather.png) | ![Three crop suggestions for the season](docs/screenshots/grow.png) |

The soil result uses a made-up sample report. The weather is a live forecast for Guntur from the day of the screenshot.

## How good is the plant check?

Very good on tidy lab photos, not yet good on real farm photos. When it gives an answer, it is right about 96% of the
time on lab photos and about 53% on field photos. It also declines to answer most field photos. The full results are in
the [model card](docs/MODEL_CARD.md).

---

## Using the app: five functions

The home screen has five large tiles and nothing else: **Check my plant**, **Soil and fertilizer**, **Weather**,
**What to grow**, **Market prices**. A fixed bottom bar on every screen has **Home**, **Help** and **More**; a
**Back** button in the header always returns to the previous step (each step is its own `#/page/step` route, so
the browser's back button does the same). Everything else - yield and profit, My records, My plant checks,
account, officer dashboard and the verified-farmer services from the access model - is under **More**, listed by
the visitor's access level.

| Function | Steps (one question per screen) | Answer |
|---|---|---|
| Check my plant | 1. take or choose a photo -> 2. which plant? ("Not sure" by default; growth stage and land under "More options", filled from the saved profile) -> 3. result | Verdict, "How sure we are: High / Medium / Low", first thing to do; confidence %, severity, "Where the problem is" (Grad-CAM image), Plant Health Score, all treatments, other possibilities and model limitations under "See more details". Inconclusive or rejected photos: a friendly sentence and at most three tips |
| Soil and fertilizer | 1. one big "Upload soil report" button (small "Enter values yourself" link) -> 2. check the values (pH, N, P, K first; the rest under "More values") -> 3. result, then the fertilizer plan for one crop on the same screen | What the soil is low in; fertilizer plan with the step for the current stage |
| Weather | Asked only if no place is known (last place used, active land, or account district) | The most important weather event of the next 7 days, watering advice and the next good spray day; forecast, alerts, disease risk and thresholds on tap |
| What to grow | Asks only what is unknown: water (skipped when the land is rainfed) and soil (skipped when the land has a soil type); season = current | At most 3 crops for the season; the soil-number model and the rotation helper (also at most 3) under "More ways to choose" |
| Market prices | Asked only the first time (the crop is remembered) | Price per quintal; the verdict itself says "reference price (MSP), not today's mandi price" unless live Agmarknet data is configured |

**Result card.** Every answer uses the same card: one-sentence verdict (with an icon and words, never colour
alone), one or two lines on what to do next, small tappable honesty badges (**Estimate**, **Rule-based**,
**Live data**, **Reference data**, **Computer guess**) that open a short explanation, one fixed safety line on
pesticide or fertilizer advice (a stronger home-garden line for home growers), and **See more details** holding
everything else.

**Guidance.** A skippable 3-card guide is shown once (again from More or Help). Help gives a short tip and an
example for the current screen. Errors are in plain words (no connection, too many tries, service down).
**Read aloud** uses the browser speech API and is shown only when the device has a voice for the selected
language. On the development machine (Windows, Edge and Chrome via Playwright) only English voices were
installed (`en-US`, `en-IN`), so the button appears in English only there; Hindi, Marathi, Telugu, Tamil,
Kannada, Bengali, Gujarati and Punjabi had no voice and the button stays hidden. Phones with those voices
installed will show it. Server-provided text (disease names, advice) is English, so a non-English voice reads
mixed text.

**Remembered answers** (on the device only): weather place, market crop and state, water and soil answers,
fertilizer crop, and the weather/humidity/rainfall numbers of the soil-number model.

**Readability.** Body text 18px, small print 16px (nothing smaller), tap targets at least 44px, WCAG AA text
contrast - checked automatically on the main screens by `tests_e2e/test_five_functions.py`.

## Access model: guest, registered user, verified farmer

Everyone uses the same engines (disease model, soil, weather, crop planning, prices). What changes is what is saved
and which farmer services open. On first visit the app shows three large choices with the language switcher on the
same screen: **I farm for a living**, **I grow plants at home**, **Just try it**.

| Who | How | Can use | Saved where |
|---|---|---|---|
| Guest | "Just try it", no account | Plant check, soil (manual entry or one-time report upload), weather by city, what to grow (recommend / rotation / season plan), market prices, yield & profit | Nothing on the server: photos and reports are read in memory and discarded, no scan or report records are written. Recent results are kept in the browser's localStorage only (shown on Home with a "Clear" button). |
| Registered home grower | Register as "home grower" | Everything a guest can, plus saved scan history, saved soil tests and saved places (`plot_type` field / garden / pot) whose location is used for weather | Server, owner-only |
| Registered farmer (not yet verified) | Register as "farmer" | Same as a home grower, plus sending a soil health card for verification | Server, owner-only |
| Verified farmer | A district officer approved the farmer's soil health card | Also crop cycles, government schemes, complaints, equipment rental, input orders and storage | Server, owner-only |
| Officer | Created on the server only (`python -m app.cli create-admin`) | Officer dashboard for **their own district**: complaints, farmer list, verification requests | - |

**What "verified" means:** a soil health card was submitted and reviewed by an agriculture officer of the farmer's
district. It is **not** proof of land ownership or identity. The app says this on the Account page, the locked
screens and the officer view.

**Verification flow:** Account -> Farmer verification -> upload the card (read with the existing soil-report
extraction) -> check/correct the values -> Send for review (status `pending`) -> an officer of the same district
opens the card, then approves (`verified`) or rejects with a required note (`rejected`; the farmer can send again).
Officers of other districts cannot see or decide the request.

**Backend enforcement.** Every `/api/v1` endpoint declares exactly one access dependency from `app/security.py`, and
`tests/test_access_levels.py` fails if an endpoint has none, has two, or changes level:

| Dependency | Endpoints |
|---|---|
| `allow_guest` / `allow_guest_upload` | `/auth/register`, `/auth/login`, `/disease/info`, `/disease/detect`, `/soil/extract`, `/soil/analyze`, `/fertilizer/*`, `/weather/report`, `/crop/*`, `/market/*`, `/expense/estimate` |
| `require_registered` | `/auth/me`, `/farmer/land/*`, `/disease/scans*`, `/soil/reports`, `/farm-context/*`, `/verification/me`, `/verification/submit` |
| `require_verified_farmer` | `/cropcycle/*`, `/complaints/` and `/complaints/my`, `/equipment*`, `/inputs/*` (catalogue included), `/storage/*` |
| `require_officer` | `/farmer/all`, `/complaints/admin/*`, `/verification/admin/*` (all limited to the officer's own district) |

Ownership checks are unchanged (other users' lands, scans, cycles, lots and orders return 404). Government schemes
are a static list in the frontend (`js/schemes-data.js`), so that page is locked in the UI only - there is no
server data to protect.

**Guest rate limiting.** Requests without a token are counted per client IP: `GUEST_RATE_LIMIT_PER_MINUTE`
(default 60, all guest-allowed endpoints, including login attempts) and `GUEST_UPLOAD_LIMIT_PER_HOUR` (default 30,
leaf photos and soil reports). `0` disables a limit. Over the limit the API answers `429` with `Retry-After`.
The counters live in memory in one server process (they reset on restart and are not shared between workers), and
the IP is the direct peer address - behind a reverse proxy every guest would share the proxy's address, so put the
limit in the proxy instead or add trusted-proxy handling first.

**Registering after using the app as a guest** is possible at any time (Home -> Log in or register, or the locked
screens). Device history is **not** imported into the new account: those results were computed for a photo or
values that were never stored, and the server cannot confirm a result sent back by the browser, so importing them
would put unverifiable records into the scan history. They stay visible on the device until cleared.

**Home growers.** Places can be a field, garden or pots. The plant check shows that the disease model does not cover
lawn grass (or any plant outside its supported list) next to the supported-crops note, and treatment advice lists
organic and garden practices before chemical options, with a stronger home safety note. Units are unchanged (acres).

### Upgrading an existing database

Columns were added (`farmers.account_type`, `farmers.verification_status`, `lands.plot_type`) and one table
(`verification_requests`). The server refuses to start on an old database and prints the fix:

```bash
cd backend
../.venv/Scripts/python -m app.migrate --check   # list what is missing (exit code 1 if anything is)
../.venv/Scripts/python -m app.migrate           # copies backend.db to backend.db.bak-<time>, then adds the columns
```

Existing rows keep their data. Existing users become `account_type=farmer`, `verification_status=unverified`, so
existing farmers must send their soil health card once before the verified-only features open again. Existing lands
become `plot_type=field`. Alternative (loses all data): delete `backend/backend.db` and restart.

## 1. Setup

Requirements: **Python 3.11** (torch 2.4.1 has no Python 3.13 wheels), internet access on first run
(the disease model, ~9 MB, is downloaded once from Hugging Face and cached).

```bash
# from the repository root
py -3.11 -m venv .venv                      # Windows (macOS/Linux: python3.11 -m venv .venv)
.venv/Scripts/python -m pip install -r backend/requirements-dev.txt
cp .env.example backend/.env                # then edit values if needed
```

Windows note: the repository path plus the virtual environment must stay under the 260-character path
limit (transformers has deep file paths). Put the venv at the repo root as `.venv`, keep the repo in a short
folder, or enable Windows long paths.

## 2. Run

```bash
cd backend
../.venv/Scripts/python -m app.seed_demo          # optional: demo farmer + district officer (APP_ENV=dev only)
../.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000 - the backend serves the frontend. API docs: http://127.0.0.1:8000/docs.
(If you open `frontend/` with a separate static server on port 5500/5173/3000/8080 the app calls the API on :8000.)

**Officer (admin) accounts** are created only on the server - there is no admin sign-up and no shared password:

```bash
cd backend
../.venv/Scripts/python -m app.cli create-admin --username officer_pune --name "Pune Agriculture Officer" --phone 9000000001 --district Pune
```

The password is read from `ADMIN_PASSWORD` or prompted. An officer sees only their own district.

### Deploying with Docker (Hugging Face Spaces)

The `Dockerfile` builds a CPU-only image that serves the app on port 7860 with `APP_ENV=prod`. To run it on a free
Hugging Face Space:

1. Create a Space on huggingface.co with **SDK: Docker**.
2. In the Space's *Settings -> Variables and secrets*, add the secret `JWT_SECRET` (32+ random characters:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Optional: `OFFICER_PASSWORD` creates a district
   officer account at start-up (`OFFICER_USERNAME`, `OFFICER_DISTRICT`, `OFFICER_STATE` default to `officer_pune`, Pune,
   Maharashtra).
3. From the repository root run `sh tools/deploy_hf_space.sh <hf-username>/<space-name>` and sign in with a Hugging
   Face access token that has write permission.

The free Space's disk is not persistent: accounts and saved records are reset when the Space restarts or rebuilds.

## 3. Environment variables

See [.env.example](.env.example). Key ones:

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `dev` | Anything other than `dev`/`test` requires `JWT_SECRET`; the app refuses to start otherwise |
| `JWT_SECRET` | dev-only value in dev | >= 32 random characters in production |
| `CORS_ORIGINS` | localhost origins | Explicit allow-list, never `*` |
| `DATABASE_URL` | `sqlite:///backend/backend.db` | Postgres URL also works. After upgrading, run `python -m app.migrate` (see Access model) |
| `UPLOAD_DIR` | `backend/uploads` | Leaf photos and soil reports (gitignored, served only to their owner) |
| `PLANT_DISEASE_MODEL` | `linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification` | Hugging Face classifier |
| `DATA_GOV_API_KEY` | empty | Enables live Agmarknet mandi prices; without it the market page shows labeled reference data |
| `OFFLINE_MODE` | `0` | `1` disables Open-Meteo / data.gov.in calls (used by tests) |
| `GUEST_RATE_LIMIT_PER_MINUTE` | `60` | Per-IP limit for requests without an account (all guest endpoints, login included); `0` = off |
| `GUEST_UPLOAD_LIMIT_PER_HOUR` | `30` | Per-IP limit for guest photo / soil-report uploads; `0` = off |

## 4. Tests

GitHub Actions runs these on every push to `main` and every pull request (`.github/workflows/ci.yml`). The one
browser test that needs the downloaded disease model is skipped there.

```bash
cd backend
../.venv/Scripts/python -m pytest                    # 135 API/unit tests (model stubbed where needed, offline)
../.venv/Scripts/python -m pytest tests_e2e          # 24 Playwright browser tests (uses installed Edge/Chrome)
python ../tools/check_dom_ids.py ../frontend         # IDs used by the JS, label for= and aria-* references exist; no duplicate IDs
python ../tools/check_emoji.py ..                    # no emoji / variation selectors / emoji ZWJ sequences
python ../tools/i18n_keys.py ../frontend             # every UI key has English; every new string exists in all 9 languages (needs node)
```

Model evaluation and training (need internet the first time):

```bash
../.venv/Scripts/python ml_training/evaluate_disease_model.py   # writes ml_training/results/disease_eval.json
../.venv/Scripts/python ml_training/build_ood_reference.py      # writes app/ml/artifacts/ood_reference.{npz,json}
../.venv/Scripts/python ml_training/train_crop_model.py         # writes app/ml/artifacts/crop_model*.{joblib,json}
```

## 5. Architecture

```
frontend/
  index.html            markup for every screen (no screen is generated without its markup)
  styles.css            light theme: white, green brand, red for danger, grays; WCAG AA; mobile-first
  js/app.js             hash router (#/page/step), Back/Help/More, first-time guide, session restore
  js/i18n.js            t() lookup with {placeholders}; translations.js + translations-simple.js
  js/api.js             fetch wrapper: base URL, bearer token, response.ok + readable errors everywhere
  js/state.js           persisted session (token restored and verified with /auth/me on reload)
  js/ui.js              escaping, badges (icon + text, never color alone), form validation
  js/pages/*.js         one module per screen (records.js = My records; home.js = the five tiles)
  vendor/lucide.min.js  icons (lucide 0.469.0, ISC licence)
backend/app/
  main.py config.py database.py models.py security.py cli.py seed_demo.py migrate.py
  routers/   auth farmer cropcycle disease soil fertilizer weather crop expense market marketplace complaints farm_context verification
  services/  soil soil_extract weather crop_planning plant_health uploads
  ml/        disease_model.py (quality gate, classifier, Grad-CAM, affected area), model_labels.json, artifacts/
  data/      treatments, fertilizer_rules, crop_knowledge, crop_calendar, rotation, market_data, inputs_catalog
backend/ml_training/   train_crop_model.py, evaluate_disease_model.py, results/
docs/MODEL_CARD.md     disease model card with measured metrics
```

**Shared Farm Context** - `GET /api/v1/farm-context/{landId}` assembles, for one of the farmer's lands, the
profile, location, active crop cycles and estimated growth stage, latest soil test with deficiencies, and plant
scan history. Modules read each other's data through it (e.g. the Plant Health Score uses the land's latest
soil test and its weather).

### Module summary

| Module | How it works | Basis label shown |
|---|---|---|
| Disease detection | Quality gate -> MobileNetV2 (PlantVillage) -> out-of-distribution check -> confidence tiers -> Grad-CAM -> colour-based affected area -> severity/health formulas -> treatment table | trained model + documented formulas |
| Treatment advice | One entry per model label: pathogen, control type, active-ingredient class, organic, cultural, prevention, safety; no brands/doses | reference table |
| Plant Health Score | Weighted mean of leaf photo, growth stage, soil test and weather risk; missing parts excluded and shown | documented formula |
| Soil report reading | PDF text (pypdf) or OCR (RapidOCR), rule-based label matching, unit conversion; farmer confirms/edits | extraction, marked uncertain for OCR |
| Fertilizer plan | Soil Health Card ratings, crop nutrient ranges +/-25%, split schedule by stage, micronutrient categories | rule-based |
| Weather | Open-Meteo forecast; IMD rain/heat/cold thresholds, spray windows, disease-risk rules, FAO-56 irrigation balance | live data + rule-based |
| Crop recommendation | Random Forest on the public Crop Recommendation Dataset + rule-based season/water filters, out-of-range warning | trained model (metrics shown) |
| Rotation / season plan | Documented knowledge table (families, legumes, break crops, common sequences) | rule-based |
| Yield & profit | Yield range x MSP (or illustrative range) - your costs | reference data, ranges |
| Market prices | Agmarknet via data.gov.in when `DATA_GOV_API_KEY` is set, otherwise MSP reference | live / "NOT current mandi prices" |
| Equipment, inputs, storage | Real DB models + endpoints; inputs catalogue is labeled sample data, orders take no payment | - |

## 6. Known limitations

- The disease model was trained on lab photos: measured 96% accuracy on lab photos but only ~53% on the field
  photos it answers (71% of field photos end as inconclusive) - see [docs/MODEL_CARD.md](docs/MODEL_CARD.md). It covers 14 crops only (no rice, wheat, cotton...). The app answers
  "inconclusive" below 60% confidence, for unsupported crops and when the photo does not match the chosen crop.
- Affected-area % is a colour heuristic, not lesion segmentation; it misses lesions that stay green (e.g. apple
  scab), which is why a detected disease's leaf score is capped at 70.
- The crop-recommendation dataset is small and its N-P-K units are undocumented; Soil Health Card kg/ha values
  are outside its range and are flagged. Its high test accuracy does not mean field accuracy.
- Fertilizer, rotation, yield, storage shelf-life and weather-risk rules are reference heuristics, not validated
  agronomic models. Always confirm with the local Krishi Vigyan Kendra.
- Soil-report OCR is tested on generated reports only; real scanned cards vary - the farmer must check values.
- Live mandi prices need a data.gov.in key (not verified without one).
- Government scheme information was last reviewed in January 2025 and is not updated automatically.
- SQLite with `create_all` plus one small additive migration script (`app/migrate.py`), not a migration framework.
  No password reset, tokens stored in localStorage.
- Rate limiting covers requests without an account only, in memory, per process, by direct peer IP (see Access model).
- Verification is a review of a submitted soil health card by a district officer - not proof of land ownership or identity.
- Entry-screen labels are translated into the 9 languages but were written for this release and still need review by
  native speakers; the longer hint texts are English only.
- Translations: every string added for the simplified app (213) exists in all 9 languages, written for this release
  and not yet reviewed by native speakers. Older strings (account, officer and service pages) are still partly
  English in mr, te, ta, kn, bn, gu, pa (`tools/i18n_keys.py` lists them). Text that comes from the server - disease
  names, treatment and weather advice, alert titles - is English in every language.
- The simplified flow was checked by automated tests only; it has not been tried with farmers or home growers yet.
