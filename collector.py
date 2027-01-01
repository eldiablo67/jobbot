"""Step 1 and 2: open Indeed in a real browser, collect job posts, save them."""

import json
import random
import re
import time
import urllib.parse

from playwright.sync_api import sync_playwright

import config
import guard
import llm
from db import init_db, upsert_job

BASE = "https://www.indeed.com"


def search_url(keywords, location):
    return (
        f"{BASE}/jobs?q={urllib.parse.quote_plus(keywords)}"
        f"&l={urllib.parse.quote_plus(location)}"
    )


def wait(a=1.5, b=3.5):
    time.sleep(random.uniform(a, b))


WHAT_BOXES = [
    "input#text-input-what",
    "input[id*='text-input-what']",
    "input[name='q']",
    "input[aria-label*='what' i]",
    "input[aria-label*='job title' i]",
    "input[placeholder*='job title' i]",
    "input[placeholder*='what' i]",
    "input[type='search']",
]

WHERE_BOXES = [
    "input#text-input-where",
    "input[id*='text-input-where']",
    "input[name='l']",
    "input[aria-label*='where' i]",
    "input[placeholder*='city' i]",
    "input[placeholder*='location' i]",
]


def first_visible(page, selectors):
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.count() and el.is_visible():
                return el
        except Exception:
            continue
    return None


def type_in_search_bar(page, keywords, location):
    """Type the job and place into Indeed's search boxes and press Enter."""
    what = first_visible(page, WHAT_BOXES)
    where = first_visible(page, WHERE_BOXES)
    if what is None:
        # Last try: use the first visible text boxes on the page.
        boxes = page.locator("input[type='text'], input[type='search'], input:not([type])")
        visible = []
        for i in range(boxes.count()):
            try:
                box = boxes.nth(i)
                if box.is_visible():
                    visible.append(box)
            except Exception:
                continue
        if not visible:
            return False
        what = visible[0]
        if where is None and len(visible) > 1:
            where = visible[1]
    try:
        what.click()
        what.fill("")
        what.type(keywords, delay=35)
        if where is not None:
            where.click()
            where.fill("")
            if location:
                where.type(location, delay=35)
        wait(0.6, 1.4)
        if where is not None and location:
            where.press("Enter")
        else:
            what.press("Enter")
        return True
    except Exception as exc:
        print(f"  could not use the search bar: {exc}")
        return False


def do_search(page, keywords, location):
    """Open Indeed and search from the search bar. Return the results page URL.

    Falls back to the search link if the bar is missing. Returns None if the
    user stopped at a block screen.
    """
    search = search_url(keywords, location)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    wait(2, 4)
    why = blocked_reason(page)
    if why:
        if not ask_user_to_unblock(page, why, page.url):
            return None

    if type_in_search_bar(page, keywords, location):
        wait(3, 5)
        why = blocked_reason(page)
        if why:
            if not ask_user_to_unblock(page, why, page.url):
                return None
        if job_links(page) or "/jobs" in page.url or "viewjob" in page.url:
            print(f"  searched from the search bar (site: {site_base(page)})")
            return page.url
        print("  search bar did not show job results. Trying the search link...")
    else:
        print("  could not find the search bar. Trying the search link...")

    page.goto(search, wait_until="domcontentloaded")
    wait(2, 4)
    why = blocked_reason(page)
    if why:
        if not ask_user_to_unblock(page, why, search):
            return None
    return page.url


def blocked_reason(page):
    """Return why the page needs you, or None if it looks fine."""
    return guard.needs_you(page)


def ask_user_to_unblock(page, why, url=None):
    """Keep the browser open and let the user log in or solve the check by hand."""
    return guard.pause_for_user(page, why, url)


LINK_SELECTORS = [
    "a[href*='viewjob']",
    "a[href*='jk=']",
    "a.jobtitle",
    "a.tapItem",
    "a[data-testid='job-title']",
    "h2 a",
]


def site_base(page):
    """Use the same Indeed site the page is on (for example ca.indeed.com)."""
    try:
        parts = urllib.parse.urlparse(page.url)
        if parts.scheme in ("http", "https") and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    except Exception:
        pass
    return BASE


def full_link(href, base=BASE):
    if not href:
        return None
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return base + href
    return None


def page_text(page, limit=500):
    try:
        text = page.locator("body").inner_text(timeout=5000)
    except Exception:
        return ""
    return " ".join(text.split())[:limit]


def job_key(url):
    match = re.search(r"[?&]jk=([^&#]+)", url or "")
    return match.group(1) if match else None


def canonical_job_url(url, base):
    """Drop tracking junk and keep a clean job link on the same Indeed site."""
    key = job_key(url)
    if key:
        return f"{base}/viewjob?jk={key}"
    return url


