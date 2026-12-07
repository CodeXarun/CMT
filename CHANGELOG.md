# Changelog

Milestones are listed in the order the work was completed.

The repository history records three commits, all dated **2026-12-06**:

- `Initial project setup`
- `Create initial project structure`
- `Complete Phase 1-4 pipeline and testing`

Later phases were developed on the `feature/project-structure` branch and have not yet been committed. No dates have been invented for those phases.

---

## Phase 1–4 — Pipeline, Rule Engine, AI Integration and Evaluation

- Implemented JSONL ingestion in `src/pipeline/reader.py`, with per-line error capture. Malformed records are rejected instead of crashing the pipeline.
- Implemented validation in `src/pipeline/validator.py` for `application_id`, applicant name, contact method, and requested areas. Invalid records are written to `rejected.csv`.
- Implemented person-level deduplication in `src/pipeline/deduplicator.py`, using email or phone and keeping the newest submission. Superseded records are written to `superseded.csv`.
- Implemented the deterministic rule engine in `src/rules/rule_engine.py`, covering:
  - Applicant age against each area's minimum age.
  - Guardian requirements.
  - Induction validity for 12 months.
  - Area status.
  - Timezone-aware availability overlap of at least one hour.
- Rule checks initially produced one row per application/area pair in `rule_checks.csv`.
- Integrated Groq drafting through its OpenAI-compatible API, with JSON-mode output and prompt constraints:
  - Allowed tags.
  - Summary of no more than 60 words.
  - No more than three questions.
  - No invented evidence.
- Added a deterministic offline fallback in `src/ai/drafter.py`.
- Added `evaluate.py` to measure tag precision, recall, F1, exact match, and needs-review accuracy against `information/labelled_sample.jsonl`. Results are written to `eval.md`.
- Added the initial test suite and pipeline summary output.
- The initial model candidate was `openai/gpt-oss-120b`. Model-selection trials later settled on **`qwen/qwen3.8-27b`**, which produced the successful live drafts.

## Phase 5 — Staff Review Dashboard and Repository Restructuring

- Restructured the project into:
  - `backend/` — pipeline and REST API.
  - `frontend/` — React and Vite single-page application.
- Added the review dashboard with:
  - Summary counts.
  - Search, status, and area filters.
  - Applicant details.
  - Rule-check tables.
  - A clearly labelled AI draft card.
  - Staff decision actions.
  - Decision history.
  - CSV export.
- Implemented the API/UI boundary:
  - `GET /api/health`
  - `GET /api/applications`
  - `GET /api/applications/<id>`
  - `POST /api/decisions`
  - `GET /api/decisions/export`

## Phase 6 — SQLite Staff Decision Persistence

- Migrated staff decisions from `decisions.jsonl` to SQLite at `backend/output/decisions.db`, using the standard library.
- Added automatic directory creation, absolute path resolution, and one-time legacy migration on startup.
- Added append-only decision history using `ORDER BY id ASC`. A later decision does not edit or delete an earlier one.
- Added parameterized queries, a write lock, and `sqlite3.Error` handling.
- Expanded `test_web_app.py` to cover:
  - Persistence after restart.
  - Multiple decisions per application.
  - All three decision types.
  - Special characters in CSV export.
  - Concurrent submissions.

## Phase 7 — Frontend Polish and Tailwind CSS

- Integrated Tailwind CSS (`tailwindcss`, `postcss`, and `autoprefixer`) with Inter typography.
- Rebuilt the dashboard using a minimal enterprise layout and the following components:
  - `Sidebar`
  - `DashboardStats`
  - `ApplicationTable`
  - `ApplicationDetails`
  - `RuleChecks`
  - `AIDraft`
  - `DecisionForm`
- Added 20-row pagination, induction date/time validation, duplicate-submission prevention, and an in-app decline confirmation modal.

## Phase 8 — Integration and End-to-End Testing

- Added `test_integration_e2e.py`, covering:
  - Reader and validation edge cases.
  - Deduplication.
  - Rule-engine boundaries.
  - Offline pipeline → API → SQLite → CSV workflow.
  - Newline and quote escaping.
- Added `*.db` to `.gitignore` so local decision databases are not committed.
- Verified the offline pipeline with 205 applications, the API, and the React production build.

## Phase 9 — LLM Reliability and Token-Aware Rate Limiting

