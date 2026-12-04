from pytrade.net.constants import USER_AGENT_2
from pytrade.net.http import _send_request, HttpRequest
from pytrade.utils.retry import retry


def get_app_name(app_id: int) -> str:
    """
    Get Apple App Store app name from numeric app ID.
    Uses the official iTunes Lookup API.
    """
    req = HttpRequest(
        base_url="https://itunes.apple.com",
        endpoint="/lookup",
        params={"id": app_id},
        headers={"User-Agent": USER_AGENT_2}
    )

    res = retry(_send_request, args=(req,)).json()
    if "results" in res:
        return res["results"][0]["trackName"]
    raise ValueError(f"Error getting app name; unknown app: {app_id}")
