"""LangGraph version of the job bot.

Graph:

    START -> collect -> score --(top jobs?)--> write_letters -> fill_forms -> submit -> END
                           |                                                      |
                           +--(no top jobs)--> END                                +--(safe mode)--> END

fill_forms opens each top job, clicks Apply, and fills the form up to the final
Submit button. It does not click Submit.
submit clicks that final button, but only when SAFE_MODE is False and
AUTO_SUBMIT is True.
"""

from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import config
from collector import collect
from db import init_db, jobs_missing_score, mark, set_score, summary, top_jobs
from forms import close_session, get_session, parse_profile
from llm import ask_json, ask_text

LETTERS_DIR = Path(__file__).parent / "letters"


class BotState(TypedDict):
    collected: int
    scored: int
    top: list
    letters: list
    filled: list
    submitted: int
    searches: list
    max_per_run: int


# Contact details (name, email, phone, city) come from your Indeed profile on
# the apply form. We only ask what the AI needs to score jobs and write letters.
ABOUT_KEYS = [
    ("years of experience", "Years of work experience"),
    ("skills", "Skills (comma separated)"),
    ("past jobs", "Past jobs (title at company, years)"),
    ("education", "Education (degree, school)"),
    ("work rights", "Work rights (like 'US citizen' or 'need sponsorship')"),
    ("what i want", "What kind of job do you want"),
]
SAVE_ORDER = [
    "name", "email", "phone", "location", "zip",
    "work rights", "years of experience", "skills", "past jobs",
    "education", "linkedin", "website", "what i want",
]
DISPLAY = {"what i want": "What I want"}


def ask_profile():
    """Ask for the few details the AI needs. Save them in profile.txt."""
    saved = parse_profile()
    print("\n--- About you ---")
    print("Your name, email, and city come from Indeed on the form.")
    print("These few answers help the AI pick good jobs and write letters.")
    print("Press Enter to keep the value in [brackets]. Saved for next time.\n")
    for key, label in ABOUT_KEYS:
        old = saved.get(key, "")
        raw = input(f"{label} [{old}]: ").strip() if old else input(f"{label}: ").strip()
        value = raw or old
        if value:
            saved[key] = value
    lines = []
    for key in SAVE_ORDER:
        value = saved.get(key, "")
        if value:
            lines.append(f"{DISPLAY.get(key, key.capitalize())}: {value}")
    config.PROFILE_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved your details to {config.PROFILE_PATH.name}")


def ask_resume():
    """Ask for the resume file. Keep asking until the file exists."""
    here = Path(__file__).parent
    while True:
        raw = input(
            "Resume file? Type its name in the jobbot folder, or a full path. "
            "Press Enter to use the resume saved in your Indeed account: "
        ).strip()
        if not raw:
            config.RESUME_PATH = None
            print("Using the resume saved in your Indeed account. No file upload.")
            return
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = here / path
        if path.is_file():
            config.RESUME_PATH = path
            print(f"Using resume: {path.name}")
            return
        print(f"File not found: {path}")
        found = sorted(
            f.name
            for f in here.iterdir()
            if f.is_file()
            and f.suffix.lower() in (".pdf", ".docx", ".txt", ".md", ".rtf")
            and f.name.lower() != "readme.md"
            and f.name.lower() != "profile.txt"
        )
        if found:
            print("Files I can see in the jobbot folder: " + ", ".join(found))
        print("Put your resume in the jobbot folder, then type its name again.")


