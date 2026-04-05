import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from database import get_conn, init_db, get_setting, set_setting
from resume_parser import extract_text, RESUME_PATH, UPLOAD_DIR
from matcher import score_job
from scraper import scrape_and_store
from scheduler import setup_scheduler, shutdown_scheduler
from applier import apply_to_job


# ──────────────────────────────────────────────────────────────────────────────
# Background pipeline helpers
# ──────────────────────────────────────────────────────────────────────────────

async def score_new_jobs():
    """Score unscored jobs, capped by DAILY_SCORE_LIMIT (default 75)."""
    print("[scorer] score_new_jobs() called")
    try:
        if get_setting("score_enabled") != "true":
            print("[scorer] Scoring is paused. Skipping.")
            return
    except Exception as e:
        print(f"[scorer] Could not read settings: {e}")
        return

    daily_limit = int(os.getenv("DAILY_SCORE_LIMIT", "75"))

    # Count how many jobs have already been scored today
    today = datetime.utcnow().strftime("%Y-%m-%d")
    try:
        with get_conn() as conn:
            scored_today = conn.execute(
                "SELECT COUNT(*) FROM score_log WHERE scored_at LIKE ?", (f"{today}%",)
            ).fetchone()[0]
    except Exception as e:
        print(f"[scorer] score_log table missing, resetting count to 0. Error: {e}")
        # Table missing — recreate it and continue
        with get_conn() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS score_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER,
                scored_at TEXT NOT NULL
            )""")
        scored_today = 0

    remaining = daily_limit - scored_today
    if remaining <= 0:
        print(f"[scorer] Daily limit of {daily_limit} reached. Skipping.")
        return

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, title, company, description FROM jobs
               WHERE status = 'new'
               ORDER BY scraped_at DESC
               LIMIT ?""",
            (remaining,),
        ).fetchall()

    if not rows:
        print("[scorer] No new jobs to score.")
        return

    # Mark jobs with no description as 'no_description' so they don't clog the queue
    no_desc = [r for r in rows if not r["description"] or not r["description"].strip()]
    if no_desc:
        with get_conn() as conn:
            for r in no_desc:
                conn.execute("UPDATE jobs SET status='no_description' WHERE id=?", (r["id"],))
        print(f"[scorer] {len(no_desc)} jobs had no description — marked as no_description")
        rows = [r for r in rows if r["description"] and r["description"].strip()]

    if not rows:
        print("[scorer] No scorable jobs remaining after filtering.")
        return

    print(f"[scorer] Scoring {len(rows)} jobs (today: {scored_today}/{daily_limit})…")
    for row in rows:
        try:
            result = await asyncio.to_thread(
                score_job, row["title"], row["company"], row["description"]
            )
            with get_conn() as conn:
                conn.execute(
                    """UPDATE jobs
                       SET score=?, score_explanation=?, suggested_cover_letter=?, status='scored'
                       WHERE id=?""",
                    (result["score"], result["explanation"], result["cover_letter"], row["id"]),
                )
                conn.execute(
                    "INSERT INTO score_log (job_id, scored_at) VALUES (?, ?)",
                    (row["id"], datetime.utcnow().isoformat()),
                )
            print(f"[scorer]   job {row['id']} → score {result['score']}")
        except Exception as e:
            print(f"[scorer] Error on job {row['id']}: {e}")


async def run_scan_and_score():
    """Full pipeline: scrape -> score new jobs."""
    if get_setting("scan_enabled") != "true":
        print("[pipeline] Scanning is paused. Skipping.")
        return

    print("[pipeline] Starting scan...")
    result = await asyncio.to_thread(scrape_and_store)
    print(f"[pipeline] Scan complete: {result}")
    # Always attempt scoring — picks up any accumulated 'new' jobs,
    # not just ones found in this particular scan run.
    await score_new_jobs()


PROFILE_PATH = Path(__file__).parent / "profile.json"


def load_profile() -> dict:
    if PROFILE_PATH.exists():
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    return {}


# ──────────────────────────────────────────────────────────────────────────────
# App lifespan
# ──────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    setup_scheduler(run_scan_and_score)
    yield
    shutdown_scheduler()


