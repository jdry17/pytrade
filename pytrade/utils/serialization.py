import json
from datetime import datetime

import orjson
import pandas as pd


class JSONEncoder(json.JSONEncoder):
    def __init__(self, *args, date_format: str = "iso", date_unit: str = "ms",
                 **kwargs):
        super().__init__(*args, **kwargs)
        self.date_format = date_format
        self.date_unit = date_unit

        # map units to multipliers
        self._unit_multipliers = {
            "ns": 1_000_000_000,
            "us": 1_000_000,
            "ms": 1_000,
            "s": 1
        }

    def default(self, obj):
        if isinstance(obj, set):
            return list(obj)

        if isinstance(obj, datetime):
            if self.date_format == "iso":
                return obj.isoformat()

            if self.date_format == "epoch":
                ts = obj.timestamp()  # seconds as float
                multiplier = self._unit_multipliers.get(self.date_unit)
                if multiplier is None:
                    raise ValueError(f"Unsupported date_unit: {self.date_unit}")
                return int(ts * multiplier)

            raise ValueError(f"Unsupported date_format: {self.date_format}")

        return super().default(obj)


# deprecated - use orjson_dumps instead
def json_dumps(obj, **kwargs):
    return json.dumps(obj, cls=JSONEncoder, **kwargs)


def orjson_handler(obj):
    if isinstance(obj, pd.Index):
        return obj.tolist()
    if isinstance(obj, pd.Timestamp):
        return obj.to_pydatetime()
    raise TypeError


def orjson_dumps(obj, **kwargs):
    """
    Much faster than json_dumps.
    """
    return orjson.dumps(obj, default=orjson_handler, **kwargs)
