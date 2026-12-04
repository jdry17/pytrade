import logging
from datetime import timedelta, datetime
from typing import Optional, Iterable, Dict

import pandas as pd
from pytrade.net.google.trends import CHUNK_SIZE, TIMEDELTA_MAP, MIN_CHUNK_SIZE, \
    compute_scaling_factor
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry
from pytrade.utils.time import get_equally_spaced_times, ISO_8601_FORMAT
from tqdm import tqdm

logger = logging.getLogger(__name__)


def get_me(api_key: str) -> Dict:
    req = HttpRequest(
        base_url="https://www.searchapi.io",
        endpoint="/api/v1/me",
        params={
            "api_key": api_key,
        }
    )
    return retry(_send_request, args=(req,)).json()


def _get_chunk(keywords, start_time: datetime, end_time: datetime,
               api_key: str, *, chunk_max_zero_prop: Optional[float] = None,
               tz: int = 0, geo: Optional[str] = None) -> pd.DataFrame:
    if len(keywords) > 5:
        raise ValueError("Error getting search volume; no more than 5 keywords"
                         " allowed")

    time_diff = end_time - start_time
    dt_format = "%Y-%m-%d"
    if time_diff < timedelta(days=7):
        dt_format += "T%H\\:%M\\:%S"

    start_time_str = start_time.strftime(dt_format)
    end_time_str = end_time.strftime(dt_format)

    logger.info(f"Getting data: {keywords=},"
                f" start_time={start_time.strftime(ISO_8601_FORMAT)},"
                f" end_time={end_time.strftime(ISO_8601_FORMAT)},"
                f" {geo=}, {tz=}")
    req = HttpRequest(
        base_url="https://www.searchapi.io",
        endpoint="/api/v1/search?engine=google_trends",
        params={
            "engine": "google_trends",
            "data_type": "TIMESERIES",
            "q": str(",".join(keywords)),
            "geo": "" if geo is None else geo,
            "time": f"{start_time_str} {end_time_str}",
            "gprop": "",
            "api_key": api_key,
            "tz": tz,
        }
    )

    # TODO: add timeout to request?
    res = retry(_send_request, args=(req,)).json()
    if res["search_metadata"]["status"] != "Success":
        raise ValueError(f"Error getting search volume; {res['search_metadata']}")

    # TODO: how does SearchAPI handle "<1"?
    data = res["interest_over_time"]["timeline_data"]
    data = [{"time": x["timestamp"],
             **{y["query"]: y["extracted_value"] for y in x["values"]}}
            for x in data]
    data = pd.DataFrame(data)
    data["time"] = pd.to_datetime(data["time"], unit="s")
    data = data.set_index("time").astype(float)

    zero_count = (data == 0).sum()
    keyword_zero_prop = zero_count / len(data)
    # log zero proportions since google trends sometimes returns data with
    # lots of zeros in if you'd made too many requests
    logger.info(f"Keyword zero proportions:\n{keyword_zero_prop}")
    chunk_zero_prop = zero_count.sum() / data.size
    logger.info(f"Chunk zero proportion: {chunk_zero_prop:.2f}")
    if not data.empty:
        if chunk_max_zero_prop is None or (
                chunk_zero_prop < chunk_max_zero_prop):
            return data
        raise ValueError("Error getting search volume data; max zero-proportion"
                         " exceeded")
    raise ValueError("Error getting search volume data")


def get_search_volume(
        keywords: Iterable[str],
        start_time: datetime,
        end_time: datetime,
        api_key: str,
        *,
        freq: str = "1D",
        chunk_scale_periods: int = 20,
        chunk_max_zero_prop: Optional[float] = None,
        raise_if_no_overlapping_rows: bool = True,
        geo: Optional[str] = None,
):
    """
    Gets search volume from Google Trends.

    Parameters
    ----------
    keywords
        Keywords to download data for.
    start_time
        Start time to download data from (inclusive).
    end_time
        End time to download data to (inclusive).
    api_key
        API key to use.
    freq
        Frequency of data to download.
    chunk_scale_periods
        Periods to use when stitching data together.
    chunk_max_zero_prop
        Chunk maximum zero proportion.
    raise_if_no_overlapping_rows
        Raises an exception if no overlapping rows.
    geo
        What geography to get data for. Defaults to worldwide.

    Returns
    -------
    Search volume.
    """
    # TODO: if you set chunk scaling periods too high, you will get lower freq
    #  data than you asked for, should fix
    results = []
    times = get_equally_spaced_times(start_time, end_time, period=CHUNK_SIZE[freq])
    if end_time not in times:
        times.append(end_time)

    prev_search_vol = None
    for i in tqdm(range(len(times) - 1)):
        chunk_start_time = times[i]
        chunk_end_time = times[i + 1]
        if i > 0:
            # for chunks after the first, we subtract freq * chunk_scale_periods
            # from the start time to ensure there is an overlap with previous chunk
            chunk_start_time -= pd.Timedelta(
                TIMEDELTA_MAP.get(freq, freq)) * chunk_scale_periods
        # make sure chunk size is sufficiently large so we don't download
        # higher frequency data than desired
        chunk_start_time -= max([timedelta(),
                                 MIN_CHUNK_SIZE[freq] + chunk_start_time -
                                 chunk_end_time])

        search_vol = retry(
            _get_chunk,
            initial_interval=30,
            multiplier=2,
            max_interval=60,
            keywords=keywords,
            start_time=chunk_start_time,
            end_time=chunk_end_time,
            api_key=api_key,
            chunk_max_zero_prop=chunk_max_zero_prop,
            geo=geo,
        )

        if prev_search_vol is not None:
            scaling_factor = compute_scaling_factor(
                search_vol, prev_search_vol,
                raise_if_no_overlapping_rows=raise_if_no_overlapping_rows)
            logger.info(f"Re-scaling search volume using factor:"
                        f" {scaling_factor:.2f}")
            search_vol *= scaling_factor

        results.append(search_vol)
        prev_search_vol = search_vol

    data = pd.concat(results)
    data = data[~data.index.duplicated(keep="last")]
    return data.loc[start_time:end_time]
