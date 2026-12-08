# DataPilot — AI-Assisted Questionless Dataset Discovery

> **"You don't have to know what to ask. DataPilot investigates the dataset and surfaces what is worth noticing."**

DataPilot is an analytical platform designed to solve the **cold-start problem of dataset exploration**. In traditional data workflows or generic "chat-with-CSV" tools, the user is required to already know what hypotheses to test or what queries to formulate.

DataPilot flips this dynamic: upload a file and DataPilot finds the interesting patterns automatically — no questions needed. Its deterministic Python engine deduplicates redundant columns, skips ID keys, scans across nine statistical categories with multiple-testing safeguards, and pairs verified mathematical evidence with cautious AI explanations.

---

## Why DataPilot Is Different

| Capability | Generic "Chat with CSV" Tools | DataPilot |
|---|---|---|
| **Cold-start workflow** | Blank chat box — you must know what to ask | Autonomous 9-sweep scan surfaces what matters first |
| **Statistical math** | LLM writes ad-hoc code or guesses numbers | 100% computed in Python (`pandas`/`numpy`) with Fisher $z$ & BH FDR |
| **Hallucination control** | Unconstrained LLM narrative | Strict Candidate-ID validation + deterministic back-fill |
| **Trust & auditability** | Single opaque paragraph | Side-by-side **Interpreted by AI** vs. **Calculated by DataPilot**, `rank_reason`, and raw JSON |
| **Actionability** | Static summary | Interactive **Investigate this finding** multi-turn agent, **Useful / Not useful** ranking bias, `.md` & **Print / PDF** export |

---

## Architecture & Workflow

```mermaid
flowchart TD
    A["CSV / Excel Upload (<= 50 MB)"] --> B["Ingestion, Size Guard & Disk-Backed Store"]
    B --> C["Pre-Sweep Filtering: Exact Duplicate Removal & ID Exclusion"]
    C --> D["Feature Classification (Numeric, Categorical, Temporal)"]

    subgraph Engine["Deterministic Discovery Engine (Python / Pandas / NumPy)"]
        D --> E1["Pairwise Correlations\n(Pearson r, Fisher z p-values, Benjamini-Hochberg FDR)"]
        D --> E2["Subgroup Divergence\n(Group deviations >= 20% vs population mean)"]
        D --> E3["Category x Numeric Outcome Spread\n(Relative spread >= 0.8 sigma)"]
        D --> E4["Temporal Cycle Analysis\n(Hour, Day of Week, Month peak/trough >= 25% spread)"]
        D --> E5["Trend & Change-Point Detection\n(Chronological slopes and supported level shifts)"]
        D --> E6["Factor Interactions\n(Non-additive cell residual variance >= 0.45 sigma)"]
        D --> E7["Data Quality & Anomaly Screening\n(Missingness, constants, duplicates, mixed types, 3x IQR outliers)"]
        D --> E8["Outlier Drivers\n(Features distinguishing extreme from typical records)"]
        D --> E9["Single-Feature Predictive Signals\n(Bivariate signal checks, not a trained model)"]
    end

    E1 & E2 & E3 & E4 & E5 & E6 & E7 & E8 & E9 --> F["Top-1 Diversity Guarantee + Cross-Type Score Normalization (0.85 raw + 0.15 z)"]
    F --> G["Ranked Candidate Pool (up to 25) + rank_reason"]

    subgraph Reasoning["AI Reasoning & Synthesis Layer (Google Gemini / Gemma)"]
        G --> H["Candidate-ID Validation, Diversity Selection & Writing"]
        H -. "Deterministic back-fill on shortfall/failure" .-> I["Zero-Shrinkage Fallback Engine"]
    end

    H & I --> J["Discovery Report UI & Markdown Export"]
```

---

## Core Capabilities

