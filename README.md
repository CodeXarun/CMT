# CMT Application Processing System

Staff-assisted workshop application processing pipeline with deterministic rule checks, Groq LLM drafting (`openai/gpt-oss-120b`), offline fallback, and Phase 4 evaluation.

## Configuration (Groq)

1. Install dependencies (Python 3.13):
   ```powershell
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your Groq API key:
   ```env
   LLM_BASE_URL=https://api.groq.com/openai/v1
   LLM_MODEL=openai/gpt-oss-120b
   LLM_API_KEY=your_groq_api_key
   ```
   Never commit `.env` to version control.

3. Verify Groq API connectivity (1 test request):
   ```powershell
   python test_groq.py
   ```

## Running the Pipeline

### Online Mode (Groq LLM with offline fallback)
```powershell
python main.py --input information --output output
```

### Offline Mode (No network or API key required)
```powershell
python main.py --input information --output output --offline
```

Generated outputs in `output/`:
- `rejected.csv`
- `superseded.csv`
- `rule_checks.csv`
- `drafts.jsonl`

## Running Evaluation (`evaluate.py`)

Evaluates tag prediction, `needs_review` alignment, run-to-run variation, and latency against `information/labelled_sample.jsonl`, writing `output/eval.md`.

### Offline Evaluation
```powershell
python evaluate.py --input information --output output --offline --runs 2
```

### Live Groq Evaluation
```powershell
python evaluate.py --input information --output output --runs 1
```
(Each run sends 30 requests — 1 per sample in `labelled_sample.jsonl`. Use `--runs 2` to measure run-to-run variation across 60 requests.)

## Running Tests

```powershell
python -m unittest discover -s tests -v
```
