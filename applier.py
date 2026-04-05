"""
Phase 2: Auto-apply via Playwright.

LinkedIn Easy Apply  — clicks through the multi-step form automatically.
Non-Easy Apply       — opens the application URL, fills standard fields.

Not implemented yet. Placeholder so main.py can import it cleanly.
"""

import json
from pathlib import Path
from database import get_conn
from datetime import datetime

PROFILE_PATH = Path(__file__).parent / "profile.json"


def load_profile() -> dict:
    if PROFILE_PATH.exists():
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    return {}


async def apply_to_job(job_id: int) -> dict:
    """
    Attempt to apply to a job. Job must be in 'approved' status.
    Returns: {success: bool, message: str}
    """
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return {"success": False, "message": "Job not found"}
        job = dict(row)

    if job["status"] != "approved":
        return {"success": False, "message": "Job must be approved before applying"}

    profile = load_profile()

    # ------------------------------------------------------------------ #
    #  TODO (Phase 2):                                                     #
    #  1. Launch Playwright browser (headless=False first time for debug)  #
    #  2. Log in to LinkedIn / Indeed with credentials from .env           #
    #  3. Navigate to job["url"]                                           #
    #  4a. If job["is_easy_apply"]: click "Easy Apply", step through form  #
    #  4b. Else: fill out company's own application form                   #
    #  Fields available from profile:                                      #
    #    profile["full_name"], profile["email"], profile["phone"]          #
    #    profile["city"], profile["state"], profile["country"]             #
    #    profile["linkedin_url"], profile["work_authorization"]            #
    #    profile["years_of_experience"], profile["salary_expectation_usd"] #
    #    profile["willing_to_relocate"], profile["notice_period"]          #
    #  5. Insert job["suggested_cover_letter"] into cover letter field     #
    #  6. Attach resume PDF from uploads/resume.pdf                        #
    #  7. Submit and confirm                                               #
    # ------------------------------------------------------------------ #

    # For now, just mark as applied (manual placeholder)
    with get_conn() as conn:
        conn.execute(
            "UPDATE jobs SET status='applied', applied_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), job_id),
        )

    return {
        "success": True,
        "message": "Marked as applied (auto-apply not yet implemented — Phase 2)",
    }
