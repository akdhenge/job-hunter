import json
import os
from google import genai
from database import get_conn

_client: genai.Client | None = None

GEMINI_MODEL = "gemini-2.0-flash"  # free-tier friendly, fast, good quality


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY not set in .env")
        _client = genai.Client(api_key=api_key)
    return _client


def get_resume_text() -> str:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT raw_text FROM resume ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row["raw_text"] if row else ""


def score_job(title: str, company: str, description: str) -> dict:
    """
    Score a job posting against the stored resume using Gemini.
    Returns: {score: int, explanation: str, cover_letter: str}
    """
    resume = get_resume_text()
    if not resume:
        return {
            "score": 0,
            "explanation": "No resume uploaded yet.",
            "cover_letter": "",
        }

    desc_trimmed = description[:4000] if description else "(no description provided)"

    prompt = f"""You are a job application advisor specializing in Embedded Software Engineering roles.

--- CANDIDATE RESUME ---
{resume}

--- JOB POSTING ---
Title: {title}
Company: {company}
Description:
{desc_trimmed}

Your tasks:
1. Score the match from 1–10 for an embedded software engineer (10 = perfect fit, 1 = totally misaligned).
   Consider: required skills vs resume skills, seniority level, domain (automotive, IoT, robotics, etc.).
2. Write 2–3 sentences explaining the score: highlight key strengths and any notable gaps.
3. Write a short tailored cover letter paragraph (3–5 sentences) for this specific role.
   It should feel genuine, reference the company/role, and highlight the most relevant experience.

Respond ONLY with valid JSON in this exact format (no markdown, no extra text):
{{
  "score": <integer 1-10>,
  "explanation": "<2-3 sentence explanation>",
  "cover_letter": "<3-5 sentence cover letter paragraph>"
}}"""

    client = _get_client()
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
    )

    raw = response.text.strip()

    # Strip markdown code fences if Gemini wraps the JSON
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {
            "score": 5,
            "explanation": "Could not parse AI response.",
            "cover_letter": "",
        }
