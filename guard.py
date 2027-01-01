"""Detect login walls, captcha, and security checks. Pause and let you fix them.

When the bot hits one of these, it stops and waits. You log in or solve the
captcha on the bot's screen (http://localhost:6080/vnc.html), then press Enter
in Terminal. The bot checks again and continues.
"""

import random
import time
from pathlib import Path

CAPTCHA_SELECTORS = [
    "iframe[src*='captcha']",
    "iframe[title*='captcha' i]",
    "iframe[title*='challenge' i]",
    "[id*='captcha' i]",
    "[class*='captcha' i]",
    "iframe[src*='challenges.cloudflare.com']",
]

BLOCK_WORDS = (
    "captcha",
    "verify you are human",
    "are you a robot",
    "i'm not a robot",
    "confirm you are human",
    "human verification",
    "verify yourself",
    "press and hold",
    "unusual traffic",
    "security check",
    "checking if you are human",
    "performing security verification",
    "enter your password",
    "sign in to continue",
    "sign in to your indeed account",
    "sign in to your account",
    "sign in to apply",
    "forgot your password",
    "just a moment",
    "additional verification required",
    "troubleshooting cloudflare",
    "ray id",
)

BLOCK_TITLES = (
    "just a moment",
    "attention required",
    "security check",
    "access denied",
    "sign in",
)


def wait(a=1.0, b=2.5, verbose=True):
    time.sleep(random.uniform(a, b))


def needs_you(page):
    """Return why the page needs you, or None if it looks fine."""
    try:
        url = page.url.lower()
    except Exception:
        url = ""
    if "/login" in url or "/auth" in url or "/checkpoint" in url:
        return "login page"
    for sel in CAPTCHA_SELECTORS:
        try:
            el = page.locator(sel).first
            if el.count() and el.is_visible():
                return "captcha"
        except Exception:
            continue
    try:
        title = page.title().lower()
    except Exception:
        title = ""
    for word in BLOCK_TITLES:
        if word in title:
            return f"security check ({word})"
    try:
        body = page.locator("body").inner_text(timeout=5000)[:4000].lower()
    except Exception:
        return None
    for word in BLOCK_WORDS:
        if word in body:
            return word
    return None


def save_screen(page):
    """Save a picture of the bot's screen so you can drag it into the chat."""
    try:
        path = Path(__file__).parent / "paused.png"
        page.screenshot(path=str(path))
        print(f"Saved a picture of the bot's screen: {path}")
        print("Drag paused.png into the chat to show me what is on the screen.")
    except Exception:
        pass


def _why_still_blocked(page, tries=4):
    """Check again a few times. Cloudflare can need a few seconds to clear."""
    why = needs_you(page)
    for _ in range(tries):
        if not why:
            return None
        wait(2, 3)
        why = needs_you(page)
    return why


def _on_login_page(page):
    try:
        url = page.url.lower()
    except Exception:
        return False
    return "/login" in url or "/auth" in url or "/checkpoint" in url


def pause_for_user(page, why, reload_url=None):
    """Keep the browser open until you fix it on the bot's screen.

    reload_url: go back to this page only if you are still on a login page
    after you press Enter. On a captcha or security check, keep the page you
    passed. Reloading it would start a new check.
    Leave reload_url None on a form, so you keep the answers already typed.
    Returns True when the page looks fine, False if Terminal input is closed.
    """
    while True:
        print(f"PAUSED: hit {why}.")
        print("Look at the bot's screen: http://localhost:6080/vnc.html")
        print("Log in to Indeed or solve the captcha there by hand.")
        save_screen(page)
        try:
            input("Then press Enter here to continue: ")
        except EOFError:
            return False
        wait(2, 4)
        why = _why_still_blocked(page)
        if not why:
            print("Good, we are in. Continuing...")
            return True
        if reload_url and _on_login_page(page):
            # Login page is still open. Go back to the search or job page.
            try:
                page.goto(reload_url, wait_until="domcontentloaded")
            except Exception:
                pass
            wait(2, 4)
            why = _why_still_blocked(page)
            if not why:
                print("Good, we are in. Continuing...")
                return True
        print("Still blocked. Try again on the bot's screen.")
