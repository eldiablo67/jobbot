"""Browser actions for the apply form: open the job, click Apply, fill fields, submit.

Selectors live in config.py. Indeed changes its pages often, so if a step does
not find its button, print what you see in the browser and update the selector.
"""

import random
import time

from playwright.sync_api import sync_playwright

import config
import guard
import llm

CONTINUE_TEXTS = [
    "Continue",
    "Next",
    "Save and continue",
    "Review your application",
    "Review",
]
SUBMIT_TEXTS = [
    "Submit your application",
    "Submit application",
    "Submit",
]
APPLY_SELECTORS = [
    "button#indeedApplyButton",
    "a#indeedApplyButton",
    "button:has-text('Apply now')",
    "a:has-text('Apply now')",
    "button:has-text('Apply on company site')",
    "a:has-text('Apply on company site')",
    "button:has-text('Apply')",
    "a:has-text('Apply')",
]

def wait(a=1.0, b=2.5, verbose=True):
    time.sleep(random.uniform(a, b))


def parse_profile():
    """Read profile.txt lines like 'Email: me@example.com' into a dict."""
    fields = {}
    if not config.PROFILE_PATH.exists():
        return fields
    for line in config.PROFILE_PATH.read_text(encoding="utf-8").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()
            if key and value:
                fields[key] = value
    return fields


def value_for(hint, profile, letter):
    """Pick a profile value for a form field from its label/name/placeholder."""
    h = hint.lower()
    name = profile.get("name", "")
    parts = name.split(" ", 1)

    if any(w in h for w in ("first name", "given name")):
        return parts[0] if parts else ""
    if any(w in h for w in ("last name", "family name", "surname")):
        return parts[1] if len(parts) > 1 else ""
    if "email" in h:
        return profile.get("email", "")
    if "phone" in h or "mobile" in h:
        return profile.get("phone", "")
    if "linkedin" in h:
        return profile.get("linkedin", "")
    if any(w in h for w in ("website", "portfolio", "github")):
        return profile.get("website", "")
    if "cover letter" in h or "why are you" in h or "why do you" in h:
        return letter
    if "years" in h:
        return profile.get("years of experience", "")
    if any(w in h for w in ("city", "location", "where are you located")):
        return profile.get("location", "")
    if "zip" in h or "postal" in h:
        return profile.get("zip", "")
    if "resume" in h or "cv" in h:
        return letter
    if h in ("name",) or "full name" in h or "your name" in h:
        return name
    return ""


