import os
from datetime import datetime
from database import get_conn

# Search terms tuned for embedded software engineering
SEARCH_TERMS = [
    "embedded software engineer",
    "firmware engineer",
    "embedded systems engineer",
    "embedded C engineer",
    "RTOS engineer",
]

SITES = ["linkedin", "indeed"]


def scrape_and_store() -> dict:
    """
    Scrape LinkedIn and Indeed for embedded SW jobs, store new ones in DB.
    Returns: {found: int, new: int, error: str | None}
    """
    from jobspy import scrape_jobs  # import here so startup is fast if jobspy is slow

    location = os.getenv("JOB_LOCATION", "United States")
    results_wanted = int(os.getenv("JOB_RESULTS_PER_TERM", "25"))

    started_at = datetime.utcnow().isoformat()
    log_id = None

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO scan_log (started_at) VALUES (?)", (started_at,)
        )
        log_id = cur.lastrowid

    total_found = 0
    total_new = 0
    error_msg = None

    try:
        import pandas as pd

        all_frames = []

        for term in SEARCH_TERMS:
            try:
                print(f"[scraper] Searching: '{term}' on {SITES}")
                df = scrape_jobs(
                    site_name=SITES,
                    search_term=term,
                    location=location,
                    results_wanted=results_wanted,
                    hours_old=72,  # only jobs from last 3 days
                    linkedin_fetch_description=True,
                    country_indeed="USA",
                )
                if df is not None and not df.empty:
                    all_frames.append(df)
                    print(f"[scraper]   → {len(df)} results")
            except Exception as e:
                print(f"[scraper] Error on term '{term}': {e}")

        if not all_frames:
            error_msg = "No results returned from any search term."
            return {"found": 0, "new": 0, "error": error_msg}

        combined = pd.concat(all_frames, ignore_index=True)

        # Deduplicate by job_url (more reliable than id across sources)
        id_col = "id" if "id" in combined.columns else "job_url"
        combined = combined.drop_duplicates(subset=[id_col], keep="first")
        total_found = len(combined)

        with get_conn() as conn:
            for _, row in combined.iterrows():
                job_id = str(row.get("id") or row.get("job_url") or "")
                source = str(row.get("site", "unknown"))
                description = str(row.get("description") or "")
                title = str(row.get("title") or "")
                company = str(row.get("company") or "")

                # Skip if no meaningful data
                if not job_id or not title:
                    continue

                try:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO jobs
                          (source, job_id, title, company, location, description,
                           url, is_easy_apply, date_posted, scraped_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            source,
                            job_id,
                            title,
                            company,
                            str(row.get("location") or ""),
                            description,
                            str(row.get("job_url") or ""),
                            1 if row.get("is_easy_apply") else 0,
                            str(row.get("date_posted") or ""),
                            datetime.utcnow().isoformat(),
                        ),
                    )
                    if conn.execute("SELECT changes()").fetchone()[0] > 0:
                        total_new += 1
                except Exception as e:
                    print(f"[scraper] DB insert error: {e}")

    except Exception as e:
        error_msg = str(e)
        print(f"[scraper] Fatal error: {e}")

    finally:
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE scan_log
                SET finished_at=?, jobs_found=?, jobs_new=?, error=?
                WHERE id=?
                """,
                (
                    datetime.utcnow().isoformat(),
                    total_found,
                    total_new,
                    error_msg,
                    log_id,
                ),
            )

    print(f"[scraper] Done — found={total_found}, new={total_new}")
    return {"found": total_found, "new": total_new, "error": error_msg}
