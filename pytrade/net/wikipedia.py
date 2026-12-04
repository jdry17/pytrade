import logging
from datetime import datetime
from typing import Collection, Optional, Dict, Union

import pandas as pd
from pytrade.net.constants import USER_AGENT
from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

logger = logging.getLogger(__name__)


def search_pages(srsearch: str, user_agent: str, srlimit: int = 5,
                 srwhat: Optional[str] = None, srsort: Optional[str] = None,
                 project: str = "en.wikipedia.org",
                 proxies: Optional[Dict] = None) -> Dict:
    """
    Searches wikipedia, returning the full API response.

    Examples
    --------
    The ranked matches are under ``query.search``, each with a title, snippet,
    pageid, size and wordcount, alongside a ``query.searchinfo`` total.

    Parameters
    ----------
    srsearch
        The query. Matches page content, and also takes whatever query syntax the
        wiki's search backend implements -- wikipedia runs CirrusSearch, so
        ``intitle:``, ``insource:``, ``incategory:`` and quoted phrases all work.
    user_agent
        Required by the action API, which enforces wikimedia's user agent policy:
        it wants one naming the calling tool and a contact, and answers both a
        browser string and the default library one with a 403.
        https://meta.wikimedia.org/wiki/User-Agent_policy
    srwhat
        Which type of search to run: ``text``, ``title`` or ``nearmatch``. Defaults
        to ``text``. Note wikipedia rejects ``title`` with a ``search-title-disabled``
        error, so restrict to titles with an ``intitle:`` query instead.
    srsort
        Sort order: ``relevance`` (the default), ``just_match``, ``random``,
        ``none``, ``user_random``, or ``incoming_links``, ``last_edit``,
        ``create_timestamp`` and ``title_natural`` each suffixed ``_asc``/``_desc``.

    Notes
    -----
    Parameters of a query submodule carry that submodule's prefix on the wire, so
    ``list=search`` takes ``srsearch``, ``srlimit``, ``srwhat`` and so on, and they
    are named that way here to save translating. Mediawiki documents them under
    their bare names, which makes the prefixed forms hard to search for; the
    authoritative list is generated per wiki, at
    ``/w/api.php?action=help&modules=query%2Bsearch``.
    """
    req = HttpRequest(
        base_url=f"https://{project}",
        endpoint="/w/api.php",
        params={"action": "query", "list": "search", "srsearch": srsearch,
                "srlimit": srlimit, "srwhat": srwhat, "srsort": srsort,
                "format": "json"},
        headers={"User-Agent": user_agent},
        proxies=proxies,
    )
    return retry(_send_request, args=(req,)).json()


def get_page_props(titles: Union[str, Collection[str]], user_agent: str,
                   prop: Union[str, Collection[str]] = "extracts",
                   project: str = "en.wikipedia.org",
                   proxies: Optional[Dict] = None, **kwargs) -> Dict:
    """
    Gets properties of wikipedia pages, returning the full API response.

    Examples
    --------
    Pages come back under ``query.pages``, keyed by page ID, each carrying the
    title and whatever the requested props add. Redirects are resolved, so a page's
    title may differ from the one asked for, and a title that doesn't exist is keyed
    by -1 with a ``missing`` flag rather than raising.

    ``extracts`` gives readable prose but drops the infobox, where an article
    tabulates what it would otherwise only mention in passing -- a company's current
    brands, its officers, its website. ``revisions`` gives the wikitext the infobox
    is written in, so asking for both is the way to have each. ``rvsection=0``
    limits the wikitext to the lead, which is where the infobox sits, for a fifth of
    the bytes:

    >>> res = get_page_props(  # doctest: +SKIP
    ...     "Nike, Inc.", ua, prop=("extracts", "revisions"), explaintext=1,
    ...     rvprop="content", rvslots="main", rvsection=0)
    >>> page = next(iter(res["query"]["pages"].values()))  # doctest: +SKIP
    >>> page["extract"], page["revisions"][0]["slots"]["main"]["*"]  # doctest: +SKIP

    Parameters
    ----------
    user_agent
        Required by the action API, which enforces wikimedia's user agent policy:
        it wants one naming the calling tool and a contact, and answers both a
        browser string and the default library one with a 403.
        https://meta.wikimedia.org/wiki/User-Agent_policy
    prop
        Which prop modules to engage. Any the wiki has works; the ones worth
        knowing are ``extracts`` and ``revisions``.
    **kwargs
        Passed through as query parameters, which is how each prop module is
        configured -- ``explaintext``, ``exsectionformat``, ``exintro`` for
        extracts, ``rvprop``, ``rvslots``, ``rvsection`` for revisions. A module's
        parameters are only recognised when that module is in ``prop``, and an
        unrecognised one is reported under ``warnings`` rather than raising, so a
        typo here is quiet. Overrides the defaults set below.

    Notes
    -----
    A prop module's parameters carry that module's prefix, so ``extracts`` takes
    ``exintro`` and ``revisions`` takes ``rvsection``. Mediawiki documents them
    under their bare names, which makes the prefixed forms hard to search for; the
    authoritative list per module is generated per wiki, at
    ``/w/api.php?action=help&modules=query%2Brevisions``.

    The response is in the API's legacy format, since ``formatversion`` is unset:
    ``query.pages`` is keyed by page ID rather than being a list, and a revision's
    wikitext is under the ``*`` key rather than ``content``.
    """
    if not isinstance(titles, str):
        titles = "|".join(titles)
    if not isinstance(prop, str):
        prop = "|".join(prop)
    req = HttpRequest(
        base_url=f"https://{project}",
        endpoint="/w/api.php",
        params={"action": "query", "prop": prop, "titles": titles,
                "redirects": 1, "format": "json", **kwargs},
        headers={"User-Agent": user_agent},
        proxies=proxies,
    )
    return retry(_send_request, args=(req,)).json()


def get_page_views(page: str, start_time: datetime,
                   end_time: Optional[datetime], agent: str = "user",
                   project: str = "en.wikipedia.org",
                   proxies: Optional[Dict] = None,
                   user_agent: Optional[str] = None):
    if user_agent is None:
        user_agent = USER_AGENT
    if end_time is None:
        end_time = datetime.utcnow()

    start_date_str = start_time.strftime("%Y%m%d")
    end_date_str = end_time.strftime("%Y%m%d")
    req = HttpRequest(
        base_url="https://wikimedia.org",
        endpoint=(f"/api/rest_v1/metrics/pageviews/per-article/{project}/"
                  f"all-access/{agent}/{page}/daily/{start_date_str}/{end_date_str}"),
        headers={"User-Agent": user_agent},
        proxies=proxies,
    )
    res = retry(_send_request, args=(req,))

    data = pd.DataFrame(res.json()["items"])
    data["time"] = pd.to_datetime(data["timestamp"], format="%Y%m%d%H")
    return data.set_index("time")["views"].sort_index()
