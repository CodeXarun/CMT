# Screen recording plan (3 minutes or less)

The assessment asks for a recording of the review app in use: "a file in the repository, or a link in
the README". **No recording is committed yet.** Save the finished video as
`demo/review-app-demo.mp4` in this folder, then replace the placeholder sentence in `README.md`
§ 14 with the file name (or a link).

The application already contains four staff decisions recorded during development testing
(`output/decisions.db`, two on `APP-52884`, one on `APP-20335`, one on `APP-52647`). They are test
data, not real staff history. Record a *new* decision during the demo so the video shows the app
saving and persisting a decision.

## 1. Prepare once (before recording)

```powershell
# from the repository root
python -m venv .venv                      # skip if .venv already exists
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

cd frontend
npm install
npm run build                             # produces frontend/dist, served by the backend
cd ..
```

The build step matters: `backend/app.py` serves `frontend/dist`, so without it the app starts but
shows no UI.

Optional: start from a clean decision history so the demo shows one decision only. This deletes the
local test database (it is gitignored and is not part of the submission):

```powershell
Remove-Item output\decisions.db            # bash: rm output/decisions.db
```

## 2. Start the app (one command)

```powershell
.\.venv\Scripts\python.exe backend\app.py --port 8000
```

Open **http://127.0.0.1:8000**. Health check: <http://127.0.0.1:8000/api/health> →
`{"status": "ok"}`.

## 3. Shot list — keep to 3:00

| Time | Show | Say / do |
| --- | --- | --- |
| 0:00–0:15 | Terminal + browser opening `127.0.0.1:8000` | "This is the staff review console; `python backend/app.py` is the only command needed." |
| 0:15–0:35 | Dashboard (`Application Review Queue`): total, pending, booked, needs-info, declined counters and the 205-row table | Point at the status summary and the pagination count. |
| 0:35–0:55 | Search and filters | Type a name or `APP-` id in search, then filter by status and by area and reset. |
| 0:55–1:10 | Open an application | Click a row; show the header (application id, submitted date, status badge). |
| 1:10–1:30 | Applicant details | Scroll the details grid: contact, date of birth, guardian, requested areas, availability, inductions, experience and project idea. |
| 1:30–1:50 | Business Rule Checks | Show one area's `area_open` / `age` / `induction` / `availability` rows with `PASS` / `FAIL` / `UNCLEAR` and the explanatory detail. |
| 1:50–2:10 | AI draft section | State that it is labelled an AI suggestion (`drafted_by: llm`, model `qwen/qwen3.8-27b`), read the summary, tags, suggested areas and questions for staff. |
| 2:10–2:45 | Staff decision | Tick the three review checkboxes, choose **Ask for more information** (or **Decline**), type a reason, submit; show the success banner and the new entry in **Decision History**. |
| 2:45–3:00 | Export + persistence | Click **Export decisions.csv** in the sidebar; optionally reload the page to show the decision is still there. |

## 4. Recording tips

- Use a 1280×720 or 1920×1080 window; the dashboard is responsive but the tables are widest above
  1100 px.
- Pre-open the terminal, the browser tab and a file-explorer window so no time is lost launching.
- Record the browser only (or browser + terminal); no need for a webcam.
- Trim the start/end so the final file is comfortably under 3:00 (target 2:40–2:55).
- Windows: `Win + G` (Game Bar) or OBS Studio. macOS: QuickTime → New Screen Recording.
- Verify the exported CSV opens and contains the decision you just recorded, then stop.

## 5. After recording

- Save as `demo/review-app-demo.mp4` (H.264/AAC, ≤ 3:00, ideally < 50 MB so it can live in Git).
- If the file is large, commit a link instead and remove the file: update README § 14 with the URL.
- Re-check that `output/decisions.db` is still gitignored (`git status` must not list it).