### 1. Questionless Statistical Discovery
DataPilot runs nine autonomous analytical sweeps:
- **Numerical Relationships (`correlation`)**: Computes pairwise Pearson coefficients, exact Fisher $z$-transform two-tailed $p$-values, and **Benjamini–Hochberg FDR adjustment** (`p_value_adjusted`) on wide tables ($\ge 10$ pairs) to curb false discoveries while preserving strong signals.
- **Group Differences (`group_difference`)**: Identifies categorical segments whose outcome metric deviates by $\ge 20\%$ from the population mean while enforcing minimum group size thresholds.
- **Category $\times$ Numeric Divergence (`category_numeric`)**: Measures total metric spread across multi-class factors relative to population standard deviation ($\sigma$).
- **Temporal Patterns (`time_pattern`)**: Extracts cyclical rhythms across hours of the day, days of the week, and months, identifying peak and trough intervals.
- **Factor Interactions (`interaction`)**: Detects two-way factor pairs exhibiting non-additive combined influences on numerical outcomes using cell-residual variance.
- **Data Quality & Anomalies (`data_quality`)**: Audits high ($\ge 25\%$) and moderate ($10\%$–$25\%$) missingness, constant columns carrying zero variance, exact and near-duplicate numeric columns ($|r| \ge 0.999$ with $< 2\%$ mean relative difference or identical after rounding), mixed-type string columns ($60\%$–$99.9\%$ numeric with text tokens), and extreme statistical outliers ($> 3\times$ IQR). Exact duplicate copies are reported once and excluded from all downstream statistical sweeps, and ID-like columns (`id`, `*_id`, `*uuid`, etc.) are filtered before sweeps.
- **Trend & Regime-Shift Detection (`trend_change`)**: Detects sustained chronological increases or decreases and statistically supported level shifts in numeric series, with multiple-testing adjustment.
- **Outlier Drivers (`outlier_drivers`)**: Compares records beyond $3\times$ IQR fences with typical records to identify categorical concentration or numeric separation associated with extremes.
- **Single-Feature Predictive Signals (`predictive_signal`)**: Measures the bivariate explanatory or classification signal of one feature at a time. This is a screening signal, not a trained or validated prediction model.

### 2. Core Trust Architecture: Separation of Evidence and Interpretation
A foundational design principle of DataPilot is that **the AI does not calculate the numbers, and the Python engine does not write the story**:
- **Calculated by DataPilot**: All numerical evidence (sample sizes, coefficients, percentages, means, medians, bounds, `p_value`, `p_value_adjusted`) is computed deterministically in Python using Pandas and NumPy.
- **Interpreted by AI**: The LLM reasoning layer rewrites titles, plain-language explanations, and analytical cautions without modifying statistics or claiming causation.
- **Candidate-ID Validation & Back-fill**: Every LLM output ID is validated against the deterministic candidate map. Hallucinated IDs are discarded, and any shortfall below `max_findings` is deterministically back-filled.
- **Ranking Explainability (`rank_reason`)**: Every finding carries why it ranked where it did (top-1 category diversity promotion, cross-type normalized score, or deterministic back-fill).

### 3. Editorial Analytical UI (`frontend/`)
- Built with **React 19**, **TypeScript**, **Vite 8**, and **Tailwind CSS**.
- **Precision Editorial Instrument** visual system: warm paper canvas (`#f6f4ef`), crisp white sheets (`#ffffff`), `#e2ddd3` hairline rules, signal cobalt (`#0b5fff`), teal (`#0f766e`), and amber (`#b45309`) accents, paired with `Space Grotesk`, `Plus Jakarta Sans`, and `JetBrains Mono` (`tabular-nums`).
- **3-step Workflow Header** (`01 Upload › 02 Inspect › 03 Discover`), 2-column CSV/Excel dropzone with 1-click **"Load sample dataset"**, hairline dataset overview with **Inspect schema** & **Preview rows** drawers, segmented depth selector (`5, 8, 10, 12, 15`, defaulting to `8`), real-time SSE discovery progress (`stage` + immediate `partial` findings + `"Using cached results"` badge), executive summary block, inline report depth re-run, **Export `.md`**, and **Print / PDF** report export.
- **Two-column Trust Split & Interactive Follow-Up** inside each `DiscoveryCard`: **Interpreted by AI** (+ Analytical Caution) side-by-side with **Calculated by DataPilot**, deterministic SVG charts (`scatter`, `bar`, `line`), **Useful / Not useful** feedback buttons (persisted locally + synced to backend to bias future ranking), an expandable Technical Evidence / Raw JSON drawer, and a multi-turn **Investigate this finding** agent panel.

