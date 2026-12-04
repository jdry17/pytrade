import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import Dict, Optional
from urllib.parse import urlencode

import pandas as pd
from curl_cffi import requests as requests_cffi
from pytrade.net.glassdoor import _PagesShifted, _find_start_page
from pytrade.net.webdriver import element_exists
from pytrade.utils.collections import flatten
from pytrade.utils.retry import retry
from pytrade.utils.time import sleep

logger = logging.getLogger(__name__)

BASE_URL = "https://www.indeed.com"

PAGE_SIZE = 20

# company pages embed everything they show (and, on reviews pages, the full text
# the html hides behind a sign-in gate) as json in this script tag
INITIAL_DATA = re.compile(
    r'<script id="comp-initialData" type="application/json"[^>]*>(.*?)</script>', re.S)

# any search page will do for _get_cookies; only its cookies are wanted
COOKIE_URL = f"{BASE_URL}/companies/search?q=vera+bradley"

# present on a search page once it has loaded past Cloudflare's check
SEARCH_RESULTS = '[data-testid="CompaniesRowGroup"]'

# the element every Cloudflare Turnstile widget holds its hidden response in, as in
# pytrade.net.glassdoor
TURNSTILE_WIDGET = 'div:has(> input[name="cf-turnstile-response"])'

# fetches a page from the browser's page, and the json it embeds, as INITIAL_DATA
# matches it, so only that comes back over CDP rather than the whole page
FETCH_JS = """fetch({path}).then(async r => {{
    const body = await r.text();
    const m = body.match(/<script id="comp-initialData" type="application\\/json"[^>]*>([\\s\\S]*?)<\\/script>/);
    return JSON.stringify({{status: r.status, mitigated: r.headers.get("cf-mitigated"),
                            data: m ? m[1] : null}});
}})"""


class RateLimitError(RuntimeError):
    """Raised when Indeed blocks a request."""


class ChallengeError(RuntimeError):
    """Raised when Cloudflare answers a request with a challenge, which waiting doesn't clear, but solving one in a browser does."""


class TooManyReviewsError(RuntimeError):
    """Raised by get_reviews for a company with more reviews than its max_total_reviews."""


def solve_challenge(sb, url: str = COOKIE_URL, max_solves: int = 3,
                    click_delay: float = 3) -> int:
    """
    Opens url, a search page, in the browser, solving Cloudflare's challenge until it loads, and returns the solves it took.

    Once its requests are challenged, a browser that solves one can make about 8
    more before the next (2026-10) -- whether spaced 10s apart or sent at once, so
    the fastest way through a lot of requests is to send them back to back and
    solve whenever they're challenged. A solve takes about 8s, most of it Cloudflare
    verifying the click. The allowance is the browser's, not the IP's: a second
    browser on the same IP gets its own.

    click_delay is how long to wait once the widget is up before clicking it.
    """
    sb.open(url)
    solves = 0
    while True:
        # whichever is first, rather than waiting out a timeout for results that
        # won't come
        element_exists(sb, f"{SEARCH_RESULTS}, {TURNSTILE_WIDGET}", timeout=10)
        if sb.cdp.is_element_present(SEARCH_RESULTS):
            return solves
        if solves == max_solves:
            raise RuntimeError(f"Search page didn't load after {solves} challenge solves"
                               f" ({sb.cdp.get_title()!r})")
        # the widget shows "Verifying..." for a second or two before its checkbox,
        # and a click before then does nothing -- costing the 10s wait below. In
        # Cloudflare's iframe, so the page can't see when it's ready
        time.sleep(click_delay)
        sb.solve_captcha()
        solves += 1
        # the widget stays up for the ~5s Cloudflare takes to verify a click, so
        # without waiting for the results here the next pass would see it still
        # there and click again, failing in seconds
        element_exists(sb, SEARCH_RESULTS, timeout=10)


def _evaluate(sb, js: str, timeout: float = 60):
    """Evaluates js in the browser's page, awaiting it if it returns a promise."""
    return sb.cdp.loop.run_until_complete(asyncio.wait_for(
        sb.cdp.page.evaluate(js, await_promise=True), timeout))