- Reworked `src/ai/llm_client.py` to use a rolling 60-second window based on actual `usage.completion_tokens`.
- Added an `LLM_OTPM_BUDGET` safety margin, defaulting to 800 against Groq's 1,000 OTPM limit.
- Added per-request token reservation, `retry-after` handling, and bounded retries.
- Updated HTTP 429 handling to wait for the rate-limit window to reset instead of retrying within the same exhausted window.
- Added capped exponential backoff with jitter for 5xx responses, timeouts, and connection errors.
- Protected live drafts:
  - Offline runs write to `drafts_offline.jsonl` when `drafts.jsonl` contains live LLM drafts.
  - Live runs mirror drafts to `drafts_live.jsonl`.
  - JSONL output is written atomically after each successful draft.
- Added `--require-llm`, `--resume`, and `--limit` options to `main.py`, plus a 12-second minimum interval between live requests.
- Fixed a `UnicodeEncodeError` in progress output on `cp1252` consoles and when logs are redirected.
- Added `test_llm_reliability.py` with 25 mocked tests covering pacing, 429/reset handling, 5xx and connection retries, resume behaviour, duplicate IDs, live-draft protection, and console encoding.
- Final backend test suite: **51/51 tests passing** without setting `PYTHONIOENCODING`.

## Final Live Model Deliverables

- Ran the pipeline against `information/` using **`qwen/qwen3.8-27b`**.
- Processing results:
  - 209 input lines.
  - 3 rejected applications.
  - 2 superseded applications.
  - 205 current applications and AI drafts.
  - 242 application/area rule-check pairs.
- Ran the live evaluation twice against the 30-sample labelled set.
- Live evaluation results:
  - Tag F1: **0.9176**
  - Exact match: **0.8000**
  - Needs-review accuracy: **0.9000**
  - Successful evaluation requests: **60/60**
  - Fallbacks: **0**
  - Average latency: **10.41 seconds**
- Reports at this stage:
  - `backend/output/eval.md` — live model evaluation.
  - `backend/output/eval_offline.md` — preserved offline evaluation.

## Phase 10 — Documentation and Repository Cleanup

- Moved `README.md`, `DESIGN.md`, `AI_LOG.md`, and `CHANGELOG.md` to the repository root. The `docs/` directory was removed to avoid duplicate copies.
- Created `reference/` for `Problem_Statement.pdf` and `DATA_DICTIONARY.pdf`. Both files were kept intact and are not used at runtime.
- Removed development-only scripts:
  - `test_groq.py`
  - `test_model_comparison.py`
  - `test_model_drafts.py`
- Removed two interim draft backups that duplicated existing outputs, empty leftover directories, and `__pycache__` bytecode.
- Reorganized `.gitignore` into sections covering credentials, virtual environments, bytecode, `node_modules`, `frontend/dist`, SQLite databases, logs, interim backups, and editor files, while keeping required outputs tracked.
- Updated documentation to identify the actual model, `qwen/qwen3.8-27b`, the Groq base URL, and configuration variables.
- Re-verified:
  - 51 backend tests passing.
  - Frontend production build successful.
  - 205 live drafts unchanged.

## Phase 11 — Assessment Conformance

- Moved generated deliverables from `backend/output/` to the required repository-root `output/` directory.
- Updated `backend/app.py` to use `<repo>/output`.
- Kept one authoritative output directory; no duplicate output copies were retained.
- Verified that `drafts.jsonl` was unchanged by the move using its MD5 hash.
- Reworked `rule_checks.csv` to match the assessment's required format:

  ```csv
  application_id,area_id,check,result,detail
  ```

- Added one row per requested area per check:
  - `area_open`
  - `age`
  - `induction`
  - `availability`
- For closed or unknown areas, the output contains a single `area_open` row.
- Standardized `result` values to `pass`, `fail`, or `unclear`.
- The final `rule_checks.csv` contains **962 rows** across 242 application/area pairs. Eligibility results were compared with the previous file and were identical for all 242 pairs.
- Changed `superseded.csv` to the required format:

  ```csv
  application_id,replaced_by
  ```

- Updated the `age` check row to include the `guardian_below` requirement alongside `min_age`.
- Changed missing or unreadable information (including unknown areas, missing timezones, and unreadable dates) to report `unclear` rather than `fail`.
- Kept the boolean rule results and model prompt payload unchanged. No live AI drafts were regenerated.
- Updated the dashboard to display `check`, `result`, and `detail`, with badges for pass, fail, and unclear.
- Reduced `.env.example` to placeholder variable names, removed a stray marker line, and added optional pacing variables. The existing `backend/.env` was left untouched.
- Added `demo/README.md` with a recording plan for the three-minute review-app demonstration.
- Re-verified after the changes:
  - 51 backend tests passing.
  - Frontend production build successful.
  - 205 live drafts byte-identical.
  - 962 rule-check rows.
  - Offline pipeline completed in a separate output directory.
