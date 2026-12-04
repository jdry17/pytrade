import logging
import math
from datetime import datetime
from typing import Dict, Optional, Collection

import numpy as np
import pandas as pd
from curl_cffi import requests as requests_cffi
from pytrade.net.http import HttpRequest, _send_request, send_request_cffi
from pytrade.net.webdriver import element_exists
from pytrade.utils.collections import flatten
from pytrade.utils.retry import retry
from pytrade.utils.time import sleep

logger = logging.getLogger(__name__)

# set no_silent_downcasting to True so when doing fillna on column with all None
# values the dtype of the column won't change to float
pd.set_option('future.no_silent_downcasting', True)

BASE_URL = "https://www.glassdoor.co.uk"
SEARCH_ENDPOINT = "/searchsuggest/typeahead/community"
REVIEWS_ENDPOINT = "/bff/employer-profile-mono/employer-reviews"

# present on a reviews page once it has loaded past Cloudflare's check
NEXT_PAGE = 'button[data-test="next-page"]'

LANGUAGE_CODES = [
    "aar", "abk", "afr", "aka", "amh", "ara", "arg", "asm", "ava", "ave", "aym", "aze",
    "bak", "bam", "bel", "ben", "bis", "bod", "bos", "bre", "bul", "cat", "ces", "cha",
    "che", "chu", "chv", "cmn", "cor", "cos", "cre", "cym", "dan", "deu", "div", "dzo",
    "ell", "eng", "epo", "est", "eus", "ewe", "fao", "fas", "fij", "fil", "fin", "fra",
    "fry", "ful", "gla", "gle", "glg", "glv", "grn", "guj", "hat", "hau", "heb", "her",
    "hin", "hmo", "hrv", "hun", "hye", "ibo", "ido", "iii", "iku", "ile", "ina", "ind",
    "ipk", "isl", "ita", "jav", "jpn", "kal", "kan", "kas", "kat", "kau", "kaz", "khm",
    "kik", "kin", "kir", "kom", "kon", "kor", "kua", "kur", "lao", "lat", "lav", "lim",
    "lin", "lit", "ltz", "lub", "lug", "mah", "mal", "mar", "mkd", "mlg", "mlt", "mon",
    "mri", "msa", "mya", "nau", "nav", "nbl", "nde", "ndo", "nep", "nld", "nno", "nob",
    "nor", "nya", "oci", "oji", "ori", "orm", "oss", "pan", "pli", "pol", "por", "pus",
    "que", "roh", "ron", "run", "rus", "sag", "san", "sin", "slk", "slv", "sme", "smo",
    "sna", "snd", "som", "sot", "spa", "sqi", "srd", "srp", "ssw", "sun", "swa", "swe",
    "tah", "tam", "tat", "tel", "tgk", "tgl", "tha", "tir", "ton", "tsn", "tso", "tuk",
    "tur", "twi", "uig", "ukr", "urd", "uzb", "ven", "vie", "vol", "wln", "wol", "xho",
    "yid", "yor", "yue", "zha", "zho", "zul",
]


class RateLimitError(RuntimeError):
    """Raised when Glassdoor responds with a rate limit."""

# Cloudflare challenges requests claiming an old Chrome (83, 126 and 135 all got a
# 403 from autocomplete through a residential proxy in 2026-10, where 142 didn't),
# so this needs bumping as Chrome moves on
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
              " (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36")

HEADERS = {
    "Origin": "https://www.glassdoor.co.uk",
    # must include referer header too (since 2024-08-02)
    "Referer": "https://www.glassdoor.co.uk/",
    "Content-Type": "application/json",
    "User-Agent": USER_AGENT,
    # TODO: vary token?
    "Gd-Csrf-Token": "",
}

# use "object" for string column type instead of str so None doesn't get cast
# to literal string "None"
REVIEWS_COLUMN_TYPES = {
    "advice": "object",
    "cons": "object",
    "employmentStatus": "object",  # PART_TIME, FULL_TIME
    "featured": "bool",
    "isCurrentJob": "bool",
    "jobTitle.text": "object",
    "languageId": "object",
    "lengthOfEmployment": int,
    "location.name": "object",
    "pros": "object",
    "ratingBusinessOutlook": "object",  # POSITIVE, NEGATIVE, NEUTRAL
    "ratingCareerOpportunities": float,
    "ratingCeo": "object",  # POSITIVE, NEUTRAL
    "ratingCompensationAndBenefits": float,
    "ratingCultureAndValues": float,
    "ratingDiversityAndInclusion": float,
    "ratingOverall": float,
    "ratingRecommendToFriend": "object",  # POSITIVE, NEGATIVE, NEUTRAL
    "ratingSeniorLeadership": float,
    "ratingWorkLifeBalance": float,
    "reviewId": int,
    "summary": "object"
}


