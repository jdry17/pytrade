"""
Requests to Trustpilot's reviews pages' data, made from inside a browser on its site, so
with the cookies its AWS WAF challenge sets, which plain HTTP clients can't get.

A client is a dict of a browser and the settings its requests share: it sends at most
max_per_minute a minute, and waits out Trustpilot rate limiting it.

Filters are dicts of what Trustpilot's reviews pages filter on:

    {"stars": [5], "languages": ["en"], "date_posted": "all", "search": "great && NOT (bad)"}

with [] for stars and ["all"] for languages meaning no filter.
"""
import asyncio
import json
import logging
import time
from collections import deque
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode

from seleniumbase.undetected.cdp_driver.connection import ProtocolException

logger = logging.getLogger(__name__)

BASE_URL = "https://uk.trustpilot.com"

# the most reviews a listing pages through logged out: 10 pages of 20
MAX_RESULTS = 200
PER_PAGE = 20

# Trustpilot cuts searches longer than this short when counting, and won't list them
MAX_SEARCH_LENGTH = 100

NO_FILTERS = {"stars": [], "languages": ["all"], "date_posted": "all", "search": ""}

# a reviews page, to take the reviews pages' build ID from: other pages, e.g. the
# homepage, are other Next.js apps, with other build IDs
BUILD_ID_PATH = "/review/www.trustpilot.com"


class RateLimited(RuntimeError):
    """Raised when Trustpilot rate limits a browser's IP."""


class BusinessUnitNotFoundError(RuntimeError):
    """Raised when Trustpilot has no page for a business unit."""


def make_client(cdp, max_per_minute: int = 300, batch_size: int = 20, retry_wait: float = 120,
                max_tries: int = 5, timeout: float = 60, transient_tries: int = 3,
                transient_wait: float = 10) -> Dict:
    """
    A client sending requests from cdp -- a SeleniumBase CDP mode driver, sb.cdp, with
    any page open on Trustpilot's site -- at most max_per_minute a minute, batch_size at a
    time. A rate limited batch is sent again after retry_wait, up to max_tries times.

    Momentary failures are tried again after transient_wait, up to transient_tries
    times: a batch timing out, or failing to fetch -- its connection dropping -- and,
    in partitions, a listing changing while it's paged or one of its pages redirecting.

    Examples
    --------
    >>> client = make_client(sb.cdp)
    >>> business_unit = get_business_unit(client, "tesco.com")
    >>> count(client, business_unit, {**NO_FILTERS, "stars": [5]})
    """
    client = {"cdp": cdp, "times": deque(), "max_per_minute": max_per_minute,
              "batch_size": batch_size, "retry_wait": retry_wait, "max_tries": max_tries,
              "timeout": timeout, "transient_tries": transient_tries,
              "transient_wait": transient_wait,
              "stats": {"count": 0, "page": 0, "blocks": 0, "retries": 0}}
    client["build_id"] = get_build_id(client)
    return client


def evaluate(cdp, js: str, timeout: float = 60):
    """Evaluates js in cdp's page, awaiting it if it returns a promise."""
    return cdp.loop.run_until_complete(
        asyncio.wait_for(cdp.page.evaluate(js, await_promise=True), timeout))


def get_build_id(client: Dict) -> str:
    """The build ID of the reviews pages' Next.js app, which their data paths include:
    from a reviews page fetched from the client's page, whichever page that is."""
    js = (f"fetch({json.dumps(BUILD_ID_PATH)}).then(r => r.text()).then(t => JSON.parse("
          "new DOMParser().parseFromString(t, 'text/html').getElementById('__NEXT_DATA__')"
          ".textContent).buildId)")
    return evaluate(client["cdp"], js, client["timeout"])


def refresh_build_id(client: Dict) -> bool:
    """Takes the reviews pages' build ID again, which changes with each of Trustpilot's
    deploys, after which the old one's data paths 404. Whether it changed."""
    build_id = get_build_id(client)
    changed, client["build_id"] = build_id != client["build_id"], build_id
    if changed:
        logger.info(f"Trustpilot's build changed to {build_id}")
    return changed


