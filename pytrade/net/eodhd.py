from datetime import datetime
from typing import Optional

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

BASE_URL = "https://eodhd.com"


def get_tickers(
    exchange_code: str,
    token: str,
    delisted: Optional[bool] = None,
    asset_type: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> list:
    params = {"api_token": token, "fmt": "json"}
    if delisted is not None:
        params["delisted"] = "1" if delisted else "0"
    if asset_type is not None:
        params["type"] = asset_type
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=f"/api/exchange-symbol-list/{exchange_code}",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()


def get_historical_market_cap(
    ticker: str,
    token: str,
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> list:
    params = {"api_token": token, "fmt": "json"}
    if from_date is not None:
        params["from"] = from_date.strftime("%Y-%m-%d")
    if to_date is not None:
        params["to"] = to_date.strftime("%Y-%m-%d")
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=f"/api/historical-market-cap/{ticker}",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()


def get_eod(
    symbol: str,
    token: str,
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    period: Optional[str] = None,
    order: Optional[str] = None,
    result_filter: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> list:
    params = {"api_token": token, "fmt": "json"}
    if from_date is not None:
        params["from"] = from_date.strftime("%Y-%m-%d")
    if to_date is not None:
        params["to"] = to_date.strftime("%Y-%m-%d")
    if period is not None:
        params["period"] = period
    if order is not None:
        params["order"] = order
    if result_filter is not None:
        params["filter"] = result_filter
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=f"/api/eod/{symbol}",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()


def get_fundamentals(
    ticker: str,
    token: str,
    result_filter: Optional[str] = None,
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"api_token": token, "fmt": "json"}
    if result_filter is not None:
        params["filter"] = result_filter
    if from_date is not None:
        params["from"] = from_date.strftime("%Y-%m-%d")
    if to_date is not None:
        params["to"] = to_date.strftime("%Y-%m-%d")
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint=f"/api/fundamentals/{ticker}",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()