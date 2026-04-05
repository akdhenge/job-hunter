# Job Hunter — Project Document

> Automated job hunting agent for embedded software engineering roles.
> Scrapes LinkedIn & Indeed, scores matches with Gemini AI, and manages
> applications via a local web dashboard.

---

## What This Does

1. **Scrapes** LinkedIn and Indeed for embedded SW engineering jobs (runs on a schedule)
2. **Scores** each job 1–10 against your resume using Gemini AI, with a match explanation and tailored cover letter
3. **Presents** a local dashboard at `http://localhost:8000` to review, approve, or skip jobs
4. **Applies** (Phase 2 — not yet implemented) using Playwright to auto-fill forms

---

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Web server | FastAPI + uvicorn | Async, lightweight |
| Scraping | python-jobspy | Handles LinkedIn + Indeed without per-site code |
| AI scoring | Gemini 2.0 Flash (google-genai) | Free tier (1500 req/day), no Claude API needed |
| PDF parsing | pdfplumber | Clean text extraction |
| Database | SQLite | Local, zero config, persistent |
| Scheduler | APScheduler | In-process, no Redis/Celery needed |
| Auto-apply | Playwright (Phase 2) | Real browser, handles JS-heavy forms |
| Frontend | Vanilla HTML/CSS/JS | No build step, single file |

---

## File Structure

```
job-hunter/
├── main.py              # FastAPI app — all routes, background pipeline
├── database.py          # SQLite schema, get_conn(), get_setting(), set_setting()
├── resume_parser.py     # PDF → plain text via pdfplumber
├── matcher.py           # Gemini API scoring — returns {score, explanation, cover_letter}
├── scraper.py           # python-jobspy wrapper — LinkedIn + Indeed search + DB insert
├── scheduler.py         # APScheduler — periodic scan trigger
├── applier.py           # Phase 2 stub — Playwright auto-apply skeleton
├── static/
│   └── index.html       # Full dashboard UI (single file, no framework)
├── uploads/             # resume.pdf lives here (gitignored)
├── profile.json         # Personal details for auto-apply forms (gitignored)
├── jobs.db              # SQLite database (gitignored)
├── .env                 # Secrets (gitignored)
├── .env.example         # Template — copy to .env and fill in
├── requirements.txt
└── PROJECT.md           # This file
```

---

## Database Schema

```sql
-- Uploaded resume text
resume (id, raw_text, filename, uploaded_at)

-- Every job found by the scraper
jobs (
  id, source, job_id, title, company, location,
  description, url, is_easy_apply, date_posted,
  score, score_explanation, suggested_cover_letter,
  status, scraped_at, applied_at
)

-- Audit log for Gemini API calls (for cost tracking)
score_log (id, job_id, scored_at)

-- Scraper run history
scan_log (id, started_at, finished_at, jobs_found, jobs_new, error)

-- Feature toggles, persisted across restarts
settings (key, value)
  scan_enabled  = 'true' | 'false'
  score_enabled = 'true' | 'false'
```

### Job Status Flow

```
new → (scorer) → scored → (user approves) → approved → (user confirms) → applied
                         → (user skips)   → skipped  → (user reconsiders) → scored
new → (no description)  → no_description
```

---

## Configuration (.env)

```env
GEMINI_API_KEY=...          # From aistudio.google.com/apikey (free tier)
JOB_LOCATION=United States  # Search location
JOB_RESULTS_PER_TERM=25     # Results per search term per scan
SCAN_INTERVAL_HOURS=8       # How often the scheduler runs (default 3x/day)
DAILY_SCORE_LIMIT=75        # Max Gemini API calls per day (free tier = 1500/day)
PORT=8000
```

### Search Terms (scraper.py)

Tuned for embedded SW engineering — edit `SEARCH_TERMS` in `scraper.py`:
```python
SEARCH_TERMS = [
    "embedded software engineer",
    "firmware engineer",
    "embedded systems engineer",
    "embedded C engineer",
    "RTOS engineer",
]
```

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | Dashboard UI |
| POST | `/api/resume` | Upload resume PDF |
| GET | `/api/resume` | Resume upload status |
| GET | `/api/profile` | Get profile JSON |
| POST | `/api/profile` | Save profile JSON |
| GET | `/api/jobs?status=all` | List jobs (filter by status) |
| GET | `/api/jobs/{id}` | Get single job with full description |
| POST | `/api/jobs/{id}/approve` | Approve job for applying |
| POST | `/api/jobs/{id}/skip` | Skip job |
| POST | `/api/jobs/{id}/unskip` | Move skipped job back to scored |
| POST | `/api/jobs/{id}/apply` | Trigger auto-apply (Phase 2) |
| POST | `/api/scan` | Manually trigger scrape + score |
| POST | `/api/score` | Manually trigger scoring only |
| POST | `/api/scan/toggle` | Enable/disable scheduled scanning |
| POST | `/api/score/toggle` | Enable/disable auto-scoring |
| GET | `/api/settings` | Get scan/score toggle states |
| GET | `/api/stats` | Job counts by status + last scan info |
| GET | `/api/usage` | Gemini API usage today vs daily limit |

