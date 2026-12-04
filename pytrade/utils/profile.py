import logging
import os
import typing
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import yaml

PYTRADE_CONFIG_PATH_ENV_VAR = "PYTRADE_CONFIG_PATH"
PYTRADE_PROFILE_ENV_VAR = "PYTRADE_PROFILE"

DEFAULT_PYTRADE_DIR = os.path.expanduser("~/.pytrade")
DEFAULT_PYTRADE_CONFIG_PATH = os.path.join(DEFAULT_PYTRADE_DIR, "config.yml")

POSTGRES_HOST_ENV_VAR = "PYTRADE_POSTGRES_HOST"
POSTGRES_PORT_ENV_VAR = "PYTRADE_POSTGRES_PORT"
POSTGRES_USER_ENV_VAR = "PYTRADE_POSTGRES_USER"
POSTGRES_PASSWORD_ENV_VAR = "PYTRADE_POSTGRES_PASSWORD"
POSTGRES_DATABASE_ENV_VAR = "PYTRADE_POSTGRES_DATABASE"
POSTGRES_APPLICATION_NAME_ENV_VAR = "PYTRADE_POSTGRES_APPLICATION_NAME"
POSTGRES_POOL_SIZE_ENV_VAR = "PYTRADE_POSTGRES_POOL_SIZE"
POSTGRES_ECHO_ENV_VAR = "PYTRADE_POSTGRES_ECHO"
VALKEY_HOST_ENV_VAR = "PYTRADE_VALKEY_HOST"
VALKEY_PORT_ENV_VAR = "PYTRADE_VALKEY_PORT"
VALKEY_USER_ENV_VAR = "PYTRADE_VALKEY_USER"
VALKEY_PASSWORD_ENV_VAR = "PYTRADE_VALKEY_PASSWORD"
VALKEY_DATABASE_ENV_VAR = "PYTRADE_VALKEY_DATABASE"
REDIS_HOST_ENV_VAR = "PYTRADE_REDIS_HOST"
REDIS_PORT_ENV_VAR = "PYTRADE_REDIS_PORT"
REDIS_USER_ENV_VAR = "PYTRADE_REDIS_USER"
REDIS_PASSWORD_ENV_VAR = "PYTRADE_REDIS_PASSWORD"
REDIS_DATABASE_ENV_VAR = "PYTRADE_REDIS_DATABASE"
ARCTIC_URI_ENV_VAR = "PYTRADE_ARCTIC_URI"
ARCTIC_DEFAULT_LIB_ENV_VAR = "PYTRADE_ARCTIC_DEFAULT_LIB"
S3_ACCESS_KEY_ENV_VAR = "PYTRADE_S3_ACCESS_KEY"
S3_SECRET_ENV_VAR = "PYTRADE_S3_SECRET"
S3_ENDPOINT_ENV_VAR = "PYTRADE_S3_ENDPOINT"
S3_READ_TIMEOUT_ENV_VAR = "PYTRADE_S3_READ_TIMEOUT"
IB_GATEWAY_HOST_ENV_VAR = "PYTRADE_IB_GATEWAY_HOST"
IB_GATEWAY_PORT_ENV_VAR = "PYTRADE_IB_GATEWAY_PORT"
IB_ACCOUNT_ID_ENV_VAR = "PYTRADE_IB_ACCOUNT_ID"
OPSGENIE_API_KEY_ENV_VAR = "PYTRADE_OPSGENIE_API_KEY"
OPENFIGI_API_KEY_ENV_VAR = "PYTRADE_OPENFIGI_API_KEY"
SNOWFLAKE_USER = "PYTRADE_SNOWFLAKE_USER"
SNOWFLAKE_PASSWORD = "PYTRADE_SNOWFLAKE_PASSWORD"
SNOWFLAKE_ACCOUNT = "PYTRADE_SNOWFLAKE_ACCOUNT"
SNOWFLAKE_WAREHOUSE = "PYTRADE_SNOWFLAKE_WAREHOUSE"

logger = logging.getLogger(__name__)

# arctic S3 URI example
# s3://{host}:{bucket}?access={access_key}&secret={secret}&port={port}


ENV_VAR_MAP = {
    "postgres_host": POSTGRES_HOST_ENV_VAR,
    "postgres_port": POSTGRES_PORT_ENV_VAR,
    "postgres_user": POSTGRES_USER_ENV_VAR,
    "postgres_password": POSTGRES_PASSWORD_ENV_VAR,
    "postgres_database": POSTGRES_DATABASE_ENV_VAR,
    "postgres_application_name": POSTGRES_APPLICATION_NAME_ENV_VAR,
    "postgres_pool_size": POSTGRES_POOL_SIZE_ENV_VAR,
    "postgres_echo": POSTGRES_ECHO_ENV_VAR,
    "valkey_host": VALKEY_HOST_ENV_VAR,
    "valkey_port": VALKEY_PORT_ENV_VAR,
    "valkey_user": VALKEY_USER_ENV_VAR,
    "valkey_password": VALKEY_PASSWORD_ENV_VAR,
    "valkey_database": VALKEY_DATABASE_ENV_VAR,
    "redis_host": REDIS_HOST_ENV_VAR,
    "redis_port": REDIS_PORT_ENV_VAR,
    "redis_user": REDIS_USER_ENV_VAR,
    "redis_password": REDIS_PASSWORD_ENV_VAR,
    "redis_database": REDIS_DATABASE_ENV_VAR,
    "arctic_uri": ARCTIC_URI_ENV_VAR,
    "arctic_default_lib": ARCTIC_DEFAULT_LIB_ENV_VAR,
    "s3_access_key": S3_ACCESS_KEY_ENV_VAR,
    "s3_secret": S3_SECRET_ENV_VAR,
    "s3_endpoint": S3_ENDPOINT_ENV_VAR,
    "s3_read_timeout": S3_READ_TIMEOUT_ENV_VAR,
    "ib_gateway_host": IB_GATEWAY_HOST_ENV_VAR,
    "ib_gateway_port": IB_GATEWAY_PORT_ENV_VAR,
    "ib_account_id": IB_ACCOUNT_ID_ENV_VAR,
    "opsgenie_api_key": OPSGENIE_API_KEY_ENV_VAR,
    "openfigi_api_key": OPENFIGI_API_KEY_ENV_VAR,
    "snowflake_user": SNOWFLAKE_USER,
    "snowflake_password": SNOWFLAKE_PASSWORD,
    "snowflake_account": SNOWFLAKE_ACCOUNT,
    "snowflake_warehouse": SNOWFLAKE_WAREHOUSE,
}