def process_review(review: Dict):
    if review["jobTitle"] is None:
        review["jobTitle"] = {"text": None}
    if review["location"] is None:
        review["location"] = {"name": None}
    return flatten(review)


# the element every Cloudflare Turnstile widget holds its hidden response in; the
# widget's checkbox sits at its left, half-way down
TURNSTILE_WIDGET = 'div:has(> input[name="cf-turnstile-response"])'

# a Turnstile widget's width, in pixels
TURNSTILE_WIDTH = 300


def _click_challenge(sb) -> None:
    """
    Clicks Cloudflare's "Verify you are human" checkbox.

    Not sb.solve_captcha(): that guesses the widget's container from common page
    layouts and clicks just inside its left edge, which on Glassdoor's challenge
    page -- the widget centred, by a stylesheet, in a wider box -- lands a couple of
    hundred pixels left of the checkbox. This finds the widget by the input it
    holds instead, and allows for it being centred in what's found.
    """
    if not sb.cdp.is_element_present(TURNSTILE_WIDGET):
        logger.info("Turnstile widget not found; trying seleniumbase's solve_captcha")
        sb.solve_captcha()
        return
    rect = sb.cdp.get_element_rect(TURNSTILE_WIDGET)
    x = max((rect["width"] - TURNSTILE_WIDTH) / 2, 0) + 30
    y = rect["height"] / 2
    logger.info(f"Clicking challenge checkbox at ({x:.0f}, {y:.0f}) in widget {rect}")
    sb.cdp.click_with_offset(TURNSTILE_WIDGET, x, y)


def _get_cookies(sb, url: str, max_attempts: int = 3, delay: float = 20) -> Dict:
    """
    Opens url in the browser to pass Cloudflare, then returns its Glassdoor cookies.

    Cloudflare's clearance cookie is bound to the IP and user agent it was issued
    to, so requests sent with these must use the browser's user agent and exit
    through the same IP.

    Examples
    --------
    >>> sb = get_driver(kill_chrome_procs=False)
    >>> cookies = _get_cookies(sb, f"{BASE_URL}/Reviews/Abercrombie-and-Fitch-Reviews-E6756.htm")
    >>> reviews = get_reviews(6756, cookies, sb.cdp.get_user_agent(),
    ...                       start_time=datetime(2026, 1, 1))
    """
    sb.open("www.google.com")
    sb.open(url)
    # waits for the reviews page, solving the challenge whenever it's showing: the
    # challenge's checkbox renders a moment after its page, so a solve attempted
    # too early does nothing, and the next pass tries again.
    # timeout=1 rather than 0, which seleniumbase reads as "use the default"
    for _ in range(max_attempts):
        if element_exists(sb, NEXT_PAGE, timeout=10):
            break
        if element_exists(sb, "//*[contains(text(), 'Humans only')]", by="xpath", timeout=1):
            _click_challenge(sb)
    else:
        raise RuntimeError("Reviews page didn't load (stuck on Cloudflare check?)")
    # Cloudflare's checks carry on in the page after it loads, and replace
    # cf_clearance and __cf_bm when they finish; the first ones get a 403 from curl
    sleep(delay)
    return {c.name: c.value for c in sb.cdp.get_all_cookies() if "glassdoor" in c.domain}


class _PagesShifted(Exception):
    """Raised when an employer's review count changes mid-fetch, moving every page."""


