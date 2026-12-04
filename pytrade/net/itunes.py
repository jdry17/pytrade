"""
iTunes Search API.

Apple's app catalogue search. Public, unauthenticated and documented, so unlike the
Play Store there's no need to go via a search engine to find an app's store ID.
"""
import logging
from typing import Optional, Dict

from pytrade.net.constants import USER_AGENT
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

logger = logging.getLogger(__name__)


def search_apps(term: str, country: str = "us", limit: int = 10,
                entity: str = "software", proxies: Optional[Dict] = None,
                user_agent: Optional[str] = None) -> Dict:
    """
    Searches the app store, returning the full API response.

    Examples
    --------
    Each entry of ``results`` describes an app. ``trackId`` is the numeric ID used
    in App Store URLs, and ``sellerName`` is the developer, which is a far better
    signal than ``trackName`` when deciding whether an app belongs to a brand --
    Nike's app is called "Nike: Shoes, Apparel, Stories" but its seller is just
    "Nike, Inc.".
    """
    if user_agent is None:
        user_agent = USER_AGENT
    req = HttpRequest(
        base_url="https://itunes.apple.com",
        endpoint="/search",
        params={"term": term, "country": country, "entity": entity,
                "limit": limit},
        headers={"User-Agent": user_agent},
        proxies=proxies,
    )
    return retry(_send_request, args=(req,)).json()
