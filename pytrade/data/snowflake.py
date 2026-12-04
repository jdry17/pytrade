from typing import Optional

import snowflake.connector
from pytrade.utils.profile import load_profile


def get_snowflake_conn(database: Optional[str] = None, schema: Optional[str] = None,
                       profile: Optional[str] = None):
    profile = load_profile(profile)
    return snowflake.connector.connect(
        user=profile.snowflake_user,
        password=profile.snowflake_password,
        account=profile.snowflake_account,
        warehouse=profile.snowflake_warehouse,
        database=database,
        schema=schema,
    )