def _find_start_page(times: Dict[int, tuple], num_pages: int, start_time: datetime,
                     page_times) -> int:
    """
    The highest-numbered (oldest) page with a review at or after start_time, given
    page_times(page) for the (oldest, newest) review times on a page, and times for
    the pages already fetched.

    Pages are newest first, so "has a review at or after start_time" is true of
    pages 1..k and false after: the answer is k, found by narrowing [lo, hi]. In
    order, each step only running while lo < hi:

    1. Pages already fetched narrow it for free. A window following one just
       fetched is then found with no requests, as is one that page 1 covers.
    2. The oldest page, which a backfill from the beginning starts on.
    3. An exponential search from page 1 -- pages 2, 4, 8, ... -- since an
       incremental window starts near the newest pages. It costs ~2*log2(k)
       requests, rather than log2(num_pages) for a binary search over them all.
    4. A binary search of what's left.

    For example, a window from a few months back on a 97 page employer, with only
    page 1 known, checks pages 97, 2, 4 and 3.
    """
    lo, hi = 1, num_pages

    def bound(oldest, newest, page):
        """Narrows [lo, hi] by what a page's review times say about k."""
        nonlocal lo, hi
        if newest is None or newest < start_time:
            hi = min(hi, page - 1)
        elif oldest < start_time:
            # reviews either side of start_time, so the next page's are all
            # older: this is the one
            lo = hi = page
        else:
            lo = max(lo, page)

    # 1. pages already fetched
    for page, (oldest, newest) in list(times.items()):
        bound(oldest, newest, page)
    # 2. the oldest page
    if lo < hi:
        bound(*page_times(hi), hi)
    # 3. exponential search from the newest side, stopping once past k
    step = 1
    while lo < hi:
        page = min(lo + step, hi)
        bound(*page_times(page), page)
        if hi < page:
            break
        step *= 2
    # 4. binary search between the last page found to be at or before k and the
    # first past it
    while lo < hi:
        page = (lo + hi + 1) // 2
        bound(*page_times(page), page)
    return lo