### 4. Privacy & Persistence
- **Disk-backed `DatasetStore`**: Uploaded datasets are cached in memory and persisted as `{uuid}.meta.json` + `{uuid}.pkl` under `DATASET_STORAGE_DIR` (`backend/.data/datasets`) with strict UUID validation so uploads survive process restarts (`uvicorn --reload` or mounted disks).
- **Private Session Scope**: Public dataset listing (`GET /api/v1/datasets`) and cross-user deletion (`DELETE /api/v1/datasets/{dataset_id}`) endpoints are disabled so visitors on a public deployment cannot enumerate or delete other users' uploads.

---

## Benchmark & CI Quality Gate

DataPilot includes both the primary planted-signal benchmark under `sample_data/` (`generate_demo_data.py`, `ground_truth.json`, `restaurant_sales.csv`, `score_discovery.py` — 6,000 rows, 10 planted signals `P1`–`P6`, `Q1`–`Q4`, and 3 pure-noise decoy columns) and a dedicated new-sweeps benchmark (`new_sweeps_benchmark.csv`, `ground_truth_new_sweeps.json` — planted `trend_change`, `outlier_drivers`, and `predictive_signal` signals with noise decoys):

| Seed | `max_findings=15` Recall | `max_findings=8` Recall | `max_findings=5` Recall | False Positives (Decoys) |
|---|---:|---:|---:|---:|
| Seed 42 (`restaurant_sales.csv`) | **10 / 10 (100%)** | **7 / 10 (70%)** | **5 / 10 (50% max)** | **0 (0%)** |
| Holdout Seed 7 | **10 / 10 (100%)** | **8 / 10 (80%)** | **5 / 10 (50% max)** | **0 (0%)** |
| New-Sweeps Suite (Seed 42 & Seed 7 @ 8) | — | **3 / 3 (100%)** | — | **0 (0%)** |

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the full `pytest` suite, enforces `fp == 0` and `100%` planted recall across Seed 42, Holdout Seed 7, and the new-sweeps benchmark, and verifies frontend `oxlint` + `vite build`.

---

## Project Structure

```
data-pilot/
├── .github/workflows/ci.yml     # Automated pytest, benchmark gate, and frontend CI
├── backend/
│   ├── app/
│   │   ├── api/v1/
│   │   │   ├── analysis.py      # Discovery, profiling, tools, and agent endpoints
│   │   │   └── upload.py        # CSV/Excel upload (50 MB limit) & metadata lookup
│   │   ├── models/schemas.py    # Pydantic models (incl. rank_reason)
│   │   ├── services/
│   │   │   ├── discovery_engine.py # 9 sweeps, BH FDR, normalization, LLM synthesis
│   │   │   ├── ai_agent.py      # Agent orchestration & multi-turn execution
│   │   │   ├── dataset_store.py # Disk-backed dataset store with in-memory cache
│   │   │   ├── feedback_store.py # Persistent Useful/Not useful finding feedback store
│   │   │   └── providers/       # Gemini and OpenAI-compatible Gemma providers
│   │   ├── tools/               # Modular analytical tools
│   │   ├── config.py            # Pydantic Settings & environment variables
│   │   └── main.py              # FastAPI app initialization & CORS middleware
│   ├── tests/                   # 70 pytest unit & integration tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/                 # Typed API client (VITE_API_BASE_URL + dev proxy)
│   │   ├── components/          # Editorial analytical UI components & SVG charts
│   │   ├── App.tsx              # 3-phase discovery state machine
│   │   └── index.css            # Tokenized CSS variables & accessibility rules
│   ├── .env.production          # Production backend URL for static builds
│   └── package.json
├── sample_data/                 # Benchmark generator, ground truth, and scorer
├── .env.example                 # Environment template
└── README.md
```

---

## API Reference

### Health & Status
- **`GET /health`**: Returns service operational status, `gemini_model`, and `gemini_key_configured`.

