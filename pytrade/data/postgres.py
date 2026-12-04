import functools
import io
import logging
import math
from enum import Enum
from typing import Any, Dict, Optional

import pandas as pd
import psycopg2
import psycopg2.extensions
import psycopg2.extras
import sqlalchemy as sa
from psycopg2 import sql
from tqdm import tqdm

from pytrade.utils.profile import load_profile, Profile

logger = logging.getLogger(__file__)


def _adapt_float_nan_as_null(value: float) -> psycopg2.extensions.ISQLQuote:
    """
    Adapt a float for psycopg2, mapping NaN to SQL NULL.

    Parameters
    ----------
    value : float
        The value being bound into a query.

    Returns
    -------
    psycopg2.extensions.ISQLQuote
        ``AsIs("NULL")`` if ``value`` is NaN, otherwise the normal
        ``Float`` adapter for ``value``.

    Examples
    --------
    >>> _adapt_float_nan_as_null(float("nan")).getquoted()
    b'NULL'
    >>> _adapt_float_nan_as_null(1.5).getquoted()
    b'1.5'
    """
    if math.isnan(value):
        return psycopg2.extensions.AsIs("NULL")
    return psycopg2.extensions.Float(value)


# Firm-wide policy: never persist NaN in Postgres. Unlike NULL, NaN is a real
# (non-null) IEEE-754 float value, so `x IS NULL` silently fails to find it and
# aggregates like SUM/AVG propagate it instead of skipping it the way they do
# for NULL -- both are easy ways for missing data to corrupt a query without
# raising. Registering this once, here, covers every write that goes through
# psycopg2 (raw execute, SQLAlchemy `insert`, etc.) across every repo that
# uses `sqlalchemy_engine()`/`psycopg2_conn()`, without relying on each call
# site to remember to sanitize NaN -> None itself. Only `float` is registered:
# numpy.float64 is a genuine `float` subclass so it's already covered, and
# pandas' `to_dict(orient="records")` (what every loader's write_fn uses)
# already converts float32/float64 columns to native Python float before
# psycopg2 ever sees them.
psycopg2.extensions.register_adapter(float, _adapt_float_nan_as_null)


class WriteMode(Enum):
    REPLACE = 0
    UPDATE = 1
    APPEND = 2
    PARALLEL_WRITE = 3
    PARALLEL_APPEND = 4


def _get_table_identifier(table: str, schema: Optional[str]):
    objs = []
    if schema:
        objs.append(schema)
    objs.append(table)
    return sql.Identifier(*objs)


def _get_table_literal(table: str, schema: Optional[str]):
    objs = []
    if schema:
        objs.append(schema)
    objs.append(table)
    return sql.Literal(".".join(objs))


def psycopg2_conn() -> psycopg2.extensions.connection:
    # TODO: ok to always create new connection?
    profile = load_profile()
    return psycopg2.connect(user=profile.postgres_user,
                            password=profile.postgres_password,
                            host=profile.postgres_host,
                            port=profile.postgres_port,
                            database=profile.postgres_database)


def write_data(conn: sa.Connection, data: pd.DataFrame, table: str,
               schema: Optional[str] = None) -> None:
    """Bulk-load a DataFrame into a Postgres table using COPY FROM STDIN."""
    buf = io.StringIO()
    data.to_csv(buf, index=False, header=False)
    buf.seek(0)
    table_ref = _get_table_identifier(table, schema)
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in data.columns)
    copy_sql = sql.SQL("COPY {table} ({cols}) FROM STDIN WITH (FORMAT CSV)").format(
        table=table_ref, cols=cols,
    )
    cursor = conn.connection.cursor()
    cursor.copy_expert(copy_sql.as_string(cursor), buf)


def read_data(conn: sa.Connection, query, params: Optional[Dict] = None,
              chunk_size: Optional[int] = None, dtypes: Optional[Dict[str, Any]] = None,
              total: Optional[int] = None) -> pd.DataFrame:
    """Fetch a query's results, streaming in chunks to keep peak memory down."""
    if chunk_size is not None and conn.get_execution_options().get("stream_results") is not True:
        raise ValueError(
            "read_data called with chunk_size set but conn wasn't opened with "
            "stream_results=True -- chunking would fetch the full result set into "
            "memory before splitting it, defeating the point; open the connection "
            "with .execution_options(stream_results=True)")

    if chunk_size is None:
        return pd.read_sql(query, conn, params=params, dtype=dtypes)

    chunks = []
    reader = pd.read_sql(query, conn, params=params, chunksize=chunk_size, dtype=dtypes)
    with tqdm(total=total) as pbar:
        for chunk in reader:
            chunks.append(chunk)
            pbar.update(len(chunk))
    return pd.concat(chunks, ignore_index=True)


# as per sqlalchemy guidance, cache engine below so all connections are drawn from common connection pool
# see here for more details: https://docs.sqlalchemy.org/en/21/core/engines.html#pooling
# note that the engine created below owns the connection pool which connections are drawn from
@functools.lru_cache(maxsize=None)
def sqlalchemy_engine(profile: Optional[str] = None):
    profile: Profile = load_profile(profile)
    url = sa.engine.URL.create(
        "postgresql+psycopg2", username=profile.postgres_user,
        password=profile.postgres_password,
        host=profile.postgres_host, port=profile.postgres_port,
        database=profile.postgres_database
    )
    # a connection idle for ~15-30 min gets silently dropped somewhere between us and
    # tiger data (confirmed via packet capture: no FIN/RST at all until the connection
    # is next used, at which point it fails fast) - keepalives below were confirmed by
    # test to keep a connection alive through 35+ min of otherwise-idle time
    connect_args = {
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3
    }
    if profile.postgres_application_name is not None:
        connect_args["application_name"] = profile.postgres_application_name
    # pool_pre_ping makes sqlalchemy test a connection is alive at the moment it is checked
    # out of the pool, rather than assuming it's still open
    return sa.create_engine(
        url, echo=profile.postgres_echo, future=True,
        pool_size=profile.postgres_pool_size, max_overflow=0, pool_pre_ping=True,
        connect_args=connect_args
    )
