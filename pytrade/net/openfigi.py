import logging
from typing import Optional, Dict, List

from pytrade.net.http import HttpRequest, _send_request, HttpMethod
from pytrade.utils.retry import retry
from tqdm import tqdm
import math

BASE_URL = "https://api.openfigi.com"

API_KEY_HEADER = "X-OPENFIGI-APIKEY"

logger = logging.getLogger(__name__)


def get_mapping_values(key: str):
    req = HttpRequest(base_url=BASE_URL, endpoint=f"/v3/mapping/values/{key}")
    res = _send_request(req, raise_for_status=True)
    return res.json()


def search_figis(query: Optional[str] = None, exch_code: Optional[str] = None,
                 mic_code: Optional[str] = None,
                 security_type: Optional[str] = None, api_key: Optional[str] = None):
    headers = {}
    if api_key is not None:
        headers[API_KEY_HEADER] = api_key

    data = {}
    if query is not None:
        data["query"] = query
    if exch_code is not None:
        data["exchCode"] = exch_code
    if mic_code is not None:
        data["micCode"] = mic_code
    if security_type is not None:
        data["securityType"] = security_type

    # def _request():
    #     req = HttpRequest(base_url=BASE_URL, endpoint="/v3/filter", json=data,
    #                       headers=headers, method=HttpMethod.POST)
    #     return retry(_send_request, initial_interval=60, args=(req,)).json()

    results = []
    # res = _request()
    while True:
        req = HttpRequest(base_url=BASE_URL, endpoint="/v3/filter", json=data,
                          headers=headers, method=HttpMethod.POST)
        res = retry(_send_request, initial_interval=60, args=(req,)).json()
        results.extend(res["data"])
        if "next" not in res:
            break
        data["start"] = res["next"]
    return results


def map_data(data: List[Dict], api_key: Optional[str] = None) -> List[Dict]:
    headers = {}
    if api_key is not None:
        headers[API_KEY_HEADER] = api_key

    def _request(_data):
        req = HttpRequest(base_url=BASE_URL, endpoint="/v3/mapping", json=_data,
                          headers=headers, method=HttpMethod.POST)
        return retry(_send_request, initial_interval=60, args=(req,)).json()

    res = []
    for i in tqdm(range(math.ceil(len(data) / 100))):
        res_ = _request(data[i * 100:(i + 1) * 100])
        res.extend(res_)
    return res
