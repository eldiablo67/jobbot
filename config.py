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

# Gemini free key. Set it in your terminal:
#   export GEMINI_API_KEY="your-key"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.5-flash"

# Local model name (used by the old matcher.py). Install: ollama pull qwen3:4b
MODEL = "qwen3:4b"

# Only jobs at or above this score go on to a letter and a form.
MIN_SCORE = 60
MAX_TOP = 5

# Browser profile folder. You log in to Indeed once by hand in this browser.
PROFILE_DIR = str(HERE / "browser_profile")

# Set to True to run the browser hidden. Keep False at first so you can see it work.
HEADLESS = False

PROFILE_PATH = HERE / "profile.txt"

# Your resume file to upload on the form. Put the file here and use its name.
# PDF or DOCX. Example: HERE / "resume.pdf"
RESUME_PATH = HERE / "resume.pdf"

# How many Continue/Next steps to click before stopping.
MAX_APPLY_STEPS = 6