def ask_user():
    """Ask what to search for and how to run before the browser opens."""
    print("\n=== Job bot (LangGraph) ===")
    print("Answer a few questions. Press Enter to use the default in [brackets].\n")

    ask_profile()

    print("\n--- Job search ---")
    searches = []
    while True:
        keywords = input("What jobs do you want? (like 'python developer'): ").strip()
        if not keywords:
            if searches:
                break
            print("Please type a job title.")
            continue
        location = input("Where? (city, state, or 'Remote') [Remote]: ").strip() or "Remote"
        searches.append((keywords, location))
        again = input("Search for another job type too? (y/N): ").strip().lower()
        if again not in ("y", "yes"):
            break

    raw = input(f"How many jobs to collect this run? [{config.MAX_PER_RUN}]: ").strip()
    try:
        max_per_run = int(raw) if raw else config.MAX_PER_RUN
    except ValueError:
        print("Not a number. Using default.")
        max_per_run = config.MAX_PER_RUN

    raw = input(f"How many top jobs to apply to? [{config.MAX_TOP}]: ").strip()
    try:
        max_top = int(raw) if raw else config.MAX_TOP
    except ValueError:
        print("Not a number. Using default.")
        max_top = config.MAX_TOP

    ask_resume()

    print("\nWARNING: auto-submit on Indeed breaks Indeed's rules.")
    print("Your Indeed account can be closed. This is your choice.")
    auto = input("Should the bot click Submit by itself? (y/N): ").strip().lower()
    auto_submit = auto in ("y", "yes")

    config.SEARCHES = searches
    config.MAX_PER_RUN = max(1, min(50, max_per_run))
    config.MAX_TOP = max(1, min(20, max_top))
    config.AUTO_SUBMIT = auto_submit

    print("\nPlan for this run:")
    for keywords, location in searches:
        print(f"  - search: {keywords} in {location}")
    print(f"  - collect up to {config.MAX_PER_RUN} job post(s)")
    print(f"  - apply to up to {config.MAX_TOP} best job(s)")
    if auto_submit:
        print("  - click Submit automatically (AUTO-SUBMIT ON)")
    else:
        print("  - fill the form and stop. You click Submit (safe mode)")


def node_collect(state):
    print("\n[collect] opening Indeed...")
    init_db()
    n = collect(max_jobs=state.get("max_per_run") or config.MAX_PER_RUN,
                searches=state.get("searches") or config.SEARCHES)
    print(f"[collect] saved/updated {n} job post(s).")
    return {"collected": n}


def node_score(state):
    print("\n[score] asking Gemini to score new jobs...")
    if not config.PROFILE_PATH.exists() or not config.PROFILE_PATH.read_text(encoding="utf-8").strip():
        raise RuntimeError(f"Missing {config.PROFILE_PATH}. Fill it in first.")
    profile = config.PROFILE_PATH.read_text(encoding="utf-8")

    rows = jobs_missing_score()
    system = (
        "You score how well a job fits a candidate. Reply with only JSON: "
        '{"score": 0-100, "reason": "one short sentence"}. '
        "Be honest. Use only facts from the profile."
    )
    done = 0
    for row in rows:
        job_text = f"{row['title']} at {row['company']}\n\n{row['description']}"
        try:
            data = ask_json(
                f"PROFILE:\n{profile}\n\nJOB:\n{job_text[:8000]}",
                system=system,
            )
            score = max(0, min(100, int(data.get("score", 0))))
            reason = str(data.get("reason", "")).strip()
        except Exception as exc:
            print(f"[score] AI error: {exc}")
            break
        set_score(row["url"], score, reason)
        done += 1
        print(f"[score] {score:3d}  {row['title']} @ {row['company']} -- {reason}")

    top = [dict(r) for r in top_jobs(min_score=config.MIN_SCORE, limit=config.MAX_TOP)]
    print(f"[score] scored {done}. {len(top)} job(s) at {config.MIN_SCORE}+.")
    return {"scored": done, "top": top}


def node_write_letters(state):
    print("\n[write_letters] writing a cover letter for each top job...")
    LETTERS_DIR.mkdir(exist_ok=True)
    profile = config.PROFILE_PATH.read_text(encoding="utf-8")
    system = (
        "Write a short, honest cover letter (150 words max) for this job. "
        "Use only facts from the profile. Plain text, no placeholders."
    )
    made = []
    for job in state["top"]:
        slug = "".join(
            c if c.isalnum() else "-" for c in f"{job['company']}-{job['title']}"
        )[:60]
        path = LETTERS_DIR / f"{slug}.md"
        if not path.exists():
            letter = ask_text(
                f"PROFILE:\n{profile}\n\nJOB:\n{job['title']} at {job['company']}\n\n{job['description'][:6000]}",
                system=system,
            )
            path.write_text(letter, encoding="utf-8")
            print(f"[write_letters] saved {path.name}")
        made.append(str(path))
    return {"letters": made}