def _fetch_in_page(sb, endpoint: str, params: Dict) -> Dict:
    """The json a company page at endpoint embeds, fetched from the browser's page, so with its cookies and fingerprint."""
    # the fetch is relative, so the page has to be on Indeed already
    if not sb.cdp.get_current_url().startswith(BASE_URL):
        solve_challenge(sb)
    path = f"{endpoint}?{urlencode(params)}"
    res = json.loads(_evaluate(sb, FETCH_JS.format(path=json.dumps(path))))
    if res["mitigated"] == "challenge":
        raise ChallengeError(f"Got {res['status']} challenge fetching {path}")
    if res["status"] in (403, 429):
        raise RateLimitError(f"Got {res['status']} fetching {path}")
    if res["status"] != 200 or res["data"] is None:
        raise RuntimeError(f"Got {res['status']} fetching {path}, with no data")
    return json.loads(res["data"])


def _get_cookies(sb, url: str = COOKIE_URL, max_attempts: int = 3, delay: float = 20) -> Dict:
    """
    Opens url, a search page, in the browser to pass Cloudflare, then returns its Indeed cookies.

    Cloudflare's clearance cookie is bound to the IP and user agent it was issued
    to, so requests sent with these must use the browser's user agent and exit
    through the same IP. It lasts a year (2026-10), so these can be reused until a
    request is challenged again; __cf_bm, also set, lasts 30 minutes.

    Examples
    --------
    >>> sb = get_driver(kill_chrome_procs=False)
    >>> cookies = _get_cookies(sb)
    >>> search("vera bradley", cookies=cookies, user_agent=sb.cdp.get_user_agent())
    """
    sb.open("www.google.com")
    solves = solve_challenge(sb, url, max_attempts)
    logger.info(f"Search page loaded after {solves} challenge solves")
    # Cloudflare's checks carry on in the page after it loads, and may replace its
    # cookies when they finish, as they do on Glassdoor
    sleep(delay)
    cookies = {c.name: c.value for c in sb.cdp.get_all_cookies() if "indeed" in c.domain}
    logger.info(f"Got cookies {sorted(cookies)} (page {sb.cdp.get_title()!r})")
    return cookies


def _get_initial_data(endpoint: str, params: Dict, cookies: Optional[Dict] = None,
                      user_agent: Optional[str] = None,
                      proxies: Optional[Dict] = None, sb=None,
                      max_solves: int = 3) -> Dict:
    """
    The json a company page at endpoint embeds.

    Fetched from sb's page if given, solving Cloudflare's challenge in it whenever
    the fetch is challenged, up to max_solves times in a row; otherwise with
    curl_cffi, with cookies from _get_cookies if given.
    """
    if sb is not None:
        for solves in range(max_solves + 1):
            try:
                return _fetch_in_page(sb, endpoint, params)
            except ChallengeError:
                if solves == max_solves:
                    raise
                t = time.time()
                clicks = solve_challenge(sb)
                logger.info(f"Challenged; solved in {time.time() - t:.1f}s with {clicks} clicks")
    # without cookies, plain requests and curl_cffi's default "chrome" fingerprint
    # get a 403 from cloudflare, where chrome136 doesn't (2026-10). With them, the
    # browser's user agent is sent, which "chrome" was tested with
    headers = {"user-agent": user_agent} if user_agent is not None else None
    res = requests_cffi.get(f"{BASE_URL}{endpoint}", params=params, cookies=cookies,
                            headers=headers, proxies=proxies,
                            impersonate="chrome" if user_agent is not None else "chrome136")
    # ~60 requests at 0.5s apart gets a 403, which clears within a minute; heavier
    # use got the IP challenged on every request until it got cookies from a browser
    if res.status_code in (403, 429):
        # what the response says about when it'll stop, and whether Cloudflare or
        # Indeed sent it
        hints = {k: v for k, v in res.headers.items()
                 if k.lower() in ("retry-after", "cf-mitigated", "cf-ray", "server")
                 or "ratelimit" in k.lower()}
        if res.headers.get("cf-mitigated") == "challenge":
            raise ChallengeError(f"Got {res.status_code} challenge fetching {endpoint}"
                                 f" with {params}; get new cookies")
        raise RateLimitError(f"Got {res.status_code} fetching {endpoint} with {params};"
                             f" {hints}")
    res.raise_for_status()
    match = INITIAL_DATA.search(res.text)
    if match is None:
        raise RuntimeError("No data in page; likely a bot check")
    return json.loads(match.group(1))


