import json
from typing import Dict, Optional

from bs4 import BeautifulSoup

from pytrade.net.constants import USER_AGENT_2
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry


def _get_user_info(username: str, proxies: Optional[Dict] = None):
    """
    Gets user info.

    Parameters
    ----------
    username
        May be handle or account ID.
    proxies
        Passed to requests, e.g. {"https": "http://user:pass@host:port"}.

    Returns
    -------
    User info.
    """
    req = HttpRequest(base_url="https://www.tiktok.com", endpoint=f"/@{username}",
                      headers={"User-Agent": USER_AGENT_2}, proxies=proxies)
    res = _send_request(req)
    soup = BeautifulSoup(res.content, features="lxml")
    data = json.loads(
        soup.find("script", {"id": "__UNIVERSAL_DATA_FOR_REHYDRATION__"}).text)
    return data["__DEFAULT_SCOPE__"]["webapp.user-detail"]["userInfo"]


def get_user_info(username: str, proxies: Optional[Dict] = None,
                  retry_initial_interval: int = 30,
                  retry_max_interval: int = 120,
                  retry_max_tries: Optional[int] = 3, retry_multiplier: float = 2):
    """
    Notes
    -----
    User ID can be found at res["user"]["id"]
    """
    return retry(_get_user_info, username=username, proxies=proxies,
                 initial_interval=retry_initial_interval,
                 max_interval=retry_max_interval,
                 max_tries=retry_max_tries, multiplier=retry_multiplier)
