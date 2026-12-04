import logging
import re
from datetime import datetime
from datetime import timezone

import pandas as pd
from tqdm import tqdm

from pytrade.net.binance.spot import (
    KLINES_COLUMNS, INTERVAL_TIMEDELTA_MAP, _get_chunk_size_from_interval
)
from pytrade.net.binance.utils import get_historical_csv_data, list_vision_symbols
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.pandas import empty_df
from pytrade.utils.retry import retry
from pytrade.utils.time import get_equally_spaced_times

BASE_URL = "https://fapi.binance.com"

# max rows returned by binance is 500
CHUNK_SIZE = {
    "1d": pd.Timedelta("500D"),
    "5m": pd.Timedelta("1D")
}

logger = logging.getLogger(__name__)

_LONG_SHORT_RATIO_ENDPOINT_MAP = {
    "top_account": "/futures/data/topLongShortAccountRatio",
    "top_position": "/futures/data/topLongShortPositionRatio",
    "global_account": "/futures/data/globalLongShortAccountRatio",
}

HISTORICAL_KLINES_COLUMN_DTYPES = {
    "open": float,
    "high": float,
    "low": float,
    "close": float,
    "volume": float,
    "close_time": "datetime64[ns]",
    "quote_volume": float,
    "count": "int",
    "taker_buy_volume": float,
    "taker_buy_quote_volume": float,
    "ignore": "int"
}


def get_exchange_info():
    request = HttpRequest(base_url=BASE_URL,
                          endpoint="/fapi/v1/exchangeInfo")
    res = retry(_send_request, args=(request,), max_tries=3)
    return res.json()


def get_long_short_ratio(symbol: str, period: str, start_time: datetime,
                         end_time: datetime, type_: str = "top_account"):
    data = []
    start_time = start_time.replace(tzinfo=timezone.utc)
    end_time = end_time.replace(tzinfo=timezone.utc)
    times = get_equally_spaced_times(start_time, end_time, period=CHUNK_SIZE[period])
    if end_time not in times:
        times.append(end_time)
    endpoint = _LONG_SHORT_RATIO_ENDPOINT_MAP[type_]
    for i in tqdm(range(len(times) - 1)):
        logger.debug(f"Downloading data from: {times[i]} to {times[i + 1]}")
        params = {"symbol": symbol, "period": period,
                  "limit": 500,
                  "startTime": int(times[i].timestamp() * 1000),
                  "endTime": int(times[i + 1].timestamp() * 1000) - 1}
        request = HttpRequest(base_url=BASE_URL,
                              endpoint=endpoint,
                              params=params)
        res = retry(_send_request, args=(request,), max_tries=3)
        data.extend(res.json())
    data = pd.DataFrame(data)
    data["time"] = pd.to_datetime(data["timestamp"], unit="ms")
    data = data.set_index("time")
    data = data.drop(columns=["timestamp", "symbol"])
    data = data.apply(pd.to_numeric, errors="ignore").astype(float)
    return pd.DataFrame(data)


def get_futures_basis(pair: str, contract_type: str, period: str, start_time: datetime,
                      end_time: datetime):
    data = []
    start_time = start_time.replace(tzinfo=timezone.utc)
    end_time = end_time.replace(tzinfo=timezone.utc)
    times = get_equally_spaced_times(start_time, end_time, period=CHUNK_SIZE[period])
    if end_time not in times:
        times.append(end_time)
    for i in tqdm(range(len(times) - 1)):
        logger.debug(f"Downloading data from: {times[i]} to {times[i + 1]}")
        params = {"pair": pair, "contractType": contract_type, "period": period,
                  "limit": 500,
                  "startTime": int(times[i].timestamp() * 1000),
                  "endTime": int(times[i + 1].timestamp() * 1000) - 1}
        request = HttpRequest(base_url=BASE_URL,
                              endpoint="/futures/data/basis",
                              params=params)
        res = retry(_send_request, args=(request,), max_tries=3)
        data.extend(res.json())
    data = pd.DataFrame(data)
    data["time"] = pd.to_datetime(data["timestamp"], unit="ms")
    data = data.set_index("time")
    data = data.drop(columns=["timestamp", "pair"])
    data = data.apply(pd.to_numeric, errors="ignore")
    return pd.DataFrame(data)


def get_funding_rate(symbol: str, start_time: datetime, end_time: datetime,
                     show_progress=False):
    data = []
    start_time = start_time.replace(tzinfo=timezone.utc)
    end_time = end_time.replace(tzinfo=timezone.utc)
    times = get_equally_spaced_times(start_time, end_time, period=pd.Timedelta("300D"))
    if end_time not in times:
        times.append(end_time)
    for i in tqdm(range(len(times) - 1), disable=not show_progress):
        logger.debug(f"Downloading data from: {times[i]} to {times[i + 1]}")
        params = {"symbol": symbol,
                  "limit": 1000,
                  "startTime": int(times[i].timestamp() * 1000),
                  "endTime": int(times[i + 1].timestamp() * 1000) - 1}
        request = HttpRequest(base_url=BASE_URL,
                              endpoint="/fapi/v1/fundingRate",
                              params=params)
        res = retry(_send_request, args=(request,), max_tries=3)
        data.extend(res.json())
    data = pd.DataFrame(data)
    data["fundingTime"] = pd.to_datetime(data["fundingTime"], unit="ms")
    data = data.set_index("fundingTime")
    data = data.apply(pd.to_numeric, errors="ignore")
    return pd.DataFrame(data)