def node_fill_forms(state):
    print("\n[fill_forms] opening each top job and filling the form...")
    profile = parse_profile()
    if not profile:
        print("[fill_forms] profile.txt is empty or missing. Stop.")
        return {"filled": []}

    session = get_session()
    prepared = []
    for job in state["top"]:
        print(f"\n[fill_forms] -> {job['title']} @ {job['company']}")
        letter = ""
        for path in state["letters"]:
            if job["company"].split()[0].lower() in Path(path).name.lower():
                letter = Path(path).read_text(encoding="utf-8")
                break
        try:
            page = session.open_job(job["url"])
            why = session.blocked_reason(page)
            if why:
                # Stop here and wait. You sign in on the bot's screen.
                if not session.pause_for_user(page, why, job["url"]):
                    break
                page = session.open_job(job["url"])
            page = session.click_apply(page)
            status, detail = session.fill_steps(page, profile, letter)
            if status == "ready":
                session.pages[job["url"]] = page
                prepared.append(job)
                print("[fill_forms] form filled. Waiting for your submit (or auto-submit).")
            elif status == "blocked":
                print(f"[fill_forms] stopped at {detail} and could not continue.")
                break
            else:
                print(f"[fill_forms] could not reach the Submit screen: {detail}")
                print("[fill_forms] Look at the browser page, then update the selectors in forms.py.")
        except Exception as exc:
            print(f"[fill_forms] error on {job['title']}: {exc}")
    return {"filled": [j["url"] for j in prepared]}


def node_submit(state):
    if config.SAFE_MODE or not config.AUTO_SUBMIT:
        print("\n[submit] SAFE MODE: not submitting. The forms stay open for you.")
        print("[submit] Review each tab and click Submit yourself.")
        return {"submitted": 0}

    print("\n[submit] WARNING: auto-submit is ON. Indeed's rules ban this.")
    print("[submit] Your Indeed account can be closed. Set SAFE_MODE = True to stop.")
    session = get_session()
    cap = config.DAILY_SUBMIT_CAP
    done = 0
    for job in state["top"]:
        if done >= cap:
            print(f"[submit] daily cap reached ({cap}). Stop.")
            break
        if job["url"] not in state["filled"]:
            continue
        page = session.pages.get(job["url"])
        if page is None:
            print(f"[submit] no open form for {job['title']}, skip.")
            continue
        status, detail = session.click_submit(page)
        if status == "submitted":
            mark(job["url"], "applied")
            done += 1
            print(f"[submit] submitted: {job['title']} @ {job['company']}")
        elif status == "blocked":
            print(f"[submit] stopped at {detail} and could not continue.")
            break
        else:
            print(f"[submit] could not submit {job['title']}: {detail}")
    return {"submitted": done}


def after_score(state):
    return "write_letters" if state["top"] else END


def after_fill(state):
    if config.SAFE_MODE or not config.AUTO_SUBMIT or not state["filled"]:
        return END
    return "submit"


def build_graph():
    builder = StateGraph(BotState)
    builder.add_node("collect", node_collect)
    builder.add_node("score", node_score)
    builder.add_node("write_letters", node_write_letters)
    builder.add_node("fill_forms", node_fill_forms)
    builder.add_node("submit", node_submit)

    builder.add_edge(START, "collect")
    builder.add_edge("collect", "score")
    builder.add_conditional_edges("score", after_score, ["write_letters", END])
    builder.add_edge("write_letters", "fill_forms")
    builder.add_conditional_edges("fill_forms", after_fill, ["submit", END])
    builder.add_edge("submit", END)
    return builder.compile()


if __name__ == "__main__":
    ask_user()

    print("\nOpen http://localhost:6080/vnc.html in your browser now.")
    print("That page is the bot's screen. A Chrome window opens there during the run.")
    try:
        input("Press Enter here when that page is open: ")
    except EOFError:
        pass

    graph = build_graph()
    try:
        result = graph.invoke(
            {
                "collected": 0,
                "scored": 0,
                "top": [],
                "letters": [],
                "filled": [],
                "submitted": 0,
                "searches": config.SEARCHES,
                "max_per_run": config.MAX_PER_RUN,
            }
        )
    finally:
        close_session()

    print("\n=== Result ===")
    print("collected:", result["collected"], " scored:", result["scored"])
    print("top jobs:", len(result["top"]), " letters:", len(result["letters"]))
    print("filled:", len(result["filled"]), " submitted:", result["submitted"])
    total, scored, applied = summary()
    print(f"database: {total} jobs, {scored} scored, {applied} applied")
