"""Step 3: the AI reads each job and scores how well it fits your profile."""

import json
import re

from ollama import chat

from config import MODEL, PROFILE_PATH
from db import jobs_missing_score, set_score, top_jobs

SYSTEM = (
    "You score how well a job fits a candidate. "
    'Reply with only JSON like {"score": 0-100, "reason": "one short sentence"}. '
    "Be honest. Use only facts from the profile."
)


def ask_score(profile, job):
    message = f"PROFILE:\n{profile}\n\nJOB:\n{job}"
    reply = chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": message},
        ],
        format="json",
    )
    text = reply["message"]["content"]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        data = json.loads(match.group(0)) if match else {}
    score = int(data.get("score", 0))
    reason = str(data.get("reason", "")).strip()
    return max(0, min(100, score)), reason


def score_jobs():
    if not PROFILE_PATH.exists():
        print(f"Missing profile file: {PROFILE_PATH}")
        print("Fill it in first, then run again.")
        return 0

    profile = PROFILE_PATH.read_text(encoding="utf-8")
    rows = jobs_missing_score()
    print(f"Jobs to score: {len(rows)}")

    for i, row in enumerate(rows, 1):
        job_text = f"{row['title']} at {row['company']}\n\n{row['description']}"
        try:
            score, reason = ask_score(profile, job_text[:8000])
        except Exception as exc:
            print(f"  [{i}] AI error: {exc}")
            print("  Is Ollama running? Try: ollama serve")
            return i - 1
        set_score(row["url"], score, reason)
        print(f"  [{i}] {score:3d}  {row['title']} @ {row['company']} -- {reason}")

    return len(rows)


def show_top(min_score=60, limit=10):
    rows = top_jobs(min_score=min_score, limit=limit)
    if not rows:
        print("No jobs scored 60 or more yet.")
        return
    print(f"\nTop matches (score >= {min_score}):")
    for r in rows:
        print(f"  {r['score']:3d}  {r['title']} @ {r['company']}")
        print(f"       {r['reason']}")
        print(f"       {r['url']}")


if __name__ == "__main__":
    score_jobs()
    show_top()
