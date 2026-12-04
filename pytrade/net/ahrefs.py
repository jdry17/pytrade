import json
import re
from typing import Dict, List, Optional

import jsmin
import pandas as pd
from bs4 import BeautifulSoup
from lxml import etree
from pytrade.net.constants import USER_AGENT
from pytrade.net.http import HttpMethod, HttpRequest, _send_request, parse_url
from pytrade.utils.retry import retry

BASE_URL = "https://ahrefstop.com"
# Ahrefs' own API, as opposed to ahrefstop.com above
API_BASE_URL = "https://api.ahrefs.com"


def _get_sitemap(endpoint: str) -> etree._Element:
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=endpoint,
        method=HttpMethod.GET,
        headers={"User-Agent": USER_AGENT},
    )
    res = retry(_send_request, args=(req,))
    return etree.fromstring(res.content)


def get_domains() -> List[str]:
    """All domains indexed on ahrefstop.com, discovered via its sitemap."""
    index = _get_sitemap("/sitemap.xml")
    sitemap_urls = [e.text for e in index.findall(".//{*}sitemap/{*}loc", index.nsmap)]

    domains = set()
    for sitemap_url in sitemap_urls:
        sitemap = _get_sitemap(parse_url(sitemap_url).endpoint)
        for loc in sitemap.findall(".//{*}url/{*}loc", sitemap.nsmap):
            match = re.fullmatch(
                r"/websites/([^/]+)(?:/competitors)?", parse_url(loc.text).endpoint)
            if match:
                domains.add(match.group(1))

    return sorted(domains)


def get_traffic(domain: str, *,
                proxies: Optional[Dict] = None,
                retry_initial_interval: int = 1,
                retry_max_interval: Optional[int] = 60,
                max_tries: Optional[int] = 3,
                retry_multiplier: float = 2) -> pd.DataFrame:
    """Monthly search traffic + traffic value for a domain, from ahrefstop.com."""
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=f"/websites/{domain}",
        method=HttpMethod.GET,
        headers={"User-Agent": USER_AGENT},
        proxies=proxies,
    )
    res = retry(_send_request, args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=max_tries,
                multiplier=retry_multiplier)
    soup = BeautifulSoup(res.content, "html.parser")

    # jsmin/regex is the same idiom used elsewhere in pytrade/net for pulling
    # data out of a <script> tag (see companies_market_cap.py, zacks.py), but
    # unlike those, this object literal has bare (unquoted) keys -- valid JS,
    # not valid JSON -- so keys immediately after "{" or "," get quoted before
    # json.loads; safe here since none of the values contain "{"/","/":" text
    script = soup.find("script", string=lambda x: x and "trafficChartData" in x)
    if script is None:
        raise ValueError(f"Error scraping traffic; no trafficChartData found for {domain!r}")
    script_content = jsmin.jsmin(script.text)
    match = re.search(r"trafficChartData\s*=\s*(\{.*?\});", script_content, re.DOTALL)
    if match is None:
        raise ValueError(f"Error scraping traffic; trafficChartData didn't parse for {domain!r}")
    quoted_keys = re.sub(r'([{,])\s*([A-Za-z_]\w*)\s*:', r'\1"\2":', match.group(1))
    data = json.loads(quoted_keys)

    return pd.DataFrame(
        {"traffic": data["trafficData"], "traffic_value": data["valueData"]},
        index=pd.to_datetime(data["labels"]),
    ).rename_axis("time")


def get_traffic_v2(domain, start_time, end_time, history_grouping, volume_mode,
                   traffic_mode, select=("date", "org_traffic"),
                   *, api_key) -> pd.DataFrame:
    """
    Organic/paid traffic history for a domain, from the Ahrefs API.

    A row is labelled with the start of its period, so 2026-08-01 is the month
    of August, and end_time is inclusive.

    date_to is a coverage window rather than a filter: a row sums the keyword
    observations falling inside the requested range, and since Ahrefs recrawls
    head terms every 1-2 days but the long tail only every few weeks, a narrow
    window catches the head and misses the tail -- a single day of window
    returns ~29% of the month's traffic. So only trust rows the window spans in
    full; a boundary row undercounts in proportion to the part left outside it.
    """
    # each traffic field costs 10 units/row against the plan's monthly
    # allowance and date costs 1, so `select` is what decides the bill --
    # the endpoint's own default returns all four traffic fields, 41/row
    req = HttpRequest(
        base_url=API_BASE_URL,
        endpoint="/v3/site-explorer/metrics-history",
        method=HttpMethod.GET,
        params={
            "target": domain,
            "mode": "subdomains",
            "date_from": pd.Timestamp(start_time).strftime("%Y-%m-%d"),
            "date_to": pd.Timestamp(end_time).strftime("%Y-%m-%d"),
            "history_grouping": history_grouping,
            "volume_mode": volume_mode,
            "traffic_mode": traffic_mode,
            "select": ",".join(select),
        },
        headers={"Authorization": f"Bearer {api_key}",
                 "Accept": "application/json"},
    )
    res = retry(_send_request, args=(req,))

    # columns= so a domain Ahrefs has no history for still comes back with
    # the right shape rather than raising on the missing date column
    data = pd.DataFrame(res.json()["metrics"], columns=list(select))
    data["date"] = pd.to_datetime(data["date"])
    return data.set_index("date")
