from typing import Optional

from bs4 import BeautifulSoup

from pytrade.net.constants import USER_AGENT_2
from pytrade.net.http import _send_request, HttpRequest
from pytrade.utils.retry import retry


def get_app_name(app_id: str) -> Optional[str]:
    req = HttpRequest(
        base_url="https://play.google.com",
        endpoint="/store/apps/details",
        params={"id": app_id},
        headers={
            "User-Agent": USER_AGENT_2,
        }
    )
    res = retry(_send_request, args=(req,))
    soup = BeautifulSoup(res.text, "html.parser")
    span = soup.find("span", {"itemprop": "name"})
    if span:
        return span.get_text(strip=True)
    raise ValueError(f"Error getting app name; unknown app: {app_id}")
