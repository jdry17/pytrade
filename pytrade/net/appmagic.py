import logging
import re
import time
from datetime import datetime
from typing import Optional, Collection, List, Dict, Tuple, Union

import numpy as np
import pandas as pd
from bs4 import BeautifulSoup
from seleniumbase.fixtures.base_case import BaseCase

from pytrade.net.constants import USER_AGENT_2
from pytrade.net.http import HttpMethod, HttpRequest, _send_request
from pytrade.net.microsoft.outlook import get_access_token, get_emails
from pytrade.net.webdriver import screenshot
from pytrade.utils.collections import is_iterable_of
from pytrade.utils.retry import retry
from pytrade.utils.time import sleep

logger = logging.getLogger(__name__)

# email now comes from sensor tower due to acquisition
APPMAGIC_SENDER_DOMAIN = "sensortower.com"
LOGIN_URL_REGEX = re.compile(r"https://appmagic\.rocks/login\?.+")

# what a ranking request is made of, in the order the tuples give it, which is also
# the order the returned series is indexed by once the time is put in front
_RANKING_LEVELS = ("store", "country", "category", "store_application_id")
# the charts a single request answers with, which is why they are a level of the
# result rather than something the caller asks for
_RANKING_CHARTS = ("top_free", "top_grossing")
# aliases rather than DateOffset objects, since a plain DateOffset has no rule code
# and pandas' timeseries plotting raises on an index built from one
_RANKING_FREQS = {"day": "D", "week": "7D", "month": "MS"}


def get_rankings_v2(token: str, cf_clearance: str,
                    requests: Collection[Tuple[int, str, Optional[int], str]], *,
                    start_time: Optional[datetime] = None,
                    end_time: Optional[datetime] = None,
                    freq: str = "day",
                    proxies: Optional[Dict] = None,
                    retry_initial_interval: int = 120,
                    retry_max_interval: Optional[int] = 600,
                    max_tries: int = 10,
                    retry_multiplier: float = 2) -> pd.Series:
    """
    Gets rankings for (store, country, category, store_application_id) tuples, as
    one series indexed by the time, those four and the chart the ranking is from
    ("top_free" or "top_grossing").

    This calls the endpoint which appmagic's API calls and thus should be used instead
    of get_rankings going forward.
    """
    data = {
        "aggregation": freq,
        "requests": [dict(zip(_RANKING_LEVELS, x)) for x in requests],
    }

    req = HttpRequest(
        base_url="https://appmagic.rocks",
        endpoint="/api/v2/charts/app-store-rankings",
        headers={
            "authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT_2
        },
        cookies={
            "cf_clearance": cf_clearance,
        },
        method=HttpMethod.POST,
        json=data,
        proxies=proxies,
    )
    res = retry(_send_request, args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=max_tries,
                multiplier=retry_multiplier).json()["data"]

    # results come back in request order, which is all that identifies them
    points = {}
    for request, result in zip(requests, res):
        for chart_type in _RANKING_CHARTS:
            chart = result.get(chart_type, {})
            if not chart.get("points"):  # app has never charted there
                continue
            # v2 gives a bare list of points plus the date of the first one
            first_date = pd.Timestamp(chart["first_date"])
            if chart["aggregation"] == "month":
                # MS is anchored, so a mid-month first date would skip the month it
                # belongs to and shift every point a month late
                first_date = first_date.to_period("M").start_time
            points[tuple(request) + (chart_type,)] = pd.Series(
                chart["points"],
                index=pd.date_range(first_date, periods=len(chart["points"]),
                                    freq=_RANKING_FREQS[chart["aggregation"]],
                                    name="time"))
    key_levels = list(_RANKING_LEVELS) + ["chart"]
    levels = ["time"] + key_levels
    if not points:
        return pd.Series(dtype=float, name="ranking",
                         index=pd.MultiIndex.from_arrays([[]] * len(levels),
                                                         names=levels))
    # concat leaves time innermost, since it is the index the series already have
    rankings = (pd.concat(points, names=key_levels)
                .reorder_levels(levels).sort_index())
    rankings.name = "ranking"
    return rankings.loc[start_time:end_time].replace(0, np.nan)