app = FastAPI(title="Job Hunter", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


# ──────────────────────────────────────────────────────────────────────────────
# Routes
# ──────────────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def root():
    return (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


# Resume -----------------------------------------------------------------------

@app.post("/api/resume")
async def upload_resume(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")

    contents = await file.read()
    UPLOAD_DIR.mkdir(exist_ok=True)
    RESUME_PATH.write_bytes(contents)

    try:
        text = extract_text(RESUME_PATH)
    except Exception as e:
        raise HTTPException(500, f"Could not parse PDF: {e}")

    with get_conn() as conn:
        conn.execute("DELETE FROM resume")
        conn.execute(
            "INSERT INTO resume (raw_text, filename, uploaded_at) VALUES (?, ?, ?)",
            (text, file.filename, datetime.utcnow().isoformat()),
        )

    return {"status": "ok", "filename": file.filename, "chars": len(text)}


@app.get("/api/resume")
async def get_resume_status():
    with get_conn() as conn:
        row = conn.execute(
            "SELECT filename, uploaded_at, length(raw_text) as chars FROM resume ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return {"uploaded": False}
    return {"uploaded": True, **dict(row)}


# Profile ----------------------------------------------------------------------

class ProfileModel(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    state: str = ""
    country: str = "United States"
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    current_title: str = ""
    years_of_experience: str = ""
    work_authorization: str = "US Citizen"
    willing_to_relocate: bool = False
    preferred_work_type: str = "hybrid"
    salary_expectation_usd: str = ""
    notice_period: str = "2 weeks"


@app.get("/api/profile")
async def get_profile():
    return load_profile()


@app.post("/api/profile")
async def save_profile(profile: ProfileModel):
    PROFILE_PATH.write_text(
        json.dumps(profile.model_dump(), indent=2), encoding="utf-8"
    )
    return {"status": "saved"}


# Jobs -------------------------------------------------------------------------

@app.get("/api/jobs")
async def list_jobs(status: str = "all", limit: int = 100, offset: int = 0):
    with get_conn() as conn:
        if status != "all":
            rows = conn.execute(
                """SELECT id, source, title, company, location, url, is_easy_apply,
                          date_posted, score, score_explanation, status, scraped_at, applied_at
                   FROM jobs WHERE status = ?
                   ORDER BY score DESC, scraped_at DESC LIMIT ? OFFSET ?""",
                (status, limit, offset),
            ).fetchall()
            total = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = ?", (status,)
            ).fetchone()[0]
        else:
            rows = conn.execute(
                """SELECT id, source, title, company, location, url, is_easy_apply,
                          date_posted, score, score_explanation, status, scraped_at, applied_at
                   FROM jobs
                   ORDER BY score DESC, scraped_at DESC LIMIT ? OFFSET ?""",
                (limit, offset),
            ).fetchall()
            total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    return {"jobs": [dict(r) for r in rows], "total": total}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    return dict(row)


@app.post("/api/jobs/{job_id}/approve")
async def approve_job(job_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE jobs SET status='approved' WHERE id=?", (job_id,))
    return {"status": "approved"}


@app.post("/api/jobs/{job_id}/skip")
async def skip_job(job_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE jobs SET status='skipped' WHERE id=?", (job_id,))
    return {"status": "skipped"}


@app.post("/api/jobs/{job_id}/unskip")
async def unskip_job(job_id: int):
    """Move a skipped job back to scored so it can be reconsidered."""
    with get_conn() as conn:
        row = conn.execute("SELECT score FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Job not found")
        new_status = "scored" if row["score"] is not None else "new"
        conn.execute("UPDATE jobs SET status=? WHERE id=?", (new_status, job_id))
    return {"status": new_status}


@app.post("/api/jobs/{job_id}/apply")
async def apply_job(job_id: int, background_tasks: BackgroundTasks):
    with get_conn() as conn:
        row = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    if row["status"] != "approved":
        raise HTTPException(400, "Job must be in 'approved' status before applying")

    background_tasks.add_task(apply_to_job, job_id)
    return {"status": "applying", "message": "Application submitted in background"}


# Scan / scoring ---------------------------------------------------------------

@app.post("/api/scan")
async def trigger_scan(background_tasks: BackgroundTasks):
    """Manually trigger a full scan + score cycle."""
    if get_setting("scan_enabled") != "true":
        raise HTTPException(400, "Scanning is currently paused. Enable it first.")
    background_tasks.add_task(run_scan_and_score)
    return {"status": "started", "message": "Scan started in background"}


@app.post("/api/scan/toggle")
async def toggle_scan():
    current = get_setting("scan_enabled")
    new_val = "false" if current == "true" else "true"
    set_setting("scan_enabled", new_val)
    return {"scan_enabled": new_val == "true"}


@app.post("/api/score/toggle")
async def toggle_score():
    current = get_setting("score_enabled")
    new_val = "false" if current == "true" else "true"
    set_setting("score_enabled", new_val)
    return {"score_enabled": new_val == "true"}


@app.get("/api/settings")
async def get_settings():
    return {
        "scan_enabled": get_setting("scan_enabled") == "true",
        "score_enabled": get_setting("score_enabled") == "true",
    }


@app.post("/api/score")
async def trigger_scoring(background_tasks: BackgroundTasks):
    """Re-score all 'new' jobs (e.g. after uploading a fresh resume)."""
    background_tasks.add_task(score_new_jobs)
    return {"status": "started", "message": "Scoring started in background"}


# Stats ------------------------------------------------------------------------

@app.get("/api/stats")
async def get_stats():
    with get_conn() as conn:
        counts = {}
        for s in ["new", "scored", "approved", "applying", "applied", "skipped", "no_description"]:
            counts[s] = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status=?", (s,)
            ).fetchone()[0]
        counts["total"] = sum(counts.values())

        last_scan = conn.execute(
            "SELECT * FROM scan_log ORDER BY id DESC LIMIT 1"
        ).fetchone()

    return {
        "counts": counts,
        "last_scan": dict(last_scan) if last_scan else None,
    }


# Usage / cost guard -----------------------------------------------------------

@app.get("/api/usage")
async def get_usage():
    daily_limit = int(os.getenv("DAILY_SCORE_LIMIT", "75"))
    today = datetime.utcnow().strftime("%Y-%m-%d")

    with get_conn() as conn:
        scored_today = conn.execute(
            "SELECT COUNT(*) FROM score_log WHERE scored_at LIKE ?", (f"{today}%",)
        ).fetchone()[0]
        scored_total = conn.execute("SELECT COUNT(*) FROM score_log").fetchone()[0]

    # Gemini 2.0 Flash free tier: 1500 req/day, $0.10/1M input tokens after that
    # Estimate: ~2200 tokens per job scored → ~$0.00022 per job at paid rates
    estimated_cost_usd = round(scored_total * 0.00022, 4)

    return {
        "scored_today": scored_today,
        "daily_limit": daily_limit,
        "remaining_today": max(0, daily_limit - scored_today),
        "scored_total_alltime": scored_total,
        "free_tier_limit_per_day": 1500,
        "within_free_tier": scored_today < 1500,
        "estimated_cost_usd_if_paid": estimated_cost_usd,
    }


# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
