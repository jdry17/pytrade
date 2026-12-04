import logging
from datetime import datetime, timedelta
from typing import Union, Collection, Optional, List, Dict

import pandas as pd
from pytrade.net.constants import USER_AGENT_V3
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.pandas import empty_df, empty_time_idx
from pytrade.utils.time import normalize

logger = logging.getLogger(__name__)

TRENDS_DTYPES = {
    "count": float,
    "normalizedCount": float,
    "predictedUpperBoundNormalizedCount": float,
    "predictedLowerBoundNormalizedCount": float
}

BASE_URL = "https://trends.pinterest.com"


def get_trends(
        terms: Union[str, Collection[str]],
        country: str,
        *,
        end_time: Optional[datetime] = None,
        days: int = 730,
        normalize_against_group: bool = False,
        proxies: Optional[Dict] = None,
) -> pd.DataFrame:
    """
    Gets trends data.

    Parameters
    ----------
    terms
    country
    end_time
        End time to use when fetching results. Must be at least 1 day ago. Although
        at certain times of the week, results only seem to be returned if set to
        2 or 3 days ago.
    days
        Number of days to get data for.
    normalize_against_group
    proxies

    Returns
    -------
    Trends data.
    """
    if isinstance(terms, str):
        terms = [terms]
    if end_time is None:
        end_time = normalize(datetime.utcnow() - timedelta(days=1))

    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/metrics/",
        params={
            "terms": ",".join(terms),
            "aggregation": 2,
            "days": days,
            "country": country,
            "end_date": end_time.strftime("%Y-%m-%d"),
            "normalize_against_group": "true" if normalize_against_group else "false",
        },
        headers={"User-Agent": USER_AGENT_V3},
        proxies=proxies,
    )
    # pinterest returns an empty json array even on 429/ 400 errors, so we rely on
    # _send_request raising for non-2xx status codes
    data = _send_request(req).json()

    data_ = []
    for e in data:
        data_.extend([{**x, "term": e["term"]} for x in e["counts"]])

    data = pd.DataFrame(data_)
    if not data.empty:
        data["date"] = pd.to_datetime(data["date"], format="%Y-%m-%d")
        data = data.set_index(["date", "term"]).sort_index()
        data = data["count"].unstack().reindex(columns=terms)
        return data.astype(float)
    return empty_df(index=empty_time_idx("date"),
                    columns=pd.Index(terms, name="term")).astype(float)


def search_terms(query: str, country: str, proxies: Optional[Dict] = None) -> List[str]:
    """Gets terms matching query prefix."""
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/prefix_match/",
        params={"query": query, "country": country},
        headers={"User-Agent": USER_AGENT_V3},
        proxies=proxies,
    )
    return [x["term"] for x in _send_request(req).json()]
