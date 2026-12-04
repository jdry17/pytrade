import csv
import io
import logging
from typing import Dict, List, Literal, Optional

from pytrade.net.http import HttpMethod, HttpRequest, _send_request

BASE_URL = "https://api-eit.refinitiv.com/permid"

ACCESS_TOKEN_HEADER = "x-ag-access-token"

logger = logging.getLogger(__name__)


def search_entities(
    query: str,
    access_token: Optional[str] = None,
    entity_type: Optional[Literal["all", "organization", "instrument", "quote"]] = None,
    num: Optional[Literal[5, 10, 20, 50, 100]] = None,
    start: Optional[int] = None,
    order: Optional[Literal["rel", "az", "za"]] = None,
    fmt: Optional[Literal["JSON", "XML"]] = None,
):
    """Search the LSEG / Refinitiv PermID Entity Search API.

    Args:
        query: Mandatory search string. Supports plain text (e.g. "Microsoft"),
            RIC symbols (e.g. "MSFT.O"), and field-prefixed expressions such as
            ``ticker:TRI``, ``name:microsoft``, ``permid:4295861160``, or
            ``lei:INR2EJN1ERAN0W5ZP974``.
        access_token: PermID API access token. When provided it is sent via the
            ``x-ag-access-token`` request header. If *None* the token must
            already be embedded in *query* or supplied through another
            out-of-band mechanism.
        entity_type: Restrict results to a single entity class. One of
            ``"organization"``, ``"instrument"``, ``"quote"``, or ``"all"``
            (API default).
        num: Maximum number of results returned *per entity type*. Accepted
            values are 5 (API default), 10, 20, 50, and 100.
        start: 1-based index of the first result to return, enabling
            pagination across pages.
        order: Result sort order. ``"rel"`` = relevance (API default),
            ``"az"`` = ascending alphabetical, ``"za"`` = descending
            alphabetical.
        fmt: Response format. ``"JSON"`` (API default) or ``"XML"``.

    Returns:
        Parsed JSON response as a dict (or raw text when *fmt* is ``"XML"``).
    """
    params: dict = {"q": query}

    if entity_type is not None:
        params["entitytype"] = entity_type
    if num is not None:
        params["num"] = num
    if start is not None:
        params["start"] = start
    if order is not None:
        params["order"] = order
    if fmt is not None:
        params["format"] = fmt

    headers: dict = {}
    if access_token is not None:
        headers[ACCESS_TOKEN_HEADER] = access_token

    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/search",
        params=params,
        headers=headers or None,
    )

    res = _send_request(req)

    if fmt == "XML":
        return res.text
    return res.json()


# ---------------------------------------------------------------------------
# Record Matching
# ---------------------------------------------------------------------------

#: Maximum records per request per entity type.
_MATCH_LIMITS: Dict[str, int] = {
    "Organization": 1000,
    "Instrument": 1000,
    "Quote": 1000,
    "Person": 400,
}

#: Valid field names accepted by the API for each entity type.
#: Pass these as dict keys in the *records* list.
ORGANIZATION_FIELDS = (
    "LocalID",       # your internal ID (optional)
    "Standard Identifier",  # pipe-separated identifiers, e.g. "RIC|Ticker"
    "Name",          # organisation name (mandatory if no Standard Identifier)
    "Country",       # ISO country code or full name
    "Street",
    "City",
    "PostalCode",
    "State",
    "Website",
)

INSTRUMENT_FIELDS = (
    "LocalID",
    "Standard Identifier",  # mandatory
)

QUOTE_FIELDS = (
    "LocalID",
    "Standard Identifier",  # mandatory
)

PERSON_FIELDS = (
    "LocalID",
    "FirstName",
    "MiddleName",
    "PreferredName",
    "LastName",
    "NamePrefix",   # e.g. Mr., Ms., Dr.
    "NameSuffix",   # e.g. III
    "CompanyPermID",
    "CompanyName",
)


