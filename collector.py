"""Step 1 and 2: open Indeed in a real browser, collect job posts, save them."""

import json
import random
import re
import time
import urllib.parse

from playwright.sync_api import sync_playwright

import config
from db import init_db, upsert_job

BASE = "https://www.indeed.com"


def search_url(keywords, location):
    return (
        f"{BASE}/jobs?q={urllib.parse.quote_plus(keywords)}"
        f"&l={urllib.parse.quote_plus(location)}"
    )


def wait(a=1.5, b=3.5):
    time.sleep(random.uniform(a, b))


def blocked_reason(page):
    """Return why the page needs you, or None if it looks fine."""
    url = page.url.lower()
    if "/login" in url or "/auth" in url:
        return "login page"
    try:
        body = page.locator("body").inner_text(timeout=5000)[:3000].lower()
    except Exception:
        return None
    for word in ("captcha", "verify you are human", "unusual traffic", "security check"):
        if word in body:
            return word
    return None


def ask_user_to_unblock(page, why, url=None):
    """Keep the browser open and let the user log in or solve the check by hand."""
    while True:
        print(f"PAUSED: hit {why}.")
        print("Look at the bot's screen: http://localhost:6080/vnc.html")
        print("Log in to Indeed (or solve the check) on that screen by hand.")
        try:
            input("Then press Enter here to continue: ")
        except EOFError:
            return False
        if url:
            page.goto(url, wait_until="domcontentloaded")
        wait(2, 4)
        why = blocked_reason(page)
        if not why:
            print("Good, we are in. Continuing...")
            return True


LINK_SELECTORS = [
    "a[href*='viewjob']",
    "a[href*='jk=']",
    "a.jobtitle",
    "a.tapItem",
    "a[data-testid='job-title']",
    "h2 a",
]


def full_link(href):
    if not href:
        return None
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return BASE + href
    return None


def page_text(page, limit=500):
    try:
        text = page.locator("body").inner_text(timeout=5000)
    except Exception:
        return ""
    return " ".join(text.split())[:limit]


def job_links(page):
    found = []
    for sel in LINK_SELECTORS:
        try:
            links = page.locator(sel)
            count = links.count()
        except Exception:
            continue
        for i in range(count):
            try:
                full = full_link(links.nth(i).get_attribute("href"))
            except Exception:
                continue
            if full and full not in found:
                found.append(full)
    if not found:
        # Job cards may have the job id in a data attribute only.
        try:
            cards = page.locator("[data-jk]")
            for i in range(min(cards.count(), 30)):
                jk = cards.nth(i).get_attribute("data-jk")
                if jk:
                    full = f"{BASE}/viewjob?jk={jk}"
                    if full not in found:
                        found.append(full)
        except Exception:
            pass
    return found


DESCRIPTION_SELECTORS = [
    "#jobDescriptionText",
    "[data-testid='jobDescription']",
    "[data-testid='jobsearch-JobComponent-description']",
    "div.jobsearch-jobDescriptionText",
    "[class*='jobDescription']",
]


def read_job(page):
    title_el = page.locator("h1").first
    title = title_el.inner_text().strip() if title_el.count() else "unknown"

    company_el = page.locator(
        "[data-testid='inlineHeader-companyName'], [data-testid='company-name']"
    ).first
    company = company_el.inner_text().strip() if company_el.count() else "unknown"

    description = ""
    for sel in DESCRIPTION_SELECTORS:
        try:
            el = page.locator(sel).first
            if el.count():
                description = el.inner_text().strip()
                if description:
                    break
        except Exception:
            continue

    if not description:
        # The text may sit in the page's embedded data instead.
        try:
            html = page.content()
            match = re.search(r'"jobDescription"\s*:\s*"((?:[^"\\]|\\.)*)"', html)
            if match:
                text = json.loads('"' + match.group(1) + '"')
                description = " ".join(re.sub(r"<[^>]+>", " ", text).split())
        except Exception:
            pass

    return title, company, description


def collect(max_jobs=None, searches=None):
    """Collect job posts and save them to jobs.db. Returns the number saved."""
    limit = max_jobs or config.MAX_PER_RUN
    searches = searches or config.SEARCHES
    init_db()
    saved = 0

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            config.PROFILE_DIR,
            headless=config.HEADLESS,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            for keywords, location in searches:
                print(f"Search: {keywords!r} in {location!r}")
                page.goto(search_url(keywords, location), wait_until="domcontentloaded")
                wait(2, 4)

                why = blocked_reason(page)
                if why:
                    if not ask_user_to_unblock(page, why, page.url):
                        return saved

                links = job_links(page)
                if not links:
                    # The page may still be loading. Wait and look once more.
                    wait(3, 5)
                    links = job_links(page)
                print(f"  found {len(links)} job links")
                if not links:
                    print(f"  page address: {page.url}")
                    print(f"  page title: {page.title()}")
                    print(f"  page text: {page_text(page)}")
                    print("  No job links. Look at the bot's screen to see why.")

                for link in links:
                    if saved >= limit:
                        break
                    page.goto(link, wait_until="domcontentloaded")
                    wait(2, 4)

                    why = blocked_reason(page)
                    if why:
                        if not ask_user_to_unblock(page, why, link):
                            return saved

                    try:
                        page.wait_for_selector(
                            "#jobDescriptionText, [data-testid='jobDescription'], "
                            "[class*='jobDescription']",
                            timeout=6000,
                        )
                    except Exception:
                        pass

                    title, company, description = read_job(page)
                    if not description:
                        print("  skip: no description found")
                        print(f"    address: {page.url}")
                        print(f"    title: {page.title()}")
                        print(f"    text: {page_text(page, 300)}")
                        continue

                    upsert_job(link, title, company, description)
                    saved += 1
                    print(f"  [{saved}] {title} @ {company}")
                    wait(2, 5)
        finally:
            ctx.close()

    return saved


if __name__ == "__main__":
    count = collect()
    print(f"Done. Saved/updated {count} job post(s).")
