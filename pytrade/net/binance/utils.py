import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from io import BytesIO
from typing import Optional

import pandas as pd
import requests
from tqdm import tqdm

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.time import get_equally_spaced_times

logger = logging.getLogger(__name__)

VISION_URL = "https://data.binance.vision"
S3_BUCKET_URL = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
_S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

# Maps data_type to how the filename label is resolved.
# "interval" means use the ``interval`` parameter value (e.g. "1d").
# Extend this dict as new data types with non-default labels are discovered.
_FILENAME_LABEL_RULE: dict[str, str] = {
    "klines": "interval",
}

# Canonical column names per data_type. When present, CSVs are read with
# header=None and these names are assigned. Rows that look like a repeated
# header (from newer files that include one) are dropped automatically.
_COLUMNS: dict[str, list[str]] = {
    "klines": ["open_time", "open", "high", "low", "close", "volume",
               "close_time", "quote_volume", "count", "taker_buy_volume",
               "taker_buy_quote_volume", "ignore"],
}


def _s3_list(prefix: str, delimiter: str = "/",
             extract: str = "prefixes") -> list[str]:
    """Paginated listing against the Binance Vision S3 bucket.

    Parameters
    ----------
    prefix
        S3 key prefix to list under.
    delimiter
        Delimiter for grouping (use "/" for directory-like listing).
    extract
        "prefixes" to return ``CommonPrefixes/Prefix`` entries (directory names),
        "keys" to return ``Contents/Key`` entries (file keys).
    """
    results = []
    marker = ""

    while True:
        params = {"prefix": prefix, "delimiter": delimiter}
        if marker:
            params["marker"] = marker
        resp = requests.get(S3_BUCKET_URL, params=params)
        resp.raise_for_status()

        root = ET.fromstring(resp.content)

        if extract == "prefixes":
            for cp in root.findall("s3:CommonPrefixes/s3:Prefix", _S3_NS):
                results.append(cp.text.rstrip("/"))
        else:
            for key in root.findall("s3:Contents/s3:Key", _S3_NS):
                results.append(key.text)

        is_truncated = root.findtext("s3:IsTruncated", namespaces=_S3_NS)
        if is_truncated and is_truncated.lower() == "true":
            marker = root.findtext("s3:NextMarker", namespaces=_S3_NS)
            if not marker and results:
                last = results[-1]
                marker = f"{last}/" if extract == "prefixes" else last
        else:
            break

    return results


def _list_vision_files(path: str) -> list[str]:
    """List zip filenames available under a Binance Vision S3 path.

    Parameters
    ----------
    path
        Path without leading slash, e.g.
        ``"data/futures/um/monthly/klines/BTCUSDT/1d"``.

    Returns
    -------
    list[str]
        Filenames (basename only, e.g. ``"BTCUSDT-1d-2023-01.zip"``).
    """
    prefix = path.lstrip("/") + "/"
    keys = _s3_list(prefix, delimiter="/", extract="keys")
    return [k.rsplit("/", 1)[-1] for k in keys]


def get_historical_csv_data(exchange: str, symbol: str, data_type_: str,
                            start_time: Optional[datetime] = None,
                            end_time: Optional[datetime] = None,
                            interval: Optional[str] = None,
                            show_progress: bool = False,
                            batch_size: str = "daily"):
    """
    Gets historical CSV data from Binance Vision.

    Downloads only files that actually exist on the S3 bucket (discovered
    via a listing request), filtered to those within the requested date range.

    Parameters
    ----------
    batch_size
        "daily" for day-by-day files (default), "monthly" for month-by-month files.
    """
    data = []
    path = f"data/{exchange}/{batch_size}/{data_type_}/{symbol}"
    if interval is not None:
        path += f"/{interval}"
    if _FILENAME_LABEL_RULE.get(data_type_) == "interval":
        file_label = interval
    else:
        file_label = data_type_

    if batch_size == "monthly":
        date_fmt = "%Y-%m"
    else:
        date_fmt = "%Y-%m-%d"

    # Discover which files actually exist on S3
    available = set(_list_vision_files(path))

    # Build candidate filenames within the requested date range
    if batch_size == "monthly":
        times = get_equally_spaced_times(start_time, end_time, period="MS")
    else:
        times = get_equally_spaced_times(start_time, end_time,
                                         period=timedelta(days=1))

    candidates = []
    for time in times:
        time_str = time.strftime(date_fmt)
        filename = f"{symbol}-{file_label}-{time_str}.zip"
        if filename in available:
            candidates.append((time_str, filename))

    for time_str, filename in tqdm(candidates, disable=not show_progress):
        logger.debug(f"Downloading {symbol} {data_type_} data for: {time_str}")
        req = HttpRequest(base_url=VISION_URL,
                          endpoint=f"/{path}/{filename}")
        try:
            res = _send_request(req)
        except Exception:
            logger.warning(f"Error getting {symbol} {data_type_} data for: {time_str};"
                           f" file not found")
        else:
            columns = _COLUMNS.get(data_type_)
            if columns is not None:
                df = pd.read_csv(BytesIO(res.content), compression="zip",
                                 header=None, names=columns)
                # Drop embedded header rows from newer files
                df = df[df.iloc[:, 0] != columns[0]]
            else:
                df = pd.read_csv(BytesIO(res.content), compression="zip")
            data.append(df)
    if not data:
        return pd.DataFrame()
    return pd.concat(data, axis=0, ignore_index=True)


def list_vision_symbols(exchange: str, data_type: str, prefix: str = "",
                        batch_size: str = "daily") -> list[str]:
    """List available symbols on Binance Vision S3 bucket.

    Parameters
    ----------
    exchange
        Exchange path segment, e.g. "futures/um" or "spot".
    data_type
        Data type path segment, e.g. "klines".
    prefix
        Optional prefix filter for symbol names, e.g. "BTCUSDT_".
    batch_size
        "monthly" or "daily".

    Returns
    -------
    list[str]
        Symbol names found under the given path.
    """
    s3_prefix = f"data/{exchange}/{batch_size}/{data_type}/{prefix}"
    paths = _s3_list(s3_prefix, delimiter="/", extract="prefixes")
    return [p.rsplit("/", 1)[-1] for p in paths]