@dataclass
class Profile:
    """
    arctic_uri
        Arctic URI. E.g., s3://{host}:{bucket}?access={access_key}&secret=
        {secret}&port={port}.
    s3_read_timeout
        Seconds to wait for a response from S3 before giving up. The default is
        generous because completing a large multipart upload leaves the socket
        silent while the store assembles the parts - Spaces sends nothing to keep
        it alive, so the whole assembly counts against this one timeout.
    """
    name: Optional[str] = None

    # TODO: replace with postgres_uri?
    postgres_host: Optional[str] = None
    postgres_port: Optional[int] = None
    postgres_user: Optional[str] = None
    postgres_password: Optional[str] = None
    postgres_database: Optional[str] = None
    postgres_application_name: Optional[str] = None
    postgres_pool_size: int = 10
    postgres_echo: bool = False

    valkey_host: Optional[str] = None
    valkey_port: Optional[int] = None
    valkey_user: Optional[str] = None
    valkey_password: Optional[str] = None
    valkey_database: Optional[int] = None

    redis_host: Optional[str] = None
    redis_port: Optional[int] = None
    redis_user: Optional[str] = None
    redis_password: Optional[str] = None
    redis_database: int = 0

    # TODO: might need to have s3 "section" with access key/ secret
    s3_endpoint: Optional[str] = None
    s3_access_key: Optional[str] = None
    s3_secret: Optional[str] = None
    s3_read_timeout: int = 900

    # TODO: constrain arctic to s3 for which credentials are specified above?
    #  then we could just have options here to specify path to arctic directory
    #  within the bucket
    arctic_uri: Optional[str] = None
    arctic_default_lib: Optional[str] = None

    ib_gateway_host: Optional[str] = None
    ib_gateway_port: Optional[int] = None
    ib_account_id: Optional[str] = None

    opsgenie_api_key: Optional[str] = None
    openfigi_api_key: Optional[str] = None

    snowflake_user: Optional[str] = None
    snowflake_password: Optional[str] = None
    snowflake_account: Optional[str] = None
    snowflake_warehouse: Optional[str] = None

    @property
    def ib_gateway_uri(self):
        return f"https://{self.ib_gateway_host}:{self.ib_gateway_port}"


@lru_cache(maxsize=None)
def _get_profile_dtypes():
    # Field types read straight off Profile's own annotations, so casting an env
    # var (always a raw string) to match stays correct as fields are added/changed
    # without needing a separately-maintained dtype map.
    def _unwrap_optional(tp):
        if typing.get_origin(tp) is typing.Union:
            args = [a for a in typing.get_args(tp) if a is not type(None)]
            if len(args) == 1:
                return args[0]
        return tp

    return {name: _unwrap_optional(tp)
           for name, tp in typing.get_type_hints(Profile).items()}


def _cast_value(arg: str, value: str):
    field_type = _get_profile_dtypes().get(arg, str)
    if field_type is bool:
        return str(value).lower() in ("1", "true", "yes")
    if field_type is int:
        return int(value)
    return value


def get_pytrade_config_path():
    return os.environ.get(PYTRADE_CONFIG_PATH_ENV_VAR,
                          DEFAULT_PYTRADE_CONFIG_PATH)


@lru_cache(maxsize=None)
def get_pytrade_config():
    config_path = get_pytrade_config_path()
    if os.path.exists(config_path):
        with open(config_path, "rb") as f:
            return yaml.safe_load(f)
    raise ValueError(f"Config file doesn't exist: {config_path}")


def _load_profile_from_config_file(name: str) -> Profile:
    config = get_pytrade_config()
    if name in config:
        kwargs = {}
        logger.debug(f"Loading profile: {name}")
        config = config[name]
        for arg, env_var in ENV_VAR_MAP.items():
            # TODO: don'y use env variables if loading named profile?
            value = os.environ.get(env_var, config.get(arg))
            if value is not None:
                kwargs[arg] = _cast_value(arg, value)
        return Profile(name=name, **kwargs)
    raise ValueError(f"Error loading profile: {name}; profile"
                     f" doesn't exist")


def _load_profile_from_env() -> Profile:
    kwargs = {}
    for arg, env_var in ENV_VAR_MAP.items():
        value = os.environ.get(env_var)
        if value is not None:
            kwargs[arg] = _cast_value(arg, value)
    return Profile(**kwargs)


def load_profile(name: Optional[str] = None) -> Profile:
    if name is None:
        name = os.getenv(PYTRADE_PROFILE_ENV_VAR)
    if name is None or name == "":
        return _load_profile_from_env()
    return _load_profile_from_config_file(name)
