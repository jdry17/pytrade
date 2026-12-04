from datetime import datetime
from typing import Literal

import pandas as pd
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.collections import flatten
from pytrade.utils.retry import retry

BASE_URL = "https://public-api.apptweak.com"

RANKINGS_DTYPES = {
    "rank": "Int64",
    "fetch_date": "datetime64[ns]",
    "category_name": "string",
    "chart_type": "string",
    "category": "string",
    "fetch_depth": "Int64",
    "date": "datetime64[ns]",
}

METRICS_DTYPES = {
    "ratings": {
        "value": float,
        "breakdown.1": "Int64",
        "breakdown.2": "Int64",
        "breakdown.3": "Int64",
        "breakdown.4": "Int64",
        "breakdown.5": "Int64",
        "breakdown.total": "Int64",
        "breakdown.avg": float,
        "date": "datetime64[ns]"
    },
    "downloads": {
        "value": float,
        "date": "datetime64[ns]",
        "precision": float
    }
}

CATEGORY_METRICS_DTYPES = {
    "downloads": {
        "date": "datetime64[ns]",
        "category_name": "string",
        "country": "string",
        "downloads": "Int64"
    }
}




def get_countries(store: Literal["ios", "android"], key: str):
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/public/apptweak/countries",
        params={
            "store": store,
        },
        headers={
            "x-apptweak-key": key
        }
    )
    res = retry(_send_request, args=(req,))
    return pd.DataFrame(res.json()["result"]).set_index("code")["name"]


def get_metric(app: str, metric: str, start_date: datetime, end_date: datetime,
               country: str, device: str, key: str):
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/public/store/apps/metrics/history.json",
        params={
            "apps": app,
            "metrics": metric,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "country": country,
            "device": device,
        },
        headers={
            "x-apptweak-key": key
        }
    )
    res = retry(_send_request, args=(req,))
    data = res.json()["result"][app][metric]
    if metric == "ratings":
        data = [flatten(x) for x in data if x["breakdown"] is not None]
    data = pd.DataFrame(data)
    data["date"] = pd.to_datetime(data["date"])
    data = data[METRICS_DTYPES[metric].keys()].astype(METRICS_DTYPES[metric])
    return data.set_index("date")


def get_rankings(
        app: str,
        start_date: datetime,
        end_date: datetime,
        country: str,
        device: str,
        key: str,
):
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/public/store/apps/category-rankings/history.json",
        params={
            "apps": app,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "country": country,
            "device": device,
        },
        headers={"x-apptweak-key": key},
    )
    res = retry(_send_request, args=(req,))

    data = []
    for x in res.json()["result"][app]["rankings"]:
        for y in x["value"]:
            data.append({**y, "date": x["date"]})

    data = pd.DataFrame(data)
    data[["date", "fetch_date"]] = data[["date", "fetch_date"]].apply(
        pd.to_datetime
    )
    data = data[RANKINGS_DTYPES.keys()].astype(RANKINGS_DTYPES)
    return data.set_index(["date", "category"]).sort_index()


def get_category_metrics(
        metric: str,
        category_ids: str,
        countries: str,
        start_date: datetime,
        end_date: datetime,
        type_: Literal["free", "paid"],
        device: Literal["iphone", "android", "ipad"],
        key: str):
    """

    Parameters
    ----------
    metric
    category_ids
        Overall category ID is "0" for iphone and "ALL" for android.
    countries
    start_date
    end_date
    type_
    device
    key

    Returns
    -------

    """
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/public/store/categories/metrics.json",
        params={
            "metric": metric,
            "categories": category_ids,
            "countries": countries,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "type": type_,
            "device": device,
        },
        headers={
            "x-apptweak-key": key
        }
    )
    res = retry(_send_request, args=(req,)).json()["result"]

    data = []
    for k in res:
        data.extend(
            [{"category_name": k, "country": country, **y} for country, items in
             res[k].items() for y in items])
    data = pd.DataFrame(data)
    data["date"] = pd.to_datetime(data["date"])
    data = data[CATEGORY_METRICS_DTYPES[metric].keys()].astype(
        CATEGORY_METRICS_DTYPES[metric])
    data = data.set_index(["date", "country", "category_name"]).sort_index()
    return data[metric]
