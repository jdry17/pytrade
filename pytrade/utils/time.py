import logging
import random
import time as time_
from datetime import datetime, timedelta, date, time, timezone
from typing import Union, Tuple, List

import pandas as pd
from pandas.tseries.offsets import BaseOffset

logger = logging.getLogger(__name__)

ISO_8601_FORMAT = "%Y-%m-%dT%H:%M:%S"


def normalize(d: datetime):
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def sleep(secs: Union[int, Tuple[int, int]]) -> None:
    if isinstance(secs, int) and secs == 0:
        return
    if isinstance(secs, tuple):
        secs = random.uniform(*secs)
    logger.debug(f"Sleeping for {secs:.2f}s")
    time_.sleep(secs)


def date_to_datetime(d: date) -> datetime:
    return datetime.combine(d, time())


def sleep_until(time: datetime):
    # time must be UTC!
    now = datetime.utcnow()
    secs = (time - now).total_seconds()
    if secs > 0:
        time_.sleep(secs)


def time_range(start_time: datetime, end_time: datetime,
               freq: str, normalize: bool = False) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.date_range(start_time, end_time, freq=freq,
                                          normalize=normalize),
                            name="time")


def get_equally_spaced_times(start_time: datetime, end_time: datetime,
                             period: Union[BaseOffset, timedelta, str],
                             inclusive: str = "both") -> List[datetime]:
    """
    Times from start_time to end_time, period apart.

    period is anything pd.date_range takes as a freq: a timedelta, an offset alias
    like "MS" for calendar months, or the offset such an alias parses to. Unlike a
    span size read off a command line, an alias here is unambiguous -- date_range
    has only the one string grammar, in which MS is month start and ms milliseconds.
    inclusive controls the endpoints -- "left" for the half-open [start, end)
    convention. Note pandas keeps the single point when start_time == end_time,
    whatever inclusive says.
    """
    return pd.date_range(start_time, end_time, freq=period,
                         inclusive=inclusive).to_pydatetime().tolist()


def get_utc_ts():
    return datetime.now(timezone.utc).timestamp()
