from datetime import datetime
from typing import Optional

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

BASE_URL = "https://api.twelvedata.com"


def search_symbols(
    token: str,
    symbol: str,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/symbol_search",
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

def get_stocks(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    cik: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    asset_type: Optional[str] = None,
    show_plan: Optional[bool] = None,
    include_delisted: Optional[bool] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if cik is not None:
        params["cik"] = cik
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if asset_type is not None:
        params["type"] = asset_type
    if show_plan is not None:
        params["show_plan"] = str(show_plan).lower()
    if include_delisted is not None:
        params["include_delisted"] = str(include_delisted).lower()
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/stocks",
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


def get_profile(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/profile",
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


def get_dividends(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/dividends",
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


def get_income_statement(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    period: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if period is not None:
        params["period"] = period
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/income_statement",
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


def get_balance_sheet(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    period: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if period is not None:
        params["period"] = period
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/balance_sheet",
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


def get_cash_flow(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    period: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if period is not None:
        params["period"] = period
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/cash_flow",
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


def get_market_cap(
    token: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    interval: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    dp: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if interval is not None:
        params["interval"] = interval
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    if dp is not None:
        params["dp"] = str(dp)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/market_cap",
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


def get_time_series(
    token: str,
    interval: str,
    symbol: Optional[str] = None,
    figi: Optional[str] = None,
    isin: Optional[str] = None,
    cusip: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    asset_type: Optional[str] = None,
    outputsize: Optional[int] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    date: Optional[str] = None,
    order: Optional[str] = None,
    timezone: Optional[str] = None,
    prepost: Optional[bool] = None,
    dp: Optional[int] = None,
    previous_close: Optional[bool] = None,
    adjust: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token, "interval": interval}
    if symbol is not None:
        params["symbol"] = symbol
    if figi is not None:
        params["figi"] = figi
    if isin is not None:
        params["isin"] = isin
    if cusip is not None:
        params["cusip"] = cusip
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if asset_type is not None:
        params["type"] = asset_type
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if date is not None:
        params["date"] = date
    if order is not None:
        params["order"] = order
    if timezone is not None:
        params["timezone"] = timezone
    if prepost is not None:
        params["prepost"] = str(prepost).lower()
    if dp is not None:
        params["dp"] = str(dp)
    if previous_close is not None:
        params["previous_close"] = str(previous_close).lower()
    if adjust is not None:
        params["adjust"] = adjust
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/time_series",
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


def get_earnings(
    token: str,
    symbol: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    asset_type: Optional[str] = None,
    period: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    outputsize: Optional[int] = None,
    dp: Optional[int] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if asset_type is not None:
        params["type"] = asset_type
    if period is not None:
        params["period"] = period
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    if outputsize is not None:
        params["outputsize"] = str(outputsize)
    if dp is not None:
        params["dp"] = str(dp)
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/earnings",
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


def get_earnings_calendar(
    token: str,
    symbol: Optional[str] = None,
    exchange: Optional[str] = None,
    mic_code: Optional[str] = None,
    country: Optional[str] = None,
    period: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {"apikey": token}
    if symbol is not None:
        params["symbol"] = symbol
    if exchange is not None:
        params["exchange"] = exchange
    if mic_code is not None:
        params["mic_code"] = mic_code
    if country is not None:
        params["country"] = country
    if period is not None:
        params["period"] = period
    if start_date is not None:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date is not None:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/earnings_calendar",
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