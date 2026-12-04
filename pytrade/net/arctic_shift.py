import logging
from datetime import datetime
from typing import Optional, Union

import pandas as pd

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry
from pytrade.utils.time import ISO_8601_FORMAT

logger = logging.getLogger(__name__)

BASE_URL = "https://arctic-shift.photon-reddit.com"


def get_time_series(key, start_time: Optional[datetime] = None,
                    end_time: Optional[datetime] = None,
                    precision: str = "day"):
    """

    Parameters
    ----------
    key
        r/<subreddit>/comments/count
        r/<subreddit>/posts/count
        r/<subreddit>/posts/sum_score
        r/<subreddit>/subscribers
        r/<subreddit>/comments/sum_score
    start_time
    end_time
    precision
        day

    Returns
    -------

    """
    params = {
        "key": key,
        "precision": precision,
    }
    if start_time is not None:
        params["after"] = start_time.strftime(ISO_8601_FORMAT)
    if end_time is not None:
        params["before"] = end_time.strftime(ISO_8601_FORMAT)

    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/time_series",
        params=params
    )
    res = retry(_send_request, args=(req,))
    data = pd.DataFrame(res.json()["data"])
    data["date"] = pd.to_datetime(data["date"], unit="s")
    return data.set_index("date")["value"]


def get_things(subreddit: str, kind: str, start_time: Union[datetime, str],
               end_time: Optional[Union[datetime, str]] = None) -> pd.DataFrame:
    """All posts or comments ("things", in Reddit's terms) in a subreddit between
    start_time and end_time, one row per record exactly as Arctic Shift's download
    tool saves it, bar created_utc parsed to a datetime.

    Pages through the same search endpoint the download tool uses, oldest first.
    `after` is exclusive, so each page starts one second before the last item seen
    and duplicates are dropped by id -- paging from the last timestamp exactly (as
    the tool does) can skip items sharing a second with a page boundary.

    Parameters
    ----------
    subreddit
        Without the leading r/, e.g. "ibispaintx".
    kind
        "posts" or "comments".
    start_time, end_time
        UTC. end_time defaults to now.

    Examples
    --------
    >>> posts = get_things("ibispaintx", "posts", "2026-09-01")
    >>> comments = get_things("ibispaintx", "comments", "2026-09-01", "2026-09-15")
    >>> posts = get_things("ibispaintx", "posts", "2026-09-01", "2026-09-05 12:30")
    """
    # epoch milliseconds, as the download tool sends them
    after = int(pd.Timestamp(start_time, tz="UTC").timestamp() * 1000)
    before = (int(pd.Timestamp(end_time, tz="UTC").timestamp() * 1000)
              if end_time is not None else None)
    rows = {}
    while True:
        req = HttpRequest(
            base_url=BASE_URL,
            endpoint=f"/api/{kind}/search",
            params={"subreddit": subreddit, "limit": "auto", "sort": "asc",
                    "after": after, "before": before},
        )
        # retries on any error, which covers the 422 Arctic Shift sends when busy
        page = retry(_send_request, args=(req,)).json()["data"]
        new = [r for r in page if r["id"] not in rows]
        if not new:
            break
        rows.update((r["id"], r) for r in new)
        after = (page[-1]["created_utc"] - 1) * 1000
        logger.info(f"{kind}: {len(rows):,} up to "
                    f"{pd.Timestamp(page[-1]['created_utc'], unit='s')}")

    data = pd.DataFrame(rows.values())
    if len(data):
        data["created_utc"] = pd.to_datetime(data["created_utc"], unit="s")
    return data
