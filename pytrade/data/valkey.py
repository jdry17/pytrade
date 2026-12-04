import functools
from typing import Optional, Any

import pandas as pd
from glide import BatchOptions
from glide import json_batch, Batch
from glide_sync import (
    GlideClient,
    GlideClientConfiguration,
    NodeAddress,
    ServerCredentials
)
from pytrade.utils.profile import load_profile
from pytrade.utils.serialization import orjson_dumps


@functools.lru_cache(maxsize=None)
def _get_valkey_client(host: str, port: int, db: Optional[int] = 0,
                       username: Optional[str] = None,
                       password: Optional[str] = None, ssl: bool = True):
    return GlideClient.create(
        GlideClientConfiguration(
            addresses=[
                NodeAddress(host=host, port=port),
            ],
            request_timeout=None,
            use_tls=ssl,
            database_id=db,
            credentials=ServerCredentials(username=username, password=password),
        )
    )


def get_valkey_client(profile: Optional[str] = None):
    profile = load_profile(profile)
    return _get_valkey_client(host=profile.valkey_host, port=profile.valkey_port,
                              password=profile.valkey_password,
                              db=profile.valkey_database,
                              username=profile.valkey_user)


def write_data(key: str, data: Any, *,
               profile: Optional[str] = None,
               timeout: Optional[int] = None,
               decimals: Optional[int] = None):
    v = get_valkey_client(profile=profile)
    batch = Batch(is_atomic=False)
    if isinstance(data, (pd.Series, pd.DataFrame)):
        if isinstance(data, pd.Series):
            data = data.to_frame()

        index = data.index
        if isinstance(index, pd.DatetimeIndex):
            index = index.strftime("%Y-%m-%dT%H:%M:%S")

        index = index.tolist()
        columns = data.columns.tolist()
        if decimals is not None:
            data = data.round(decimals)
        data = data.values.T.tolist()

        json_batch.set(batch, f"{key}:index", "$", orjson_dumps(index))
        json_batch.set(batch, f"{key}:columns", "$", orjson_dumps(columns))
        for i, col in enumerate(columns):
            json_batch.set(batch, f"{key}:column:{col}", "$",
                           orjson_dumps(data[i]))
    else:
        json_batch.set(batch, key, "$", orjson_dumps(data))
    v.exec(batch, raise_on_error=False, options=BatchOptions(timeout=timeout))
