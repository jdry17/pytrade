import functools
import logging
from datetime import datetime
from typing import Collection
from typing import Optional, Dict, List, Union, Callable
from urllib.parse import quote

import pandas as pd
import redis
from pytrade.utils.pandas import replace_level, pandas_to_json
from pytrade.utils.profile import load_profile
from pytrade.utils.random import generate_uid
from pytrade.utils.serialization import json_dumps

logger = logging.getLogger(__name__)


@functools.lru_cache(maxsize=None)
def _get_redis_client(host: str, port: int, db: int = 0,
                      username: Optional[str] = None,
                      password: Optional[str] = None, ssl: bool = False):
    return redis.Redis(
        host=host, port=port, db=db, username=username,
        password=password, decode_responses=True, ssl=ssl
    )


def get_redis_client(profile: Optional[str] = None):
    profile = load_profile(profile)
    return _get_redis_client(host=profile.redis_host, port=profile.redis_port,
                             password=profile.redis_password,
                             db=profile.redis_database,
                             username=profile.redis_user)


def _encode(s: str) -> str:
    replacements = {
        "(": "%28",
        ")": "%29",
        ",": "%2C"
    }
    for char, code in replacements.items():
        s = s.replace(char, code)
    return s


def write_ts(
        key: str,
        data: Union[pd.Series, pd.DataFrame],
        *,
        suffix_fn: Optional[Callable[[Dict], str]] = None,
        labels: Optional[Dict[str, str]] = None,
        profile: Optional[str] = None,
        decimals: Optional[int] = None,
        transaction: bool = False
):
    """
    Writes data to redis.

    Parameters
    ----------
    key
    data
    suffix_fn
    labels
    profile
    decimals
    transaction
    """
    c = get_redis_client(profile=profile)
    pipe = c.pipeline(transaction=transaction)
    pipe_ts = pipe.ts()

    if labels is None:
        labels = {}

    if suffix_fn is None:
        suffix_fn = lambda l: generate_uid(6)

    data = data.copy(deep=False)
    if decimals is not None:
        data = data.round(decimals)

    if isinstance(data, pd.DataFrame):
        if any(x is None for x in data.columns.names):
            raise ValueError("Error writing time series; unnamed column index level")
        data = data.stack()

    if any(x is None for x in data.index.names):
        raise ValueError("Error writing time series; unnamed index level")

    def write_(k: str, s: pd.Series, l: Dict):
        s = s.dropna()
        pipe.delete(k)
        pipe_ts.create(k, labels=l)
        if not s.empty:
            pipe_ts.madd([(k, *x) for x in list(s.items())])

    nlevels = data.index.nlevels
    if nlevels > 1:
        data.index = replace_level(data.index, data.index.get_level_values(0).astype(
            "datetime64[ms]").astype("int64"), level=0)
        level_names = data.index.names[1:]
        for unique_ in data.index.droplevel(0).unique():
            if nlevels == 2:
                unique_ = tuple([unique_])
            labels_ = labels.copy()
            labels_.update(dict(zip(level_names, unique_)))
            # encode label values since brackets and commas aren't allowed
            labels_ = {k: _encode(str(v)) for k, v in labels_.items()}
            write_(
                k=f"{key}:{suffix_fn(labels_)}",
                s=data.xs(unique_, level=list(range(1, nlevels))).dropna(),
                l=labels_
            )
    else:
        data.index = data.index.astype("datetime64[ms]").astype("int64")
        write_(k=f"{key}:{suffix_fn(labels)}", s=data, l=labels)

    pipe.execute()