def get_rankings(token: str, cf_clearance: str, *,
                 app_id: Optional[int] = None,
                 store_app_id: Optional[str] = None, start_time: datetime,
                 end_time: Optional[datetime] = None, store: int = 5,
                 category: Optional[int] = None, freq: str = "day",
                 countries: Collection[str] = ("WW",),
                 proxies: Optional[Dict] = None,
                 retry_initial_interval: int = 120,
                 retry_max_interval: Optional[int] = 600,
                 max_tries: int = 10,
                 retry_multiplier: float = 2) -> pd.Series:
    """

    Parameters
    ----------
    token
    cf_clearance
    app_id
    store_app_id
    start_time
    end_time
    store
        Google Play = 1
        iPhone App store = 2
        iPad App Store = 3
        All Stores = 5
    category
    freq
    countries
    proxies
    retry_initial_interval
    retry_max_interval
    max_tries
    retry_multiplier

    Returns
    -------

    Notes
    -----
    """
    if app_id is None and store_app_id is None:
        raise ValueError("Error getting rankings; at least one of app ID and store"
                         " app ID must be specified")
    if end_time is None:
        end_time = datetime.utcnow()

    data = {
        "store": store,
        "aggregation": freq,
        "countries": list(countries),
        "dateStart": start_time.strftime("%Y-%m-%d"),
        "dateEnd": end_time.strftime("%Y-%m-%d"),
    }

    if app_id is not None:
        endpoint = "/api/v2/charts/united-applications/multi"
        data["id"] = app_id
    else:
        endpoint = "/api/v2/charts/applications/multi"
        data["store_application_id"] = store_app_id

    if category is not None:
        data["category"] = category

    req = HttpRequest(
        base_url="https://appmagic.rocks",
        endpoint=endpoint,
        headers={
            "authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT_2
        },
        cookies={
            "cf_clearance": cf_clearance,
        },
        method=HttpMethod.POST,
        json={"requests": [data]},
        proxies=proxies,
    )
    res = retry(_send_request, args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=max_tries,
                multiplier=retry_multiplier).json()[0]
    data = pd.DataFrame(res["top_free"]["points"], columns=["time", "ranking"])
    data["time"] = pd.to_datetime(data["time"], unit="ms")
    return data.set_index("time")["ranking"]


def get_store_apps(token: str, cf_clearance: str, *, ids: List[Union[int, Dict]],
                   proxies: Optional[Dict] = None,
                   batch_size: int = 50) -> List[Dict]:
    """
    Gets store apps associated with a united application ID. Alternatively, you can specify
    a store app ID in the ID list and get all store apps associated with the united application
    parent of the store app.
    """
    out = []
    seen = set()
    for i in range(0, len(ids), batch_size):
        batch = ids[i:i + batch_size]
        for app in _get_store_apps(token, cf_clearance, ids=batch, proxies=proxies):
            key = (app["store_id"], app["store_application_id"])
            if key in seen:
                continue
            seen.add(key)
            out.append(app)
    return out


def _get_store_apps(token: str, cf_clearance: str, *, ids: List[Union[int, Dict]],
                    proxies: Optional[Dict] = None) -> List[Dict]:
    """
    Gets store apps associated with a united application ID. Alternatively, you can specify
    a store app ID in the ID list and get all store apps associated with the united application
    parent of the store app.

    Parameters
    ----------
    token
    cf_clearance
    ids
        Can be list of united application IDs. Or can be list of dicts of the form
        {store: 1, store_application_id: "com.follow.ElfCosmetics"} to get app info
        from store apps.
    proxies
    """
    if is_iterable_of(ids, int):
        ids = [{"id": x} for x in ids]
    req = HttpRequest(
        base_url="https://appmagic.rocks",
        endpoint="/api/v2/united-applications/search-by-ids",
        headers={
            "authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT_2
        },
        cookies={
            "cf_clearance": cf_clearance,
        },
        method=HttpMethod.POST,
        json={"ids": ids},
        proxies=proxies
    )
    out = []
    res = retry(_send_request, args=(req,)).json()["data"]
    for app in res:
        for store_app in app["applications"]:
            store = store_app["store"]
            if len(store) > 1:
                raise ValueError("Multiple store IDs")
            out.append({
                "id": store_app["united_application_id"],
                "store_id": store[0],
                "store_application_id": store_app["store_application_id"],
                "name": store_app["name"],
            })
    return out


