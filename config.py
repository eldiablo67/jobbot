import os
from pathlib import Path

HERE = Path(__file__).parent

# What to search for. One tuple per search: (keywords, location)
SEARCHES = [
    ("python developer", "Remote"),
]

# Small number while you test. Raise it later.
MAX_PER_RUN = 5

# Which setup to use.
#
# SAFE_MODE = True  -> the bot fills the form and stops. You click submit.
# SAFE_MODE = False -> the bot may submit by itself.
#
# WARNING: Auto-submit on Indeed breaks Indeed's rules. Your account can be
# closed and you can lose your resume, history, and messages. You chose this.
# Set SAFE_MODE = True to stop before submit again.
SAFE_MODE = False

# Set to False and the graph stops before the submit node.
AUTO_SUBMIT = True

# Max applications per run. Keep it small.
DAILY_SUBMIT_CAP = 20

# Gemini free key. Two ways to save it:
#   1) Put the key in a file named gemini_key.txt next to this file.
#   2) Or set it in your terminal: export GEMINI_API_KEY="your-key"
def _get_key():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    key_file = HERE / "gemini_key.txt"
    if key_file.exists():
        return key_file.read_text().strip()
    return ""


GEMINI_API_KEY = _get_key()
# Backup model name. The bot asks Google for the best model your key can use
# and switches to another one if Google says a model is gone.
GEMINI_MODEL = "gemini-3.5-flash-lite"

# Local model name (used by the old matcher.py). Install: ollama pull qwen3:4b
MODEL = "qwen3:4b"

# Only jobs at or above this score go on to a letter and a form.
MIN_SCORE = 60
MAX_TOP = 5

# Browser profile folder. You log in to Indeed once by hand in this browser.
PROFILE_DIR = str(HERE / "browser_profile")


def unlock_profile():
    """Remove old lock files the browser leaves when a run stops or a container dies.

    The browser puts a lock file in the profile folder. If an old run left it
    there, the next run fails with "profile appears to be in use".
    """
    import socket

    lock = os.path.join(PROFILE_DIR, "SingletonLock")
    stale = True
    try:
        if os.path.islink(lock):
            host, _, pid = os.readlink(lock).rpartition("-")
            if (
                host == socket.gethostname()
                and pid.isdigit()
                and os.path.exists("/proc/" + pid)
            ):
                stale = False
    except OSError:
        pass
    if not stale:
        return
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        path = os.path.join(PROFILE_DIR, name)
        try:
            if os.path.lexists(path):
                os.unlink(path)
        except OSError:
            pass

# Set to True to run the browser hidden. Keep False at first so you can see it work.
HEADLESS = False

PROFILE_PATH = HERE / "profile.txt"
KEY_FILE = HERE / "gemini_key.txt"

# Your resume file to upload on the form. Put the file here and use its name.
# PDF or DOCX. Example: HERE / "resume.pdf"
RESUME_PATH = HERE / "resume.pdf"

# How many Continue/Next steps to click before stopping.
MAX_APPLY_STEPS = 6
