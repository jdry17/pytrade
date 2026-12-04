"""
Google web search via searchapi.io.

Google blocks plain HTTP clients quickly -- CAPTCHA interstitials and 429s within
tens of requests from one IP, and immediately from most datacenter IPs -- so
searches go through searchapi rather than being made directly.
"""
import logging
from typing import Optional, Dict

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

logger = logging.getLogger(__name__)


def search(query: str, api_key: str, num: int = 10,
           location: Optional[str] = None, gl: Optional[str] = None,
           retry_initial_interval: int = 30,
           retry_max_interval: Optional[int] = 300,
           max_tries: int = 3, retry_multiplier: float = 2) -> Dict:
    """
    Runs a google search, returning the full API response.

    Examples
    --------
    ``organic_results`` holds the ranked results, each with position, title, link
    and snippet, and a response may also carry ``knowledge_graph``,
    ``answer_box`` and ``related_searches`` depending on the query.

    Restricting to a site is done in the query itself, as it would be in a browser:

    >>> search("site:instagram.com hollister", api_key)  # doctest: +SKIP
    """
    logger.info(f"Searching google: {query!r}")
    req = HttpRequest(
        base_url="https://www.searchapi.io",
        endpoint="/api/v1/search",
        params={"engine": "google", "q": query, "num": num,
                "location": location, "gl": gl, "api_key": api_key},
    )
    return retry(_send_request, args=(req,),
                 initial_interval=retry_initial_interval,
                 max_interval=retry_max_interval,
                 max_tries=max_tries, multiplier=retry_multiplier).json()