def is_job_link(url):
    """Keep only links to a real job post. Drop salary pages, log in, ads."""
    if not url:
        return False
    low = url.lower()
    bad = (
        "secure.indeed.com",
        "/auth",
        "/login",
        "/career/",
        "/salaries",
        "/cmp/",
        "/rc/clk",
        "/pagead/",
    )
    if any(part in low for part in bad):
        return False
    return "viewjob" in low or re.search(r"[?&]jk=", low) is not None


def job_links(page):
    base = site_base(page)
    found = []
    seen = set()
    for sel in LINK_SELECTORS:
        try:
            links = page.locator(sel)
            count = links.count()
        except Exception:
            continue
        for i in range(count):
            try:
                full = full_link(links.nth(i).get_attribute("href"), base)
            except Exception:
                continue
            if not (full and is_job_link(full)):
                continue
            link = canonical_job_url(full, base)
            key = job_key(link) or link
            if key in seen:
                continue
            seen.add(key)
            found.append(link)
    if not found:
        # Job cards may have the job id in a data attribute only.
        try:
            cards = page.locator("[data-jk]")
            for i in range(min(cards.count(), 30)):
                jk = cards.nth(i).get_attribute("data-jk")
                if jk and jk not in seen:
                    seen.add(jk)
                    found.append(f"{base}/viewjob?jk={jk}")
        except Exception:
            pass
    return found


def link_candidates(page, limit=60):
    """Every link on the page as (text, url). Gemini looks at this when stuck."""
    base = site_base(page)
    out = []
    seen = set()
    try:
        anchors = page.locator("a[href]")
        for i in range(min(anchors.count(), 200)):
            a = anchors.nth(i)
            try:
                href = full_link(a.get_attribute("href"), base)
                if not href or href.startswith("javascript"):
                    continue
                text = " ".join((a.inner_text() or "").split())[:90]
            except Exception:
                continue
            key = canonical_job_url(href, base) if is_job_link(href) else href
            if key in seen:
                continue
            seen.add(key)
            out.append((text or "(no text)", key))
            if len(out) >= limit:
                break
    except Exception:
        pass
    return out


def ai_pick_links(page):
    """When the fixed rules find nothing, let Gemini choose the job links."""
    pairs = link_candidates(page)
    if not pairs:
        return []
    options = [f"{text} | {url}" for text, url in pairs]
    picks = llm.pick(
        "This is an Indeed search results page. Pick the links that open one job "
        "post (the job title links). Do not pick ads, company pages, sign-in, "
        "filters, or 'see more' links.",
        options,
    )
    chosen = []
    for i in picks:
        url = pairs[i][1]
        if url not in chosen:
            chosen.append(url)
    return chosen


DESCRIPTION_SELECTORS = [
    "#jobDescriptionText",
    "[data-testid='jobDescription']",
    "[data-testid='jobsearch-JobComponent-description']",
    "div.jobsearch-jobDescriptionText",
    "[class*='jobDescription']",
]

TITLE_SELECTORS = [
    "h1[data-testid='jobsearch-JobInfoHeader-title']",
    "h1.jobsearch-JobInfoHeader-title",
    "[data-testid='jobsearch-JobInfoHeader-title']",
    "[data-testid='jobTitle']",
    "h1",
    "h2.jobsearch-JobInfoHeader-title",
    "[class*='JobInfoHeader-title']",
]

COMPANY_SELECTORS = [
    "[data-testid='inlineHeader-companyName'] a",
    "[data-testid='inlineHeader-companyName']",
    "[data-testid='company-name']",
    "[data-testid='companyName']",
    ".jobsearch-InlineCompanyRating-companyHeader a",
    ".jobsearch-InlineCompanyRating-companyHeader",
    "[class*='companyName']",
]

# Parts of a job page that hold only this job (not the other job cards).
TEXT_CONTAINERS = [
    "#jobsearch-ViewJobLayout-jobDisplay",
    "[data-testid='jobview']",
    ".jobsearch-RightPane",
    ".jobsearch-JobComponent",
    "#mosaic-jobFullView-desktop",
    "main",
]


def clean_text(value):
    return " ".join((value or "").split()).strip()


def first_text(page, selectors):
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.count():
                text = clean_text(el.inner_text())
                if text:
                    return text
        except Exception:
            continue
    return ""


def title_from_page_title(page):
    """Indeed page titles look like 'Job Title - Company - Indeed'."""
    try:
        raw = clean_text(page.title())
    except Exception:
        return "", ""
    raw = re.sub(r"\s*[\|\-\u2013\u2014]\s*Indeed.*$", "", raw, flags=re.I).strip()
    parts = [p.strip() for p in re.split(r"\s+[-\u2013\u2014|]\s+", raw) if p.strip()]
    if not parts:
        return "", ""
    if parts[0].lower() in ("not found", "indeed", "jobs", "job search", "search results"):
        return "", ""
    title = parts[0]
    company = parts[1] if len(parts) > 1 else ""
    return title, company