def write_json(
        key: str,
        obj: Union[pd.DataFrame, pd.Series, dict, list],
        *,
        labels: Optional[Dict[str, str]] = None,
        by: Optional[List[str]] = None,
        profile: Optional[str] = None,
        decimals: Optional[int] = None,
        transaction: bool = False,
        orient: Optional[str] = "split",
):
    """
    Writes a DataFrame, Series, or JSON-serializable object to Redis as JSON.

    Labels are sorted alphabetically and encoded in the key name::

        {key}:{k1=v1}:{k2=v2}:...

    Parameters
    ----------
    key
        Base key prefix (e.g. ``"json:capiq_financials"``).
    obj
        Data to write. DataFrames and Series are serialised via pandas_to_json;
        other types via json_dumps.
    labels
        Labels encoded in the key name. Keys are sorted alphabetically so the
        label string is deterministic.
    by
        DataFrame column(s) to group by. Each group is written to its own key
        with the group column values appended to ``labels``.
    profile
    decimals
        Round numeric values to this many decimal places before writing.
    transaction
    orient

    Returns
    -------
    List[str]
        Redis keys written.
    """
    if labels is None:
        labels = {}

    client = get_redis_client(profile=profile)
    pipe = client.pipeline(transaction=transaction)

    def _make_key(labels_: Dict) -> str:
        parts = ":".join(f"{k}={_encode(str(v))}" for k, v in sorted(labels_.items()))
        return f"{key}:{parts}" if parts else key

    def _serialize(d) -> str:
        if isinstance(d, (pd.DataFrame, pd.Series)):
            if decimals is not None:
                d = d.round(decimals)
            # must pass date_unit="ms" below otherwise error
            return pandas_to_json(d, orient=orient, date_unit="ms", date_format="epoch")
        return json_dumps(d)

    def _write(d, labels_: Dict):
        key_and_labels = _make_key(labels_)
        pipe.delete(key_and_labels)
        pipe.execute_command("JSON.SET", key_and_labels, "$", _serialize(d))

    if by is not None and isinstance(obj, pd.DataFrame):
        for group_vals, group_df in obj.groupby(by):
            if not isinstance(group_vals, tuple):
                group_vals = (group_vals,)
            labels_ = {**labels, **{col: str(val) for col, val in zip(by, group_vals)}}
            _write(group_df, labels_)
    else:
        _write(obj, labels)

    pipe.execute()


def query_index(
        labels: Dict[str, Union[str, List[str]]],
        *,
        profile: Optional[str] = None,
) -> Dict[str, Dict[str, str]]:
    """
    Queries the RedisTimeSeries index for keys matching the given label filters.

    Parameters
    ----------
    labels
        Dict of label filters. A list value means the label can take any
        value in the list.
    profile

    Returns
    -------
    Dict mapping each matching key to its labels dict.
    """
    c = get_redis_client(profile=profile)

    filters = []
    for k, v in labels.items():
        if isinstance(v, list):
            filters.append(f"{k}=({','.join(str(x) for x in v)})")
        else:
            filters.append(f"{k}={v}")

    keys = c.ts().queryindex(filters)

    pipe = c.pipeline(transaction=False)
    pipe_ts = pipe.ts()
    for key in keys:
        pipe_ts.info(key)
    infos = pipe.execute()

    return {key: info.labels for key, info in zip(keys, infos)}


def read_ts(
        labels: Dict[str, Union[str, List[str]]],
        *,
        start_time: Union[datetime, str] = "-",
        end_time: Union[datetime, str] = "+",
        profile: Optional[str] = None,
        filter_by_ts: Optional[Collection[datetime]] = None,
) -> pd.Series:
    """
    Reads time series from redis.

    Parameters
    ----------
    labels
        Dict of label filters. A list value means the label can take any
        value in the list.
    start_time
    end_time
    profile
    """
    c = get_redis_client(profile=profile)

    if isinstance(start_time, datetime):
        start_time = int(start_time.timestamp() * 1000)
    if isinstance(end_time, datetime):
        end_time = int(end_time.timestamp() * 1000)
    if filter_by_ts is not None:
        filter_by_ts = [int(x.timestamp() * 1000) for x in filter_by_ts]

    filters = []
    for k, v in labels.items():
        if isinstance(v, list):
            filters.append(f"{k}=({','.join(str(x) for x in v)})")
        else:
            filters.append(f"{k}={v}")

    # result format: [{"key": [labels_dict, [(timestamp, value), ...]]}, ...]
    result = c.ts().mrange(start_time, end_time, filters, with_labels=True,
                           filter_by_ts=filter_by_ts)

    series_list = []
    for item in result:
        for key, (labels_, samples) in item.items():
            if not samples:
                continue
            timestamps, values = zip(*samples)
            datetimes = pd.to_datetime(list(timestamps), unit="ms")
            n = len(datetimes)

            idx_arrays = [datetimes]
            idx_names = [None]
            for name, val in labels_.items():
                idx_arrays.append([val] * n)
                idx_names.append(name)

            if len(idx_arrays) > 1:
                idx = pd.MultiIndex.from_arrays(idx_arrays, names=idx_names)
            else:
                idx = datetimes
            series_list.append(pd.Series(list(values), index=idx, dtype=float))

    if not series_list:
        return pd.Series(dtype=float)

    return pd.concat(series_list).sort_index()


def delete(
        keys: Union[str, List[str]],
        *,
        profile: Optional[str] = None,
) -> int:
    c = get_redis_client(profile=profile)
    if isinstance(keys, str):
        keys = [keys]
    if not keys:
        return 0
    return c.delete(*keys)