def get_reviews(employer_id: int, cookies: Dict, user_agent: str,
                dynamic_profile_id: Optional[int] = None,
                start_time: Optional[datetime] = None,
                end_time: Optional[datetime] = None,
                employment_statuses: Optional[Collection[str]] = None,
                language_overrides: Optional[Collection[str]] = None,
                page_size: int = 100,
                page_delay=(2, 4), proxies: Optional[Dict] = None,
                retry_initial_interval: int = 120,
                retry_max_interval: Optional[int] = None,
                max_tries: Optional[int] = 5,
                retry_multiplier: float = 2,
                cache: Optional[Dict] = None) -> pd.DataFrame:
    """
    Gets an employer's reviews in [start_time, end_time), either end open if None.

    Glassdoor pages reviews newest first and can't be asked for a period, so the
    oldest page the period touches is found and pages are walked from there towards
    the newest, stopping once past end_time. Pass the same cache to calls for
    consecutive periods and each starts on the page the last one stopped on: a
    backfill window by window then fetches each page once, with no searching.

    Parameters
    ----------
    cookies, user_agent
        From _get_cookies and the browser that got them.
    language_overrides
        ISO 639-3 codes of the languages to get reviews in. Defaults to
        LANGUAGE_CODES; Glassdoor returns English reviews only if none are sent.
    cache
        Dict the pages fetched are kept in, by employer and page size. Only valid
        while the employer's review count is unchanged -- a new or deleted review
        moves every page -- so it's dropped when a response shows a different
        count, and is best kept for one run rather than between runs. A review
        added and another deleted leave the count, and so a stale cache, as is.
    max_tries, retry_*
        Per page, when rate limited. max_tries of 1 raises straight away rather than
        waiting it out, for a caller that would rather switch IP.
    
    Examples
    --------
    >>> cache = {}
    >>> h1 = get_reviews(6756, cookies, user_agent, start_time=datetime(2020, 1, 1),
    ...                  end_time=datetime(2021, 1, 1), cache=cache)
    >>> # starts on the page h1 stopped on
    >>> h2 = get_reviews(6756, cookies, user_agent, start_time=datetime(2021, 1, 1),
    ...                  end_time=datetime(2022, 1, 1), cache=cache)
    """
    if employment_statuses is None:
        # sending empty list prevents reviews from being filtered by employment status
        employment_statuses = []
    if language_overrides is None:
        language_overrides = LANGUAGE_CODES
    headers = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.9",
        "origin": BASE_URL,
        "referer": f"{BASE_URL}/",
        "user-agent": user_agent,
    }
    # must set applyDefaultCriteria to False!
    payload = {
        "applyDefaultCriteria": False, "employerId": employer_id,
        "employmentStatuses": employment_statuses, "jobTitle": None, "goc": None,
        "location": {}, "defaultLanguage": "eng", "language": "eng", "mlHighlightSearch": None,
        "onlyCurrentEmployees": False, "overallRating": None, "pageSize": page_size, "page": 1,
        "preferredTldId": 0, "reviewCategories": [], "sort": "DATE", "textSearch": "",
        "worldwideFilter": False, "dynamicProfileId": dynamic_profile_id,
        "useRowProfileTldForRatings": False, "enableKeywordSearch": False,
        "languageOverrides": list(language_overrides),
    }

    def fetch(page: int) -> Dict:
        """Posts the payload for a page and returns the response's employerReviews."""
        res = requests_cffi.post(f"{BASE_URL}{REVIEWS_ENDPOINT}", json={**payload, "page": page},
                                 headers=headers, cookies=cookies, proxies=proxies,
                                 impersonate="chrome")
        if res.status_code == 429:
            raise RateLimitError(f"Rate limited fetching page {page}")
        if "application/json" not in res.headers.get("content-type", ""):
            raise RuntimeError(f"Got non-JSON response (status {res.status_code}); "
                               "likely a Cloudflare challenge - call _get_cookies again")
        res.raise_for_status()
        return res.json()["data"]["employerReviews"]

    # pages are the raw reviews, times each page's (oldest, newest) review time --
    # kept apart so a page's reviews can be dropped once passed while its times
    # still bound the next search
    state = (cache if cache is not None else {}).setdefault(
        (employer_id, page_size), {"count": None, "num_pages": None, "pages": {}, "times": {}})

    def get_page(page: int) -> list:
        """A page's reviews, from the cache if there."""
        if page in state["pages"]:
            return state["pages"][page]
        sleep(page_delay)
        logger.info(f"Getting reviews for employer {employer_id} (page {page})")
        res = retry(fetch, args=(page,), initial_interval=retry_initial_interval,
                    max_interval=retry_max_interval, max_tries=max_tries,
                    multiplier=retry_multiplier, condition=(RateLimitError,),
                    exc_info=False)
        # a different count means reviews were added or removed, moving every page:
        # what's cached no longer lines up, so it's dropped and the fetch restarted
        shifted = state["count"] is not None and state["count"] != res["filteredReviewsCount"]
        if shifted:
            state.update(pages={}, times={})
        reviews = res["reviews"]
        times = [pd.Timestamp(r["reviewDateTime"]) for r in reviews]
        # the response gives no page count, only the number of reviews it pages over
        state.update(count=res["filteredReviewsCount"],
                     num_pages=math.ceil(res["filteredReviewsCount"] / page_size))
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
        t = pd.Timestamp(review["reviewDateTime"])
        return (start_time is None or t >= start_time) and (end_time is None or t < end_time)

    # find the oldest page the period touches, then walk towards the newest (page 1)
    # until past end_time; restarted if the pages shift underneath
    for _ in range(3):
        try:
            # page 1's times and the page count are all that's needed of it, so it's
            # only fetched if they aren't already known
            if 1 not in state["times"]:
                get_page(1)
            newest = state["times"][1][1]
            if not state["num_pages"] or newest is None or (start_time is not None
                                                             and newest < start_time):
                reviews = []
                break
            page = state["num_pages"] if start_time is None else _find_start_page(
                state["times"], state["num_pages"], start_time, page_times)
            reviews = []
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
            logger.info(f"Reviews for employer {employer_id} changed mid-fetch; starting again")
    else:
        raise RuntimeError(f"Reviews for employer {employer_id} kept changing mid-fetch")

    if not reviews:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="reviewDateTime"))
    data = pd.DataFrame([process_review(dict(r)) for r in reviews])
    data["reviewDateTime"] = pd.to_datetime(data["reviewDateTime"], format="ISO8601")
    data = data.set_index("reviewDateTime").drop_duplicates("reviewId").sort_index()
    types = {k: v for k, v in REVIEWS_COLUMN_TYPES.items() if k in data.columns}
    return data.fillna(np.nan).astype(types)


def search(query: str, num_results: int = 10, proxies: Optional[Dict] = None):
    params = {
        "numSuggestions": num_results,
        "source": "GD_V2",
        "version": "NEW",
        "rf": "full",
        "fallback": "token",
        "input": query
    }
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=SEARCH_ENDPOINT,
        params=params,
        headers=HEADERS,
        proxies=proxies,
    )
    res = _send_request(req)
    res = pd.DataFrame(res.json()["typeahead"])
    if res.empty:
        return res
    res = res.set_index("employerId")
    return res[res["category"] == "company"]


def get_autocomplete_options(query: str, proxies: Optional[Dict] = None):
    """Employers suggested for a query, indexed by id; plain requests gets a 403."""
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/autocomplete/employers",
        params={"term": query},
        headers={"Referer": HEADERS["Referer"], "User-Agent": USER_AGENT},
        proxies=proxies,
    )
    res = pd.DataFrame(send_request_cffi(req).json())
    return res.set_index("id") if not res.empty else res