def ai_job_header(text):
    """Ask Gemini for the job title and company from the top of the job page."""
    try:
        data = llm.ask_json(
            "Here is the text from the top of an Indeed job page:\n\n"
            + text[:2500]
            + "\n\nReply with only JSON: "
            '{"title": "job title", "company": "company name"}',
            system=(
                "You read an Indeed job page and return the job title and company. "
                "Use only text from the page. Use empty strings if they are not there."
            ),
        )
    except Exception as exc:
        print(f"  [ai] could not read the job title: {exc}")
        return "", ""
    title = clean_text(str(data.get("title", "")))
    company = clean_text(str(data.get("company", "")))
    return title, company


def read_job(page):
    title = first_text(page, TITLE_SELECTORS)
    company = first_text(page, COMPANY_SELECTORS)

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

    if not description:
        # Last try: use the page text, but not if it is a block or 404 page.
        # First look in the part of the page that holds only this job.
        text = ""
        for sel in TEXT_CONTAINERS:
            try:
                el = page.locator(sel).first
                if el.count():
                    candidate = clean_text(el.inner_text())
                    if len(candidate) > 400:
                        text = candidate[:6000]
                        break
            except Exception:
                continue
        if not text:
            text = page_text(page, 6000)
        low = text.lower()
        bad = (
            "we can't find this page",
            "this page doesn't exist",
            "just a moment",
            "verify you are human",
            "captcha",
        )
        if len(text) > 400 and not any(part in low for part in bad):
            description = text

    if not title or not company:
        t2, c2 = title_from_page_title(page)
        title = title or t2
        company = company or c2
    if (not title or not company) and description:
        # Fixed names did not match the page. Gemini reads the top of the page.
        t3, c3 = ai_job_header(page_text(page, 2500))
        title = title or t3
        company = company or c3

    return title or "unknown", company or "unknown", description


def open_job_post(page, link):
    """Go to one job link and read it. Returns (title, company, description).

    Returns (None, None, None) if the user stopped at a block screen.
    """
    page.goto(link, wait_until="domcontentloaded")
    wait(2, 4)

    why = blocked_reason(page)
    if why:
        if not ask_user_to_unblock(page, why, link):
            return None, None, None

    try:
        page.wait_for_selector(
            "#jobDescriptionText, [data-testid='jobDescription'], "
            "[class*='jobDescription']",
            timeout=6000,
        )
    except Exception:
        pass

    return read_job(page)


def save_job(page, link, saved, limit):
    """Try one link. Return the new saved count."""
    print(f"  open: {link}")
    title, company, description = open_job_post(page, link)
    if title is None:
        return None
    if not description:
        print("  skip: no description found")
        print(f"    address: {page.url}")
        print(f"    title: {page.title()}")
        print(f"    text: {page_text(page, 300)}")
        return saved
    upsert_job(link, title, company, description)
    saved += 1
    print(f"  [{saved}] {title} @ {company}")
    wait(2, 5)
    return saved


def collect(max_jobs=None, searches=None):
    """Collect job posts and save them to jobs.db. Returns the number saved."""
    limit = max_jobs or config.MAX_PER_RUN
    searches = searches or config.SEARCHES
    init_db()
    config.unlock_profile()
    saved = 0

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            config.PROFILE_DIR,
            headless=config.HEADLESS,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            for keywords, location in searches:
                before = saved
                print(f"Search: {keywords!r} in {location!r}")
                search = do_search(page, keywords, location)
                if search is None:
                    return saved

                links = job_links(page)
                if not links:
                    # The page may still be loading. Wait and look once more.
                    wait(3, 5)
                    links = job_links(page)
                print(f"  found {len(links)} job links (site: {site_base(page)})")
                if not links:
                    print(f"  page address: {page.url}")
                    print(f"  page title: {page.title()}")
                    print(f"  page text: {page_text(page)}")

                for link in links:
                    if saved >= limit:
                        break
                    result = save_job(page, link, saved, limit)
                    if result is None:
                        return saved
                    saved = result

                if saved == before and saved < limit:
                    # Fixed rules found no good job. Let Gemini look at the page.
                    print("  [ai] no job saved from fixed rules. Asking Gemini...")
                    page.goto(search, wait_until="domcontentloaded")
                    wait(2, 4)
                    picked = ai_pick_links(page)
                    print(f"  [ai] Gemini picked {len(picked)} link(s)")
                    for link in picked:
                        if saved >= limit:
                            break
                        if link in links:
                            continue
                        result = save_job(page, link, saved, limit)
                        if result is None:
                            return saved
                        saved = result
        finally:
            ctx.close()

    return saved


if __name__ == "__main__":
    count = collect()
    print(f"Done. Saved/updated {count} job post(s).")
