import math
from typing import Union, Collection, Dict, Optional

import pandas as pd
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.collections import ensure_list
from pytrade.utils.retry import retry


def get_handles(
        channel_id: Union[str, Collection[str]], api_key: str
) -> Dict[str, str]:
    channel_ids = ensure_list(channel_id)
    handles = {}
    for i in range(math.ceil(len(channel_ids) / 50)):
        channel_ids_ = channel_ids[i * 50: (i + 1) * 50]
        req = HttpRequest(
            base_url="https://www.googleapis.com",
            endpoint="/youtube/v3/channels",
            params={
                "part": "snippet",
                "id": ",".join(channel_ids_),
                "key": api_key,
                "resultsPerPage": 50,
            },
        )
        res = retry(_send_request, args=(req,)).json()
        if res["pageInfo"]["totalResults"] > 0:
            handles.update({x["id"]: x["snippet"]["customUrl"][1:] for x in
                            res["items"] if "customUrl" in x["snippet"]})
    return handles


def get_channel_stats(channel_id: Union[str, Collection[str]],
                      api_key: str) -> pd.DataFrame:
    channel_ids = ensure_list(channel_id)
    stats = []
    for i in range(math.ceil(len(channel_ids) / 50)):
        channel_ids_ = channel_ids[i * 50: (i + 1) * 50]
        req = HttpRequest(
            base_url="https://www.googleapis.com",
            endpoint="/youtube/v3/channels",
            params={
                "part": "statistics",
                "id": ",".join(channel_ids_),
                "key": api_key,
                "resultsPerPage": 50,
            },
        )
        res = retry(_send_request, args=(req,)).json()
        if res["pageInfo"]["totalResults"] > 0:
            stats.extend(
                [
                    {
                        "id": x["id"],
                        "viewCount": int(x["statistics"]["viewCount"]),
                        "subscriberCount": int(x["statistics"]["subscriberCount"]),
                        "videoCount": int(x["statistics"]["videoCount"])
                    } for x in
                    res["items"]])
    # TODO: handle case where no data returned
    stats = pd.DataFrame(stats)
    return stats.set_index("id")


def get_channel_id(api_key, handle: Optional[str] = None,
                   username: Optional[str] = None,
                   retry_initial_interval: int = 30,
                   retry_max_interval: Optional[int] = 60,
                   max_tries: int = 3,
                   retry_multiplier: float = 2):
    if (handle is None and username is None) or (handle is not None and username is not None):
        raise ValueError("Either handle or username must be provided.")
    params = {
        "part": "id",
        "key": api_key
    }
    if handle is not None:
        name = f"@{handle}"
        params["forHandle"] = handle
    else:
        name = f"{username}"
        params["forUsername"] = username
    req = HttpRequest(
        base_url="https://www.googleapis.com",
        endpoint="/youtube/v3/channels",
        params=params,
    )
    res = retry(_send_request, args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=max_tries,
                multiplier=retry_multiplier).json()
    if res["pageInfo"]["totalResults"] > 0:
        return res["items"][0]["id"]
    raise ValueError(f"Unknown channel ID for: {name}")
