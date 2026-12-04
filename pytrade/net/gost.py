import logging
from typing import Optional, Tuple
from urllib.parse import unquote, urlparse

from pytrade.net.http import HttpMethod, HttpRequest, _send_request

logger = logging.getLogger(__name__)

# what gost names the chain its -F flag creates
DEFAULT_CHAIN = "chain-0"


def update_chain(gost_url: str, proxy: str, chain: str = DEFAULT_CHAIN,
                 auth: Optional[Tuple[str, str]] = None) -> None:
    """
    Points a running gost's chain at proxy, through its REST API -- gost_url is
    the -api address, not the proxy's -- so it forwards through a new upstream, a
    new sticky session say, without restarting it. Only new connections use it;
    ones already open stay on the old.

    Examples
    --------
    gost started as

        gost -api :18081 -L http://:18080 -F http://user_session-aaaa1111:pass@host:1337

    is moved to a new session with

    >>> update_chain("http://127.0.0.1:18081", "http://user_session-bbbb2222:pass@host:1337")
    """
    url = urlparse(proxy)
    # gost resolves hostnames at the proxy for socks5 anyway, and has no socks5h
    connector = {"type": {"socks5h": "socks5"}.get(url.scheme, url.scheme)}
    if url.username is not None:
        connector["auth"] = {"username": unquote(url.username),
                             "password": unquote(url.password or "")}
    # replaces the chain whole, so the node is given in full
    chain_config = {"hops": [{"nodes": [{"addr": f"{url.hostname}:{url.port}",
                                         "connector": connector}]}]}
    _send_request(HttpRequest(gost_url, f"/config/chains/{chain}", method=HttpMethod.PUT,
                              json=chain_config, auth=auth))
    logger.info(f"Set gost chain {chain} to {url.hostname}:{url.port}")