def extract_login_url(html):
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        if LOGIN_URL_REGEX.match(a["href"]):
            return a["href"]
    return None


def get_appmagic_login_url(ms_mailbox: str,
                           ms_client_id: str, ms_authority: str, ms_secret: str,
                           timeout: int, poll_interval: int = 5,
                           after: Optional[datetime] = None):
    token = get_access_token(ms_client_id, ms_authority, ms_secret)
    start_time = time.time()

    logger.info("Waiting for Appmagic login email...")

    while time.time() - start_time < timeout:
        emails = get_emails(ms_mailbox, token, start_time=after)
        for email in emails:
            sender = email["sender"]["emailAddress"]["address"].lower()
            if APPMAGIC_SENDER_DOMAIN in sender:
                body = email["body"]["content"]
                url = extract_login_url(body)
                if url:
                    return url
        time.sleep(poll_interval)
    raise TimeoutError("Timed out waiting for Appmagic email")


def get_tokens(driver: BaseCase, email: str, ms_client_id: str, ms_authority: str,
               ms_secret: str, screenshot_dir: Optional[str] = None,
               driver_timeout: int = 60, email_timeout: int = 120):
    """
    Gets auth token and cloudflare clearance.

    Notes
    -----
    It doesn't look like cloudflare clearance is needed any more when making requests
    to their site. It also doesn't seem to be provided anymore as a cookie. Harmless
    to leave the code which searches for it in place though.
    """
    driver.activate_cdp_mode("https://appmagic.rocks")
    sleep(10)
    if driver.is_element_present('input[name="cf-turnstile-response"]'):
        screenshot(driver, screenshot_dir)
        logger.info("Attempting to solve captcha")
        driver.solve_captcha()
        sleep(5)
    driver.wait_for_element("app-landing", timeout=driver_timeout)
    driver.open("https://appmagic.rocks/login")
    sleep(3)
    logger.info("Logging in")
    screenshot(driver, screenshot_dir)
    driver.click_if_visible("am-checkbox", timeout=driver_timeout)
    driver.click("div.login-button.email", timeout=driver_timeout)
    sleep(3)
    screenshot(driver, screenshot_dir)
    logger.info("Entering email")
    driver.send_keys('input[formcontrolname="email"]', email,
                     timeout=driver_timeout)
    sleep(3)
    screenshot(driver, screenshot_dir)
    logger.info("Solving login captcha")
    driver.solve_captcha()
    sleep(5)
    screenshot(driver, screenshot_dir)
    email_after = datetime.utcnow()
    driver.click("form button", timeout=driver_timeout)

    url = get_appmagic_login_url(email, ms_client_id, ms_authority, ms_secret,
                                 timeout=email_timeout, after=email_after)
    driver.open(url)
    sleep(10)
    screenshot(driver, screenshot_dir)
    result = driver.driver.execute_cdp_cmd(
        "Runtime.evaluate",
        {
            "expression": """
            (() => {
                const data = {};
                for (let i = 0; i < localStorage.length; i++) {
                    const key = localStorage.key(i);
                    data[key] = localStorage.getItem(key);
                }
                return data;
            })()
            """,
            "returnByValue": True
        }
    )
    token = result["result"]["value"]["datamagic.token"][1:-1]
    cookies = driver.execute_cdp_cmd("Network.getAllCookies", {})
    cf_clearance = next((c['value'] for c in cookies["cookies"] if
                         c['name'] == 'cf_clearance' and c[
                             'domain'] == ".appmagic.rocks"), None)
    return {
        "auth_token": token,
        "cf_clearance": cf_clearance,
    }