---

## Setup (Fresh Machine)

```bash
# 1. Clone
git clone https://github.com/akdhenge/job-hunter
cd job-hunter

# 2. Python environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

# 3. Dependencies
pip install -r requirements.txt

# 4. Gemini API key
#    Go to aistudio.google.com/apikey → Create API key (free)
cp .env.example .env
# Edit .env → paste GEMINI_API_KEY

# 5. (Phase 2 only) Install Playwright browsers
playwright install chromium

# 6. Run
python main.py
# → http://localhost:8000
```

### First Run Checklist

- [ ] Upload resume PDF via **Upload Resume** button
- [ ] Fill in **Profile** (name, email, phone, etc.) — used for auto-apply forms
- [ ] Click **Scan Now** — waits ~2 min, scrapes LinkedIn + Indeed
- [ ] Click **Score Now** — Gemini scores each job (a few seconds each)
- [ ] Switch to **Scored** tab — jobs sorted by match score (10 = perfect)
- [ ] Click a job → review match analysis + cover letter → Approve or Skip

---

## Current Status (as of 2026-04-05)

### Working
- Scraper: LinkedIn + Indeed via python-jobspy (149 jobs found in first run)
- Dashboard UI: all tabs, job cards, detail panel, score badges
- Gemini scoring: match score 1–10, explanation, tailored cover letter per job
- Gemini usage widget: live bar showing today's usage vs daily cap
- Scan/Score toggles: pause either independently, state persists in DB
- Manual Score Now button: re-score queued jobs on demand
- Profile form: personal details stored in profile.json for Phase 2
- GitHub: https://github.com/akdhenge/job-hunter

### Known Issues / Investigated
- **Scoring not triggering after scan**: Root cause being investigated.
  Likely the `score_log` table missing if DB was created before it was added
  to the schema. Fix added: `score_new_jobs()` now auto-creates the table if
  missing and prints `[scorer] score_new_jobs() called` so you can confirm
  it's running. Click **Score Now** and check terminal output.
- **LinkedIn descriptions**: Some LinkedIn jobs return without a description
  (anti-scraping). These are moved to `no_description` status automatically.
- **No auth for applying yet**: Phase 2 not implemented.

### Not Yet Built (Phase 2)
- Auto-apply via Playwright (see below)

---

## Phase 2 — Auto-Apply (Playwright)

The `applier.py` file has the full skeleton. Implementation plan:

### LinkedIn Easy Apply
```python
# pseudocode — fill in applier.py
async with async_playwright() as p:
    browser = await p.chromium.launch(headless=False)  # headless=False for debugging
    page = await browser.new_page()
    
    # Login with LinkedIn credentials (add to .env: LINKEDIN_EMAIL, LINKEDIN_PASSWORD)
    await page.goto("https://www.linkedin.com/login")
    await page.fill("#username", os.getenv("LINKEDIN_EMAIL"))
    await page.fill("#password", os.getenv("LINKEDIN_PASSWORD"))
    await page.click("[type=submit]")
    
    # Navigate to job
    await page.goto(job["url"])
    await page.click(".jobs-apply-button")  # Easy Apply button
    
    # Step through form pages
    # Fill contact info from profile.json
    # Upload resume PDF from uploads/resume.pdf
    # Paste cover letter from job["suggested_cover_letter"]
    # Submit
```

### What profile.json Provides to the Applier
- `full_name`, `email`, `phone` — contact fields
- `city`, `state`, `country` — location fields
- `linkedin_url`, `github_url` — link fields
- `work_authorization` — dropdown (US Citizen / H1B / etc.)
- `years_of_experience` — numeric fields
- `willing_to_relocate` — checkbox
- `salary_expectation_usd` — salary fields
- `notice_period` — availability fields
- `preferred_work_type` — remote/hybrid/onsite preference

### .env additions needed for Phase 2
```env
LINKEDIN_EMAIL=your@email.com
LINKEDIN_PASSWORD=yourpassword
INDEED_EMAIL=your@email.com
INDEED_PASSWORD=yourpassword
```

---

## Phase 3 — Future Ideas

- **Email notifications**: Alert when a score-8+ job appears
- **More job boards**: Greenhouse, Lever, Workday direct scraping
- **Resume versioning**: Keep multiple resume versions, score against each
- **Application tracker**: Track interviews, rejections, offers after applying
- **Score re-calibration**: After interviews, adjust scoring weights based on what actually converted
- **LinkedIn profile sync**: Auto-update LinkedIn with resume changes
- **Duplicate detection**: Detect same role posted on multiple boards

---

## Cost Summary

Gemini 2.0 Flash pricing:
- **Free tier**: 1,500 requests/day, 0 cost
- **Paid**: ~$0.0003 per job scored
- **Our cap**: 75/day = well within free tier
- **Worst case** (5,000 jobs scored all-time): ~$1.50 total, ever

Jobs are scored **once** — no recurring cost per job.

---

## Owner

- GitHub: akdhenge
- Project: https://github.com/akdhenge/job-hunter
- Built with: Claude Code (claude-sonnet-4-6)
