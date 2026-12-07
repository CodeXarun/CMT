# CMT Application Processing & Staff Review System

A staff-assisted application review platform for a community makerspace (CMT).

The system reads workshop membership applications, validates and de-duplicates them, checks eligibility using deterministic rules, and uses an AI model to prepare a review draft. Staff then review each application and make the final decision through a web dashboard.

> **Important:** AI does not approve or reject applicants. It only suggests tags, a factual summary, workshop areas, and questions for staff. Eligibility checks and final decisions are handled outside the AI model.

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Technology Stack](#2-technology-stack)
3. [Repository Structure](#3-repository-structure)
4. [Prerequisites](#4-prerequisites)
5. [Installation](#5-installation)
6. [Environment Configuration](#6-environment-configuration)
7. [Run the Application Pipeline](#7-run-the-application-pipeline)
8. [Run the Evaluation](#8-run-the-evaluation)
9. [Start the Backend and Frontend](#9-start-the-backend-and-frontend)
10. [Input Data](#10-input-data)
11. [Generated Output](#11-generated-output)
12. [AI Model and Evaluation Results](#12-ai-model-and-evaluation-results)
13. [Run the Tests](#13-run-the-tests)
14. [Demo Recording](#14-demo-recording)

---

## 1. Project Overview

A makerspace receives applications from people who want to use workshop areas such as woodshop, electronics, 3D printing, laser cutting, textiles, and metalwork.

The system helps staff review applications consistently by performing the following tasks:

- **Read applications:** Load records from the supplied JSONL dataset.
- **Validate records:** Reject malformed or incomplete records with a recorded reason.
- **Remove duplicates:** Keep the latest application for each person.
- **Check eligibility:** Apply deterministic checks for age, guardian requirements, induction validity, area status, and availability.
- **Prepare AI drafts:** Generate suggested tags, a short summary, suggested areas, and questions for staff.
- **Support staff decisions:** Let staff book an induction, request more information, or decline an application, with a reason and decision history.
- **Evaluate AI output:** Compare model-generated drafts against a labelled sample.
- **Support offline use:** Run deterministic drafting without calling the AI service. Offline runs are kept separate from live drafts.

The AI is an assistant for staff, not a decision-maker.

## 2. Technology Stack

| Layer | Technology |
| --- | --- |
| Backend and pipeline | Python 3 |
| AI integration | OpenAI Python SDK with Groq's OpenAI-compatible API |
| Configuration | `python-dotenv` |
| Timezone handling | Python `zoneinfo` and `tzdata` |
| Frontend | React 18 and Vite 5 |
| Styling | Tailwind CSS 3, PostCSS, and Autoprefixer |
| Decision storage | SQLite |
| Evaluation | Custom Python evaluation script |

## 3. Repository Structure

```text
.
├── README.md
├── DESIGN.md
├── AI_LOG.md
├── CHANGELOG.md
├── .gitignore
├── backend/
│   ├── main.py
│   ├── evaluate.py
│   ├── app.py
│   ├── requirements.txt
│   ├── .env.example
│   ├── src/
│   │   ├── pipeline/
│   │   ├── rules/
│   │   └── ai/
│   └── tests/
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   └── src/
├── information/
│   ├── applications.jsonl
│   ├── areas.json
│   └── labelled_sample.jsonl
├── output/
│   ├── drafts.jsonl
│   ├── drafts_live.jsonl
│   ├── drafts_offline.jsonl
│   ├── rule_checks.csv
│   ├── rejected.csv
│   ├── superseded.csv
│   ├── eval.md
│   └── eval_offline.md
├── demo/
│   └── README.md
└── reference/
    ├── Problem_Statement.pdf
    └── DATA_DICTIONARY.pdf
```

`output/decisions.db` is created locally when the backend starts. It is gitignored and is not part of the submission.

## 4. Prerequisites

Install the following before setting up the project:

- **Python 3.11 or newer** (developed with Python 3.13).
- **Node.js 18 or newer** and npm.
- A **Groq API key** for live AI drafting. Offline mode does not require an API key.
- Windows, macOS, or Linux.

The commands below use PowerShell on Windows. Bash equivalents are included where useful.

## 5. Installation

Run these commands from the repository root.

### 5.1 Create a Python virtual environment

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

If PowerShell blocks activation, you can run the project using `.\.venv\Scripts\python.exe` directly instead.

### 5.2 Install Python dependencies

```powershell
pip install -r backend/requirements.txt
```

### 5.3 Install frontend dependencies

```powershell
cd frontend
npm install
cd ..
```

The repository includes `package-lock.json`, so `npm ci` can also be used for a reproducible frontend installation.

## 6. Environment Configuration

The backend reads its AI configuration from `backend/.env`.

Create the file from the example:

```powershell
Copy-Item backend/.env.example backend/.env
```

Open `backend/.env` and add your own Groq API key.

| Variable | Required | Purpose |
| --- | --- | --- |
| `LLM_BASE_URL` | For live mode | Groq-compatible API endpoint. |
| `LLM_MODEL` | For live mode | Model identifier used for requests. |
| `LLM_API_KEY` | For live mode | Your Groq API key. |
| `LLM_OTPM_BUDGET` | No | Output-token-per-minute budget. Default: `800`. |
| `LLM_OUTPUT_TOKEN_ESTIMATE` | No | Optional fixed output-token estimate. Default: `0` (learn from responses). |
| `LLM_MAX_RATE_LIMIT_ATTEMPTS` | No | Maximum retry attempts for HTTP 429 responses. Default: `6`. |
| `LLM_REQUEST_DELAY` | No | Minimum delay between live requests, in seconds. Default: `12`. |

Example configuration:

```env
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=qwen/qwen3.8-27b
LLM_API_KEY=your_groq_api_key
```

**Keep `backend/.env` private.** It is listed in `.gitignore`. Only the placeholder file, `backend/.env.example`, should be committed.

The frontend normally uses the same-origin `/api` path, with Vite proxying requests to `http://127.0.0.1:8000`. `VITE_API_BASE_URL` can be set if a different API host is required.

## 7. Run the Application Pipeline

Run pipeline commands from the repository root. Generated files are written to the root `output/` directory.

### Live run

Calls the configured AI model and uses the deterministic fallback if a model request fails:

```powershell
python backend/main.py --input information --output output
```

### Offline run

Runs without making AI API calls:

```powershell
python backend/main.py --input information --output output --offline
```

Offline drafts are written to `output/drafts_offline.jsonl`; the existing live drafts in `output/drafts.jsonl` are kept separate.

### Other supported options

```powershell
# Strict live mode: fail instead of using offline fallback
python backend/main.py --input information --output output --require-llm --resume

# Process only the first 3 current applications
python backend/main.py --input information --output output --require-llm --limit 3
```

| Option | Description |
| --- | --- |
| `--input` | Input folder containing `applications.jsonl` and `areas.json`. |
| `--output` | Output folder for generated files. |
| `--offline` | Use deterministic drafting without API calls. |
| `--require-llm` | Stop if a live model request fails instead of falling back. |
| `--resume` | Reuse valid existing drafts for the same model. |
| `--limit N` | Process only the first `N` current applications. |

A full live run can take approximately **35–60 minutes** for 205 applications because requests are paced to respect the configured token budget and request delay.

## 8. Run the Evaluation

The evaluation compares generated drafts against the labelled sample.

```powershell
# Live evaluation
python backend/evaluate.py --input information --output output --runs 2

# Offline evaluation
python backend/evaluate.py --input information --output output --offline --runs 2
```

The evaluation report records the run mode and model. In live mode, only drafts marked as generated by the LLM are included in the live metrics; offline fallbacks are counted separately.

The committed reports are:

- `output/eval.md` — live evaluation.
- `output/eval_offline.md` — offline evaluation.

**Note:** The evaluation command writes to `eval.md`. If you run offline evaluation and want to preserve the existing live report, save or copy the offline report as `eval_offline.md` after the run.

## 9. Start the Backend and Frontend

### 9.1 Start the backend

From the repository root:

```powershell
python backend/app.py --port 8000
```

The backend starts the API on port `8000`. It creates `output/decisions.db` if the database does not exist and can migrate legacy `decisions.jsonl` entries when the database table is empty.

### 9.2 Start the frontend in development mode

Open a second terminal:

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173** in your browser. The Vite development server proxies `/api` requests to the backend, so the backend must be running as well.

### 9.3 Build the frontend for production

From the repository root:

```powershell
cd frontend
npm run build
cd ..
```

The backend serves the built frontend from `frontend/dist`. After building, the application can be accessed through the backend at **http://127.0.0.1:8000**.

`frontend/dist` is gitignored, so run the build command after cloning the repository.

### API endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Check whether the API is running. |
| `GET /api/applications` | List applications; supports `q`, `status`, and `area` filters. |
| `GET /api/applications/<id>` | Get an application, its rule checks, AI draft, and decision history. |
| `POST /api/decisions` | Save a staff decision. |
| `GET /api/decisions/export` | Export staff decisions as CSV. |

The dashboard provides summary counts, search and filters, applicant details, rule-check results, the AI draft, a staff decision form, decision history, and CSV export.

## 10. Input Data

Input files are stored in `information/` and are treated as read-only.

### `applications.jsonl`

Contains one JSON application object per line.

| Field | Description |
| --- | --- |
| `application_id` | Application identifier. |
| `submitted_at` | ISO-8601 submission timestamp; used to identify the latest submission. |
| `applicant.name` | Applicant name; required for validation. |
| `applicant.email` / `applicant.phone` | Contact details; at least one is required. |
| `applicant.date_of_birth` | Date of birth in `YYYY-MM-DD` format; used for age checks. |
| `applicant.stated_age` | Self-reported age; not used for eligibility. |
| `requested_areas` | Requested workshop area IDs, such as `WOOD`, `ELEC`, `PRINT3D`, `LASER`, `TEXT`, and `METAL`. |
| `experience` | Experience description; sent to the AI model, capped at 2,000 characters. |
| `project_idea` | Project description; sent to the AI model, capped at 2,000 characters. |
| `guardian` | Guardian details, when applicable. |
| `inductions` | Induction records with `induction` and `completed_on` fields. |
| `availability` | Availability timezone, windows, and notes. |
| `emergency_contact` / `channel` | Stored in the application data; not sent to the AI model. |

### `areas.json`

Contains the reference date for age and induction checks, the slot timezone, and configuration for each workshop area. Area configuration includes minimum age, guardian threshold, required induction, status, capacity, and open slots.

### `labelled_sample.jsonl`

Contains 30 labelled samples used by the evaluation script. Each sample includes expected tags and an expected `needs_review` value.

## 11. Generated Output

Generated pipeline files are stored in the repository's root `output/` directory.

| File | Description |
| --- | --- |
| `drafts.jsonl` | 205 live AI drafts used by the dashboard. |
| `drafts_live.jsonl` | Archive copy of the live drafts; byte-identical to `drafts.jsonl`. |
| `drafts_offline.jsonl` | 205 deterministic offline drafts, kept separately for comparison. |
| `rule_checks.csv` | 962 rule-check rows across 242 application/area pairs. |
| `rejected.csv` | Invalid or unreadable input records, with their rejection reasons. |
| `superseded.csv` | Older applications replaced by later submissions. |
| `eval.md` | Live model evaluation report. |
| `eval_offline.md` | Offline evaluation report. |
| `decisions.db` | Local SQLite database for staff decisions; gitignored and not submitted. |

Each `rule_checks.csv` row contains:

```text
application_id,area_id,check,result,detail
```

The checks include `area_open`, `age`, `induction`, and `availability`. Results are `pass`, `fail`, or `unclear`. An area is eligible only when all applicable checks for that area pass.

The pipeline does not modify the input files in `information/`.

## 12. AI Model and Evaluation Results

### Model configuration

| Item | Value |
| --- | --- |
| Provider | Groq |
| API format | OpenAI-compatible API |
| Model | `qwen/qwen3.8-27b` |
| Python SDK | `openai` |
| Temperature | `0.2` |
| Maximum output tokens | `700` |
| Response format | JSON object |
| Request pacing | 800 output tokens per minute, with a 12-second minimum between requests |

The model is configured through environment variables. It can be changed without modifying the application code.

### Data sent to the model

The prompt contains only:

- Applicant experience text.
- Applicant project idea.
- Requested workshop area IDs and their human-readable names.
- Boolean results from the deterministic rule checks.

Names, email addresses, phone numbers, dates of birth, guardian details, emergency contacts, and induction dates are not sent to the model.

### Measured live evaluation

Results below are from 30 labelled samples across 2 runs.

| Metric | Result |
| --- | ---: |
| Tag precision | 0.9070 |
| Tag recall | 0.9286 |
| Tag F1 score | 0.9176 |
| Exact tag-set match | 0.8000 (24/30) |
| Needs-review accuracy | 0.9000 |
| Needs-review precision | 1.0000 |
| Needs-review recall | 0.2500 |
| Successful requests | 60/60 |
| Offline fallbacks | 0 |
| Average request latency | 10.41 seconds |

See `output/eval.md` for the full evaluation report. These metrics measure draft quality against the labelled sample; they do not measure or replace human decision-making.

## 13. Run the Tests

The backend includes 51 automated tests. API responses are mocked, so the tests do not call Groq or use API quota.

From the repository root:

```powershell
python -m unittest discover -s backend/tests -v
```

You can also use the virtual environment's Python executable directly:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

To check the frontend production build:

```powershell
cd frontend
npm run build
```

## 14. Demo Recording

The assessment requires a screen recording of the review application that is **no longer than three minutes**.

The recording has not yet been added. Save it as:

```text
demo/review-app-demo.mp4
```

The `demo/README.md` file contains the recording plan and suggested walkthrough:

1. Open the dashboard.
2. Search or filter applications.
3. Open an application.
4. Review applicant details and deterministic rule checks.
5. Review the AI-generated draft.
6. Record a staff decision and reason.
7. Show decision history and CSV export.

Once the recording is available, include its filename or a link here.

---

For more detail about the technical design and AI usage, see [DESIGN.md](DESIGN.md) and [AI_LOG.md](AI_LOG.md). The original assessment documents are retained in the `reference/` directory.