def get_historical_metrics(symbol: str, start_time: datetime, end_time: datetime,
                           show_progress: bool = False):
    data = get_historical_csv_data("futures/um", symbol, "metrics", start_time,
                                   end_time, show_progress=show_progress)
    data["create_time"] = pd.to_datetime(data["create_time"])
    data = data.set_index("create_time")
    return data.drop(columns="symbol")


def get_klines(symbol: str, interval: str, start_time: datetime,
               end_time: datetime):
    """
    Get futures USDT-M klines via the Binance Futures API.

    Parameters
    ----------
    symbol
        Trading pair symbol, e.g. "BTCUSDT".
    interval
        Must be one of: 12h, 15m, 1d, 1h, 1m, 1M, 1w, 2h, 30m,
        3d, 3m, 4h, 5m, 6h or 8h.
    start_time
        Start time (inclusive) to download data from.
    end_time
        End time (exclusive) to download data to.
    """
    data = []
    start_time = start_time.replace(tzinfo=timezone.utc)
    end_time = end_time.replace(tzinfo=timezone.utc)
    interval_timedelta = INTERVAL_TIMEDELTA_MAP[interval]
    chunk_size = _get_chunk_size_from_interval(interval_timedelta)
    times = pd.date_range(start_time, end_time,
                          freq=chunk_size).to_pydatetime().tolist()
    if start_time not in times:
        times = [start_time] + times
    if end_time not in times:
        times += [end_time]
    for i in range(len(times) - 1):
        params = {"symbol": symbol, "interval": interval,
                  "limit": 500,
                  "startTime": int(times[i].timestamp() * 1000),
                  "endTime": int(times[i + 1].timestamp() * 1000) - 1}
        request = HttpRequest(base_url=BASE_URL,
                              endpoint="/fapi/v1/klines",
                              params=params)
        res = retry(_send_request, args=(request,), max_tries=3)
        data.extend(res.json())
    data = pd.DataFrame(data, columns=KLINES_COLUMNS)
    data = data.apply(pd.to_numeric, errors="ignore")
    data["open_time"] = pd.to_datetime(data["open_time"], unit="ms")
    data["close_time"] = pd.to_datetime(data["close_time"], unit="ms")
    return data.set_index("open_time")


def get_historical_klines(symbol: str, interval: str, start_time: datetime,
                          end_time: datetime, show_progress: bool = False,
                          batch_size: str = "daily"):
    """
    Get futures USDT-M klines from Binance Vision historical data.

    Parameters
    ----------
    symbol
        Trading pair symbol, e.g. "BTCUSDT".
    interval
        Kline interval, e.g. "1d", "1h", "5m".
    start_time
        Start time (inclusive).
    end_time
        End time (exclusive).
    show_progress
        Whether to show a progress bar.
    batch_size
        "daily" or "monthly" granularity for downloads.
    """
    data = get_historical_csv_data("futures/um", symbol, "klines", start_time,
                                   end_time, interval=interval,
                                   show_progress=show_progress,
                                   batch_size=batch_size)
    data = data.apply(pd.to_numeric, errors="ignore")
    if not data.empty:
        data["open_time"] = pd.to_datetime(data["open_time"], unit="ms")
        data["close_time"] = pd.to_datetime(data["close_time"], unit="ms")
        data = data.set_index("open_time")
        return data[HISTORICAL_KLINES_COLUMN_DTYPES.keys()].astype(HISTORICAL_KLINES_COLUMN_DTYPES)
    return empty_df(index=pd.DatetimeIndex([], name="open_time"),
                    columns=HISTORICAL_KLINES_COLUMN_DTYPES.keys()).astype(
        HISTORICAL_KLINES_COLUMN_DTYPES)


def get_quarterly_contract_symbols(pair: str) -> pd.DataFrame:
    """Discover quarterly delivery contract symbols from Binance Vision S3.

    Parameters
    ----------
    pair
        The underlying pair, e.g. "BTCUSDT". Contracts are matched by
        the ``{pair}_YYMMDD`` naming convention.

    Returns
    -------
    pd.DataFrame
        Columns: ``symbol``, ``delivery_date``, sorted by delivery date.
    """
    raw_symbols = list_vision_symbols("futures/um", "klines", prefix=f"{pair}_")
    records = []
    pattern = re.compile(rf"^{re.escape(pair)}_(\d{{6}})$")
    for sym in raw_symbols:
        m = pattern.match(sym)
        if m:
            delivery_date = datetime.strptime(m.group(1), "%y%m%d")
            records.append({"symbol": sym, "delivery_date": delivery_date})
    df = pd.DataFrame(records)
    if df.empty:
        return df
    return df.sort_values("delivery_date").reset_index(drop=True)