class FormsSession:
    """One browser session shared by fill_forms and submit."""

    def __init__(self):
        self._pw = None
        self.ctx = None
        self.pages = {}  # job url -> page

    def start(self):
        if self.ctx is not None:
            return
        config.unlock_profile()
        self._pw = sync_playwright().start()
        self.ctx = self._pw.chromium.launch_persistent_context(
            config.PROFILE_DIR,
            headless=config.HEADLESS,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        wait(1, 2)

    def close(self):
        try:
            if self.ctx:
                self.ctx.close()
        finally:
            if self._pw:
                self._pw.stop()
            self.ctx = None
            self._pw = None
            self.pages = {}

    def blocked_reason(self, page):
        return guard.needs_you(page)

    def pause_for_user(self, page, why, reload_url=None):
        """Wait while you log in or solve a captcha on the bot's screen."""
        return guard.pause_for_user(page, why, reload_url)

    def open_job(self, url):
        self.start()
        page = self.ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        wait(1.5, 3)
        why = self.blocked_reason(page)
        if why:
            self.pause_for_user(page, why, url)
        return page

    def click_apply(self, page):
        """Click the Apply button. Return the tab where the form opened."""
        for sel in APPLY_SELECTORS:
            try:
                btn = page.locator(sel).first
                if btn.count() and btn.is_visible():
                    old_count = len(self.ctx.pages)
                    btn.click()
                    wait(2, 4)
                    target = self.ctx.pages[-1] if len(self.ctx.pages) > old_count else page
                    why = self.blocked_reason(target)
                    if why:
                        # A sign-in window opened. Wait here until you sign in.
                        if not self.pause_for_user(target, why):
                            return target
                        why = self.blocked_reason(target)
                        if why:
                            return target
                    return target
            except Exception:
                continue
        # Fixed selectors did not match. Ask Gemini which button opens the form.
        btn = self._ai_button(page, "open the job application form (Apply)")
        if btn is not None:
            try:
                old_count = len(self.ctx.pages)
                btn.click()
                wait(2, 4)
                target = self.ctx.pages[-1] if len(self.ctx.pages) > old_count else page
                why = self.blocked_reason(target)
                if why:
                    if not self.pause_for_user(target, why):
                        return target
                    why = self.blocked_reason(target)
                    if why:
                        return target
                return target
            except Exception:
                pass
        return page

    def _ai_answers(self, questions, profile, letter):
        """Ask Gemini to answer form questions the fixed rules did not know."""
        numbered = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(questions))
        system = (
            "You help fill a job application form. Use only facts from the PROFILE "
            "and COVER LETTER. If the answer is not in them, use an empty string. "
            'Reply with only JSON like {"answers": ["...", ""]} in the same order.'
        )
        prompt = (
            f"PROFILE:\n{profile}\n\nCOVER LETTER:\n{letter[:2000]}\n\n"
            f"QUESTIONS:\n{numbered}"
        )
        try:
            data = llm.ask_json(prompt, system=system)
        except Exception as exc:
            print(f"  [ai] could not get answers: {exc}")
            return []
        answers = data.get("answers", [])
        if not isinstance(answers, list):
            answers = [answers]
        return [str(a).strip() if a is not None else "" for a in answers]

    def fill_page(self, page, profile, letter):
        """Fill every visible empty text field we can match."""
        filled = 0
        unfilled = []
        elements = page.locator("input, textarea")
        for i in range(elements.count()):
            el = elements.nth(i)
            try:
                if not el.is_visible() or el.is_disabled():
                    continue
                kind = (el.get_attribute("type") or "text").lower()
                if kind in ("file", "hidden", "submit", "button", "checkbox", "radio"):
                    if kind == "file":
                        if config.RESUME_PATH and config.RESUME_PATH.exists():
                            el.set_input_files(str(config.RESUME_PATH))
                            print("  [fill] uploaded resume")
                        else:
                            print("  [fill] no resume file. Expect the Indeed saved resume.")
                    continue
                if el.input_value().strip():
                    continue
                hint = " ".join(
                    filter(
                        None,
                        [
                            el.get_attribute("aria-label"),
                            el.get_attribute("placeholder"),
                            el.get_attribute("name"),
                            el.get_attribute("id"),
                        ],
                    )
                )
                try:
                    label_text = el.evaluate(
                        "e => e.labels ? Array.from(e.labels).map(l => l.innerText).join(' ') : ''"
                    )
                    hint = f"{hint} {label_text}"
                except Exception:
                    pass
                value = value_for(hint, profile, letter)
                if value:
                    el.fill(value)
                    filled += 1
                    print(f"  [fill] {hint.strip()[:60]!r} -> {value[:40]!r}")
                else:
                    unfilled.append((el, hint.strip()[:200]))
            except Exception as exc:
                print(f"  [fill] skipped one field: {exc}")

        if unfilled:
            print(f"  [ai] asking Gemini about {len(unfilled)} field(s)...")
            answers = self._ai_answers([h for _, h in unfilled], profile, letter)
            for (el, hint), answer in zip(unfilled, answers):
                if not answer:
                    continue
                try:
                    el.fill(answer)
                    filled += 1
                    print(f"  [ai] {hint[:60]!r} -> {answer[:40]!r}")
                except Exception as exc:
                    print(f"  [ai] could not fill {hint[:40]!r}: {exc}")
        return filled

    def _button(self, page, texts):
        for text in texts:
            loc = page.get_by_role("button", name=text)
            try:
                if loc.count() and loc.first.is_visible():
                    return loc.first
            except Exception:
                continue
        return None

    def _ai_button(self, page, goal):
        """When fixed button names do not match the page, ask Gemini which to click."""
        texts = []
        try:
            els = page.locator("button, a, [role='button'], input[type='submit']")
            for i in range(min(els.count(), 120)):
                el = els.nth(i)
                try:
                    if not el.is_visible():
                        continue
                    raw = el.inner_text() or el.get_attribute("value") or ""
                    text = " ".join(raw.split())[:80]
                except Exception:
                    continue
                if text and text not in texts:
                    texts.append(text)
        except Exception:
            pass
        if not texts:
            return None
        print("  [ai] asking Gemini which button to click...")
        picks = llm.pick(
            "You are filling a job application form on Indeed. Which button will "
            f"{goal}? Do not pick Apply (we are already in the form), sign in, "
            "back, or cancel.",
            texts,
        )
        for i in picks:
            text = texts[i]
            print(f"  [ai] Gemini picked: {text!r}")
            try:
                loc = page.get_by_role("button", name=text)
                if loc.count() and loc.first.is_visible():
                    return loc.first
            except Exception:
                pass
            try:
                loc = page.get_by_text(text, exact=True)
                if loc.count() and loc.first.is_visible():
                    return loc.first
            except Exception:
                pass
        return None

    def fill_steps(self, page, profile, letter):
        """Fill fields and click Continue/Next until the final Submit button shows."""
        for step in range(config.MAX_APPLY_STEPS):
            why = self.blocked_reason(page)
            if why:
                if not self.pause_for_user(page, why):
                    return ("blocked", why)
                why = self.blocked_reason(page)
                if why:
                    return ("blocked", why)

            self.fill_page(page, profile, letter)

            submit_btn = self._button(page, SUBMIT_TEXTS)
            if submit_btn is not None:
                return ("ready", None)

            cont = self._button(page, CONTINUE_TEXTS)
            if cont is None:
                cont = self._ai_button(page, "go to the next step of the application")
            if cont is None:
                return ("no_button", "no Continue/Next/Submit button found")
            cont.click()
            wait(1.5, 3)
        return ("too_many_steps", f"stopped after {config.MAX_APPLY_STEPS} steps")

    def click_submit(self, page):
        why = self.blocked_reason(page)
        if why:
            if not self.pause_for_user(page, why):
                return ("blocked", why)
            why = self.blocked_reason(page)
            if why:
                return ("blocked", why)
        btn = self._button(page, SUBMIT_TEXTS)
        if btn is None:
            btn = self._ai_button(page, "submit the completed job application")
        if btn is None:
            return ("no_button", "no Submit button found")
        btn.click()
        wait(2, 4)
        why = self.blocked_reason(page)
        if why:
            if not self.pause_for_user(page, why):
                return ("blocked", why)
            why = self.blocked_reason(page)
            if why:
                return ("blocked", why)
        return ("submitted", None)


_session = None


def get_session():
    global _session
    if _session is None:
        _session = FormsSession()
    return _session


def close_session():
    global _session
    if _session is not None:
        _session.close()
        _session = None