def _records_to_csv(records: List[Dict[str, str]]) -> str:
    """Serialise a list of dicts to a CSV string with a header row."""
    fieldnames = list(records[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames,
                            extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue()


def match_records(
    records: List[Dict[str, str]],
    entity_type: Literal["Organization", "Instrument", "Quote", "Person"],
    access_token: str,
    num_matches_per_record: Optional[int] = None,
) -> dict:
    """Match entity records against the LSEG / Refinitiv PermID database.

    Calls the *Match records in request body* variant of the PermID Record
    Matching RESTful API (POST ``/permid/match``).  The body is serialised as
    a ``text/plain`` CSV with one row per record and a header row derived from
    the dict keys of the first element in *records*.

    Limits per request (enforced by the API, not this function):
        - Organization / Instrument / Quote: 1 000 records
        - Person: 400 records

    **Organization fields** (``ORGANIZATION_FIELDS``):
        - ``LocalID`` – your own internal identifier (optional).
        - ``Standard Identifier`` – pipe-separated standard identifiers such as
          a RIC (``MSFT.O``) or Ticker (``MSFT``).  At least one of
          ``Standard Identifier`` or ``Name`` is required.
        - ``Name`` – organisation name.
        - ``Country``, ``Street``, ``City``, ``PostalCode``, ``State``,
          ``Website`` – address / web details (all optional but improve
          match quality).

    **Instrument / Quote fields** (``INSTRUMENT_FIELDS`` / ``QUOTE_FIELDS``):
        - ``LocalID`` – optional internal ID.
        - ``Standard Identifier`` – mandatory standard identifier.

    **Person fields** (``PERSON_FIELDS``):
        - ``LocalID``, ``FirstName``, ``MiddleName``, ``PreferredName``,
          ``LastName``, ``NamePrefix``, ``NameSuffix``, ``CompanyPermID``,
          ``CompanyName``.

    Args:
        records: List of dicts, one per entity to match.  Dict keys must be
            valid field names for the chosen *entity_type* (see constants
            ``ORGANIZATION_FIELDS``, ``INSTRUMENT_FIELDS``, ``QUOTE_FIELDS``,
            ``PERSON_FIELDS``).  All records must share the same set of keys.
        entity_type: Entity class to match against. One of ``"Organization"``,
            ``"Instrument"``, ``"Quote"``, or ``"Person"``.
        access_token: PermID API access token, sent via the
            ``X-AG-Access-Token`` header.
        num_matches_per_record: Number of candidate matches returned per input
            record.  When *None* the API returns its default (typically 1).

    Returns:
        Parsed JSON response dict.  The ``"outputContentResponse"`` key
        contains a list of per-record match results, each with:

        - ``"Match OpenPermID"`` – URL of the matched PermID.
        - ``"Match OrgName"`` – matched organisation name.
        - ``"Match Score"`` – float in [0, 1].
        - ``"Match Level"`` – ``"Excellent"`` (≥ 0.9), ``"Good"`` (≥ 0.6),
          or ``"Possible"`` (≥ 0.1).
        - ``"Match Ordinal"`` – rank of this candidate for the input row.
        - ``"Original Row"`` – 1-based index of the source record.
        - ``"ProcessingStatus"`` – ``"OK"`` or ``"Error"``.

    Raises:
        ValueError: If *records* is empty.
        requests.HTTPError: On a non-2xx response.
    """
    if not records:
        raise ValueError("records must not be empty")

    headers: Dict[str, str] = {
        "x-openmatch-dataType": entity_type,
        "X-AG-Access-Token": access_token,
        "Content-Type": "text/plain",
    }
    if num_matches_per_record is not None:
        headers["x-openmatch-numberOfMatchesPerRecord"] = str(num_matches_per_record)

    body = _records_to_csv(records)

    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/match",
        method=HttpMethod.POST,
        headers=headers,
        data=body,  # type: ignore[arg-type]  # requests accepts str for data
    )

    return _send_request(req).json()