### Datasets
- **`POST /api/v1/datasets/upload`** (alias `POST /api/v1/upload`): Multipart `file` (`.csv`, `.xlsx`, `.xls`, max `50 MB`). Returns `DatasetSummary` (`201`).
- **`GET /api/v1/datasets/{dataset_id}`**: Returns `DatasetSummary` for the specified UUID.
- **`POST /api/v1/datasets/{dataset_id}/profile`**: Runs full profiling returning `ProfileReport`.

### Questionless Discovery & Agent Tools
- **`POST /api/v1/discovery`** (and `POST /api/v1/datasets/{dataset_id}/discovery`): Runs the nine-sweep discovery pipeline and returns `DiscoveryResponse` (`executive_summary`, `summary`, `findings` with `rank_reason` and `visualization`).
- **`POST /api/v1/discovery/stream`**: Streams real-time `stage` progress events (`structure`, `correlations`, `groups`, `time`, `trends`, `interactions`, `quality`, `outliers`, `predictive`, `synthesis`), immediate `partial` deterministic findings, and the final `complete` `DiscoveryResponse` payload via Server-Sent Events (SSE).
- **`POST /api/v1/findings/feedback`** & **`GET /api/v1/findings/feedback`**: Records `up`/`down`/`clear` feedback for a finding signature to gently bias future ranking (`[-5.0, +5.0]`).
- **`POST /api/v1/datasets/{dataset_id}/chat`**, **`POST /api/v1/datasets/{dataset_id}/investigate`**, **`POST /api/v1/datasets/{dataset_id}/tools/execute`**, **`GET /api/v1/tools`**.

---

## Getting Started (Local Development)

### 1. Environment Configuration
Create a `.env` file in the repository root (see `.env.example`):
```bash
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

### 2. Backend Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --reload
```
*(On macOS/Linux: `source venv/bin/activate && uvicorn app.main:app --port 8000 --reload`.)*

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api` and `/health` requests to `http://localhost:8000`.

---

## Testing & Verification

```powershell
# Backend tests (70 tests):
backend\venv\Scripts\python.exe -m pytest backend/tests -v

# Discovery benchmark (from sample_data/):
..\backend\venv\Scripts\python.exe score_discovery.py --run restaurant_sales.csv --max-findings 15

# Frontend lint & build (from frontend/):
npm run lint
npm run build
```

---

## Deployment on Render (2 Services)

1. **Backend Web Service**:
   - **Root Directory**: `backend`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Environment Variables**: `AI_PROVIDER=gemini`, `GEMINI_API_KEY=<your-key>`, `GEMINI_MODEL=gemini-3.5-flash-lite`
2. **Frontend Static Site**:
   - **Root Directory**: `frontend`
   - **Build Command**: `npm install && npm run build`
   - **Publish Directory**: `dist`
   - **Environment Variable**: `VITE_API_BASE_URL=https://<your-backend>.onrender.com` *(also configured in `frontend/.env.production`)*

> **Note:** `CORS allow_origins=["*"]` is enabled for demo compatibility; free Render web services sleep when idle and reset ephemeral storage on container rebuild unless a persistent disk is mounted at `DATASET_STORAGE_DIR`.

---

## How to Demo DataPilot (60-Second Script)

1. **Problem (10s):** *"Most data tools make you guess what to ask first. DataPilot removes that cold-start: drop any CSV or Excel file and it automatically investigates the dataset for you."*
2. **Upload & Inspect (10s):** Click **Load sample dataset** (or upload `sample_data/restaurant_sales.csv`), open **Inspect schema** briefly to show detected numeric, categorical, and time columns.
3. **Stream Discovery (15s):** Keep depth at `8` (or select `15`) and click **Discover Hidden Patterns**. Point out the live SSE stages running all 9 deterministic Python sweeps before AI synthesis.
4. **Trust Architecture & Report (15s):** Show the **Executive Summary**, SVG chart, and the two-column **Interpreted by AI** vs. **Calculated by DataPilot** split—highlighting the **FDR-adjusted** badge, non-causation caution, and `rank_reason` inside **Inspect technical evidence**.
5. **Proof & Export (10s):** Click **Export `.md`** to download the reproducible report and note the planted-signal benchmark (**100% recall across planted signals, 0% false positives across 70 automated tests**).

---

## License
MIT License.
