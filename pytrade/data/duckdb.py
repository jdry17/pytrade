import logging
from typing import Optional

import duckdb

from pytrade.utils.profile import load_profile

logger = logging.getLogger(__name__)


def _register_s3_secret(con: "duckdb.DuckDBPyConnection", profile) -> None:
    """Register the profile's S3 credentials so duckdb can read/write s3:// paths."""
    # duckdb wants a bare host, and signs with the region -- which for DO Spaces is
    # the first label of the endpoint (lon1, nyc3, ...)
    endpoint = profile.s3_endpoint.split("://")[-1].rstrip("/")

    con.execute("INSTALL httpfs; LOAD httpfs")
    con.execute(f"""
        CREATE OR REPLACE SECRET s3 (
            TYPE S3,
            KEY_ID '{profile.s3_access_key}',
            SECRET '{profile.s3_secret}',
            ENDPOINT '{endpoint}',
            REGION '{endpoint.split(".")[0]}'
        )
    """)


def get_duckdb_conn(
        database: str = ":memory:",
        temp_dir: Optional[str] = None,
        memory_limit: Optional[str] = None,
        profile: Optional[str] = None,
) -> "duckdb.DuckDBPyConnection":
    """
    Return a duckdb connection configured against the same S3 store as open_file.

    Unlike sqlalchemy_engine and get_arctic_client this is deliberately not cached:
    a duckdb connection carries session state (settings, registered views, temp
    tables), so sharing one between callers would be action at a distance.

    Args:
        database: duckdb database; in-memory by default
        temp_dir: where to spill when an operation exceeds memory_limit. Without it
            duckdb can refuse to spill and fail instead, so set it for large sorts
        memory_limit: e.g. "8GB"; duckdb otherwise takes ~80% of system memory
        profile: profile to take S3 credentials from, or the active one

    Examples
    --------
    >>> con = get_duckdb_conn(temp_dir="/tmp/duckdb")  # doctest: +SKIP
    >>> con.execute("SELECT count(*) FROM read_parquet('s3://bucket/*.parquet')")  # doctest: +SKIP
    """
    profile = load_profile(profile)
    con = duckdb.connect(database)

    if profile.s3_endpoint and profile.s3_access_key:
        _register_s3_secret(con, profile)
    else:
        logger.warning("No S3 credentials in profile; duckdb cannot read s3:// paths")

    if temp_dir is not None:
        con.execute(f"SET temp_directory = '{temp_dir}'")
    if memory_limit is not None:
        con.execute(f"SET memory_limit = '{memory_limit}'")

    return con