def search(query: str, cookies: Optional[Dict] = None, user_agent: Optional[str] = None,
           proxies: Optional[Dict] = None, sb=None) -> pd.DataFrame:
    """
    Up to 50 companies matching a query, indexed by the company url get_reviews takes.

    Not ordered by relevance: a namesake with no reviews can come first. Searched
    from sb's page if given, solving Cloudflare's challenges in it as they come;
    otherwise with curl_cffi, which once Cloudflare challenges the IP needs cookies
    and user_agent from _get_cookies and the browser that got them.

    Examples
    --------
    >>> search("vera")[["name", "reviewsCount"]].head(3)
                                                    name  reviewsCount
    companyUrl
    /cmp/Vera-1                                     VERA             0
    /cmp/Vera-Bradley                       Vera Bradley           576
    /cmp/Vera-Institute-of-Justice  Vera Institute of Justice         20
    >>> sb = get_driver(kill_chrome_procs=False)
    >>> search("vera bradley", sb=sb)
    """
    res = pd.DataFrame(_get_initial_data("/companies/search", {"q": query}, cookies,
                                         user_agent, proxies, sb)["searchResults"])
    return res.set_index("companyUrl") if not res.empty else res


def get_reviews_page(company_url: str, start: int = 0, country: str = "ALL",
                     cookies: Optional[Dict] = None, user_agent: Optional[str] = None,
                     proxies: Optional[Dict] = None, sb=None) -> Dict:
    """The reviewsList of a company's reviews page, newest first, from review start, with foundReviewCount, the number of reviews it pages over."""
    params = {"fcountry": country, "sort": "date_desc", "start": start}
    data = _get_initial_data(f"{company_url}/reviews", params, cookies, user_agent,
                             proxies, sb)
    # given beside the list rather than in it
    count = data.get("reviewsFilters", {}).get("reviewsCount", {}).get("foundReviewCount")
    return {**data["reviewsList"], "foundReviewCount": count}