def _wait(client: Dict, n: int) -> None:
    """Waits until the client can send n more requests within max_per_minute, recording
    them."""
    times = client["times"]
    while True:
        now = time.time()
        while times and now - times[0] >= 60:
            times.popleft()
        if len(times) + n <= client["max_per_minute"]:
            times.extend([now] * n)
            return
        time.sleep(max(0.1, 60 - (now - times[0])))


def _fetch(cdp, requests: List[Tuple[str, Optional[Dict]]], timeout: float) -> List[Tuple[int, str]]:
    """(status, body) of each (path, JSON body or None for a GET) request, sent from cdp's
    page all at once."""
    opts = []
    for path, body in requests:
        o = {"headers": {"accept": "application/json"}}
        if body is None:
            o["headers"]["x-nextjs-data"] = "1"
        else:
            o.update(method="POST", body=json.dumps(body))
            o["headers"]["content-type"] = "application/json"
        opts.append([path, o])
    js = (f"Promise.all({json.dumps(opts)}.map(([p, o]) => fetch(p, o)"
          ".then(async r => [r.status, await r.text()]))).then(JSON.stringify)")
    return [tuple(r) for r in json.loads(evaluate(cdp, js, timeout))]


def _fetch_retrying(client: Dict, requests: List[Tuple[str, Optional[Dict]]]) -> List[Tuple[int, str]]:
    """_fetch, within max_per_minute, sending requests again after transient_wait if they
    time out or fail to fetch, up to transient_tries times."""
    for attempt in range(1, client["transient_tries"] + 1):
        _wait(client, len(requests))
        try:
            return _fetch(client["cdp"], requests, client["timeout"])
        except (TimeoutError, ProtocolException) as e:
            if ((isinstance(e, ProtocolException) and "Failed to fetch" not in str(e))
                    or attempt == client["transient_tries"]):
                raise
            client["stats"]["retries"] += 1
            logger.warning(f"{type(e).__name__} sending {len(requests)} requests; sending again in"
                           f" {client['transient_wait']}s ({attempt}/{client['transient_tries']})")
            time.sleep(client["transient_wait"])


def fetch_many(client: Dict, requests: List[Tuple[str, Optional[Dict]]]) -> List[Tuple[int, str]]:
    """
    (status, body) of each (path, JSON body or None for a GET) request, batch_size at a
    time. A batch any of whose requests is rate limited is sent again after retry_wait.
    """
    results = []
    for i in range(0, len(requests), client["batch_size"]):
        batch = requests[i:i + client["batch_size"]]
        for attempt in range(1, client["max_tries"] + 1):
            res = _fetch_retrying(client, batch)
            if all(status != 429 for status, _ in res):
                results += res
                break
            client["stats"]["blocks"] += 1
            logger.warning(f"Rate limited; waiting {client['retry_wait']}s"
                           f" ({attempt}/{client['max_tries']})")
            time.sleep(client["retry_wait"])
        else:
            raise RateLimited(f"Rate limited {client['max_tries']} times")
    return results


def _json(status: int, body: str, path: str) -> Dict:
    """body parsed, raising for a non-200 status."""
    if status != 200:
        raise RuntimeError(f"{status} for {path}: {body[:300]}")
    return json.loads(body)


def count_body(filters: Dict) -> Dict:
    """The count endpoint's body for filters."""
    return {"stars": [str(s) for s in filters["stars"]], "verified": False, "replies": False,
            "date": filters["date_posted"], "topics": [], "search": filters["search"],
            "languages": filters["languages"]}


def count_many(client: Dict, business_unit: Dict, filters: List[Dict]) -> List[int]:
    """Numbers of business_unit's reviews matching each of filters."""
    path = f"/api/businessunitprofile/businessunit/{business_unit['id']}/service-reviews/count"
    client["stats"]["count"] += len(filters)
    return [_json(status, body, path)["count"]
            for status, body in fetch_many(client, [(path, count_body(f)) for f in filters])]


def count(client: Dict, business_unit: Dict, filters: Dict) -> int:
    """Number of business_unit's reviews matching filters."""
    return count_many(client, business_unit, [filters])[0]


