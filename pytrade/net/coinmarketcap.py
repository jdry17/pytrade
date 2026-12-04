from datetime import datetime
from typing import Optional

import pandas as pd
import requests

from pytrade.net.http import HttpRequest, _send_request

BASE_URL = "https://api.coinmarketcap.com/data-api/v3"


def get_historical_listings(date: datetime, limit: Optional[int] = None):
    url = f"{BASE_URL}/cryptocurrency/listings/historical"
    params = {"date": date.strftime("%Y-%m-%d")}
    if limit is not None:
        params["limit"] = limit
    res = requests.get(url, params=params)
    res.raise_for_status()
    return res.json()["data"]


def get_fear_and_greed_index(start: datetime = datetime(2013, 4, 29),
                             end: Optional[datetime] = None):
    """Fetch the CMC Fear & Greed index historical data.

    Args:
        start: Start of the date range.
        end: End of the date range.

    Returns:
        pd.Series of scores with a DatetimeIndex named 'time'.
    """
    if end is None:
        end = datetime.utcnow()
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/fear-greed/chart",
        params={
            "start": str(int(start.timestamp())),
            "end": str(int(end.timestamp())),
        },
    )
    res = _send_request(req).json()
    data = pd.DataFrame(res["data"]["dataList"])
    data["timestamp"] = pd.to_datetime(data["timestamp"].astype(int), unit="s")
    return data.set_index("timestamp")["score"].rename_axis("time").sort_index()