def get_reviews(company_url: str, start_time: Optional[datetime] = None,
                end_time: Optional[datetime] = None, country: str = "ALL",
                cookies: Optional[Dict] = None, user_agent: Optional[str] = None,
                page_delay=(2, 4), proxies: Optional[Dict] = None,
                retry_initial_interval: int = 60, max_tries: Optional[int] = 5,
                sb=None, cache: Optional[Dict] = None,
                max_total_reviews: Optional[int] = None) -> pd.DataFrame:
    """
    A company's reviews in [start_time, end_time), either end open if None.

    Pages are newest first, so the oldest page the period touches is found with
    glassdoor's _find_start_page and pages are walked from there towards the
    newest, stopping once past end_time. Pass the same cache to calls for
    consecutive periods and each starts on the page the last one stopped on: a
    backfill window by window then fetches each page once, with no searching.

    Parameters
    ----------
    company_url
        As search gives it, e.g. "/cmp/Vera-Bradley".
    cookies, user_agent, sb
        As search takes them.
    cache
        Dict the pages fetched are kept in, by company and country, as in
        glassdoor's get_reviews: only valid while the company's review count is
        unchanged -- a new or deleted review moves every page -- so it's dropped
        when a page shows a different count, and is best kept for one run.
    max_total_reviews
        Raises TooManyReviewsError, having fetched only page 1, for a company with
        more reviews than this -- in all, as Indeed can't count a period's.

    Examples
    --------
    >>> cache = {}
    >>> r1 = get_reviews("/cmp/Vera-Bradley", start_time=datetime(2024, 1, 1),
    ...                  end_time=datetime(2025, 1, 1), cache=cache)
    >>> # starts on the page r1 stopped on
    >>> r2 = get_reviews("/cmp/Vera-Bradley", start_time=datetime(2025, 1, 1),
    ...                  end_time=datetime(2026, 1, 1), cache=cache)
    """
    # pages are the raw reviews, times each page's (oldest, newest) review time --
    # kept apart so a page's reviews can be dropped once passed while its times
    # still bound the next search
    state = (cache if cache is not None else {}).setdefault(
        (company_url, country), {"count": None, "num_pages": None, "pages": {}, "times": {}})

    def get_page(page: int) -> list:
        """A page's reviews, from the cache if there."""
        if page in state["pages"]:
            return state["pages"][page]
        sleep(page_delay)
        logger.info(f"Getting reviews for {company_url} (page {page})")
        res = retry(get_reviews_page, args=(company_url, (page - 1) * PAGE_SIZE, country,
                                            cookies, user_agent, proxies, sb),
                    initial_interval=retry_initial_interval, max_tries=max_tries,
                    condition=(RateLimitError,), exc_info=False)
        # a different count means reviews were added or removed, moving every page:
        # what's cached no longer lines up, so it's dropped and the fetch restarted
        count = res["foundReviewCount"]
        shifted = state["count"] is not None and count is not None and state["count"] != count
        if shifted:
            state.update(pages={}, times={})
        reviews = res["items"]
        for r in reviews:
            r["submissionDate"] = pd.Timestamp(r["submissionDate"])
        times = [r["submissionDate"] for r in reviews]
        # a company with a page of reviews or less, or none, gets no pagination
        pagination = res.get("pagination")
        if pagination is None:
            num_pages = 1 if reviews else 0
        else:
            num_pages = pagination.get("paginationLastLink", {}).get(
                "index", pagination["currentPage"])
        state.update(count=count, num_pages=num_pages)
        state["pages"][page] = reviews
        state["times"][page] = (min(times), max(times)) if times else (None, None)
        if shifted:
            raise _PagesShifted()
        return reviews

    def page_times(page: int) -> tuple:
        """A page's (oldest, newest) review times, both None if it's empty."""
        get_page(page)
        return state["times"][page]

    def in_period(review: Dict) -> bool:
        t = review["submissionDate"]
        return (start_time is None or t >= start_time) and (end_time is None or t < end_time)

    # find the oldest page the period touches, then walk towards the newest (page 1)
    # until past end_time; restarted if the pages shift underneath
    for _ in range(3):
        try:
            # page 1's times and the page count are all that's needed of it, so it's
            # only fetched if they aren't already known
            if 1 not in state["times"]:
                get_page(1)
            if (max_total_reviews is not None and state["count"] is not None
                    and state["count"] > max_total_reviews):
                raise TooManyReviewsError(f"{state['count']} reviews, over"
                                          f" max_total_reviews ({max_total_reviews})")
            newest = state["times"][1][1]
            reviews = []
            if not state["num_pages"] or newest is None or (start_time is not None
                                                             and newest < start_time):
                break
            page = state["num_pages"] if start_time is None else _find_start_page(
                state["times"], state["num_pages"], start_time, page_times)
            # a period wholly before the start page's oldest review is empty, and
            # known to be from its times alone
            oldest = state["times"].get(page, (None,))[0]
            if end_time is not None and oldest is not None and oldest >= end_time:
                break
            # once a page's newest review is at or after end_time, every newer page's
            # are too, so the walk stops there
            while True:
                reviews += [r for r in get_page(page) if in_period(r)]
                newest = state["times"][page][1]
                if page == 1 or (end_time is not None and newest is not None
                                 and newest >= end_time):
                    break
                page -= 1
            # the next period starts on this page, and nothing older is needed
            for p in [p for p in state["pages"] if p > page]:
                del state["pages"][p]
            break
        except _PagesShifted:
            logger.info(f"Reviews for {company_url} changed mid-fetch; starting again")
    else:
        raise RuntimeError(f"Reviews for {company_url} kept changing mid-fetch")

    if not reviews:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="submissionDate"))
    # comments, replies to the review, kept as Indeed gives them rather than spread
    # by flatten over a column per reply
    data = pd.DataFrame([{**flatten({k: v for k, v in r.items() if k != "comments"}),
                          "comments": r.get("comments")} for r in reviews])
    return data.set_index("submissionDate").drop_duplicates("encryptedReviewId").sort_index()
