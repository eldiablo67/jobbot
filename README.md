# jobbot

A small job-search agent. It opens Indeed in a real browser, saves job posts,
scores how well each one fits you, and (next step) fills the form.

There are two versions:

- `bot.py` — plain Python, Ollama model. Safe mode on. Good for learning the basics.
- `graph_bot.py` — the same jobbot as a **LangGraph** graph, using Gemini.

## Important warning

Indeed's rules ban bots that submit applications for you. Your account can be
closed and you can lose your resume, history, and messages.

- `SAFE_MODE = True` in `config.py` stops before submit.
- The graph is set to `SAFE_MODE = False` because you asked for auto-submit.
  Set it to `True` to make the bot stop before submit.

## Get the bot and updates from GitHub

```
cd ~/Desktop
git clone https://github.com/eldiablo67/jobbot.git
cd ~/Desktop/jobbot
```

Later, to get the newest files:

```
cd ~/Desktop/jobbot
git pull
```

Your `profile.txt`, `browser_profile/`, `jobs.db`, and `letters/` stay on your Mac.
Git ignores them.

## Setup (Mac)

1. Install Python 3.11 or newer.
2. Install the packages:
   `pip install -r requirements.txt`
   `playwright install chromium`
3. Get a free Gemini key from https://aistudio.google.com/apikey and save it
   in a file named `gemini_key.txt` in the jobbot folder:
   `echo "your-key" > gemini_key.txt`
   (Or run `export GEMINI_API_KEY="your-key"`.)
4. Fill in `profile.txt` with your details and resume text.
5. Change `SEARCHES` in `config.py` to the jobs and places you want.

## Run the LangGraph version

```
python graph_bot.py
```

It first asks you in the terminal for your details, then for the run:

- Years of experience, skills, past jobs, education, work rights, and what kind of job you want. Press Enter to keep the saved value. The answers are saved in `profile.txt`.
  Your name, email, phone, and city are not asked. Indeed fills them on the form from your Indeed profile.
- What jobs do you want? (like 'python developer')
- Where? (city or 'Remote')
- Do you want another job type too?
- How many jobs to collect this run?
- How many top jobs to apply to?
- Resume file? Type its name if it is in the jobbot folder, or a full path. Press Enter to use the resume saved in your Indeed account.
- Should the bot click Submit by itself? (default is no)

Then the graph runs these nodes: `collect` -> `score` -> `write_letters` ->
`fill_forms` -> `submit`.

You can still edit `SEARCHES` in `config.py`. The answers you type replace it
for that run only.

- On the first run a browser opens. Log in to Indeed by hand once. The bot
  reuses that login from `browser_profile/`.
- If it hits a login page, captcha, or security check, it stops and prints why.
- Cover letters are saved in the `letters/` folder.

## Run with Docker (no Python on your Mac)

You need Docker Desktop installed and running.

1. Put the `jobbot` folder on your Desktop. The bot asks for your details and resume when it starts.
3. In Terminal:

```
cd ~/Desktop/jobbot
docker build -t jobbot .
docker run --rm -it -p 6080:6080 -v "$PWD":/app jobbot
```

Your Gemini key is saved in `gemini_key.txt` in the jobbot folder, so you do not need `-e GEMINI_API_KEY=...` each time.
`gemini_key.txt` is on your Mac only and is not saved to GitHub.

4. Open http://localhost:6080/vnc.html in Safari or Chrome. That page shows the bot's screen.
5. Log in to Indeed by hand once in that page, and solve any captcha.
6. The bot asks its questions in Terminal. Watch the screen in the browser page.

The browser login is saved in the `browser_profile` folder on your Mac, so the next run is already logged in.
Files the bot makes (`jobs.db`, `letters/`) also stay in the folder.

## How fill_forms and submit work

`forms.py` drives the browser for the apply step:

- Opens each top job in the same logged-in browser profile.
- Clicks the Apply button.
- Fills empty text fields from `profile.txt` and uploads `RESUME_PATH`.
- Clicks Continue/Next until the final Submit button shows, then stops.
- Stops with a message if it hits a login page, captcha, or security check.

`submit` clicks the final Submit button for each filled form, but only when
`SAFE_MODE = False` and `AUTO_SUBMIT = True`. It stops at `DAILY_SUBMIT_CAP`.
With `SAFE_MODE = True` the browser stays open on the Submit screen and you
click Submit yourself.

### If a step cannot find its button

Indeed changes page text often. Look at the browser page, then edit the text
lists at the top of `forms.py`:

- `APPLY_SELECTORS` - the Apply button.
- `CONTINUE_TEXTS` - the Continue/Next buttons.
- `SUBMIT_TEXTS` - the final Submit button.

### Profile fields it can fill

`profile.txt` keys it reads: `name`, `email`, `phone`, `location`, `zip`,
`years of experience`, `linkedin`, `website`, plus the cover letter text
for cover-letter fields and text areas.

Dropdowns, radio buttons, and checkboxes are not filled. Fill those by hand
or add code for them in `forms.py`.

## Files

- `graph_bot.py` — the LangGraph graph (new version).
- `llm.py` — Gemini helpers (`ask_text`, `ask_json`).
- `collector.py` — Playwright job collector.
- `db.py` — SQLite database and queries.
- `config.py` — search terms, modes, model name, caps.
- `matcher.py` — old Ollama scorer.
- `bot.py` — old plain-Python runner.
- `profile.txt` — your details and resume.