def page_path(client: Dict, name: str, filters: Dict, page: int) -> str:
    """Path of the data for a page of the reviews matching filters of the business unit
    Trustpilot calls name."""
    params = {"businessUnit": name, "languages": ",".join(filters["languages"])}
    if filters["stars"]:
        params["stars"] = ",".join(str(s) for s in filters["stars"])
    if filters["date_posted"] != "all":
        params["date"] = filters["date_posted"]
    if filters["search"]:
        params["search"] = filters["search"]
    # page 1 has no page param: ?page=1 redirects to the page without it
    if page > 1:
        params["page"] = page
    return f"/_next/data/{client['build_id']}/review/{name}.json?{urlencode(params)}"


def _get_page_data(client: Dict, name: str, pages: List[Tuple[Dict, int]]) -> List[Tuple[int, str]]:
    """(status, body) of each (filters, page) page's data, of the business unit Trustpilot
    calls name -- again with the current build's paths if Trustpilot's deployed since."""
    client["stats"]["page"] += len(pages)
    res = fetch_many(client, [(page_path(client, name, f, page), None) for f, page in pages])
    if any(status == 404 for status, _ in res) and refresh_build_id(client):
        client["stats"]["page"] += len(pages)
        res = fetch_many(client, [(page_path(client, name, f, page), None) for f, page in pages])
    return res


def get_pages(client: Dict, business_unit: Dict, pages: List[Tuple[Dict, int]],
              redirects: bool = False) -> List[Dict]:
    """pageProps of each (filters, page) page of business_unit's reviews. Raises if
    Trustpilot refuses its filters, or, unless redirects, if one redirects -- as past
    page 10 does logged out -- else gives its pageProps, {"__N_REDIRECT": ...}."""
    props = [_json(status, body, f"page {page} of {f}")["pageProps"]
             for (f, page), (status, body) in zip(pages, _get_page_data(client, business_unit["name"],
                                                                           pages))]
    for (f, page), p in zip(pages, props if not redirects else []):
        if "__N_REDIRECT" in p:
            raise RuntimeError(f"Page {page} of {f} redirected to {p['__N_REDIRECT']}")
    return props


def get_business_unit(client: Dict, domain: str) -> Dict:
    """
    {"id", "name"} of the business unit Trustpilot has for domain, name being what it
    calls it, e.g. www.tesco.com for tesco.com. Raises BusinessUnitNotFoundError only
    if its page 404s, as a caller may record it as having no reviews; anything else
    unexpected raises another error.
    """
    name = domain
    for _ in range(3):
        status, body = _get_page_data(client, name, [(NO_FILTERS, 1)])[0]
        if status == 404:
            raise BusinessUnitNotFoundError(f"No Trustpilot page for {domain}")
        props = _json(status, body, f"{name}'s reviews page")["pageProps"]
        if "__N_REDIRECT" in props:
            redirect = props["__N_REDIRECT"]
            if "/review/" not in redirect:
                raise RuntimeError(f"{name}'s reviews page redirected to {redirect}")
            # to its own name for the business unit
            name = redirect.split("/review/")[-1].split("?")[0]
            continue
        business_unit = props.get("businessUnit")
        if not business_unit:
            raise RuntimeError(f"{name}'s reviews page has no business unit")
        return {"id": business_unit["id"], "name": business_unit["identifyingName"]}
    raise RuntimeError(f"Too many redirects getting the business unit for {domain}")


def get_language_counts(client: Dict, business_unit: Dict, filters: Dict) -> Dict[str, int]:
    """Numbers of business_unit's reviews matching filters, which must be for all languages,
    in each language they're in."""
    props = get_pages(client, business_unit, [(filters, 1)])[0]
    languages = [l["isoCode"] for l in props["filters"]["reviewStatistics"]["reviewLanguages"]
                 if l["isoCode"] != "all"]
    counts = count_many(client, business_unit, [{**filters, "languages": [l]} for l in languages])
    return {l: n for l, n in zip(languages, counts) if n}
