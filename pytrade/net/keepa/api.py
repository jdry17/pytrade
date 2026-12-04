import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Collection

import numpy as np
import pandas as pd

from pytrade.data.mapping import map_ids
from pytrade.net.http import HttpMethod, HttpRequest, _send_request
from pytrade.net.keepa.selenium import _keepa_series_to_pandas
from pytrade.utils import stack
from pytrade.utils.retry import retry

BASE_URL = "https://api.keepa.com"
PARENT_ASIN_HISTORY_START = pd.Timestamp("2024-03-18")

_SPIKE_WINDOW = 10
# parent_rating_count can have legitimate level-shifts when a product's parent
# changes; allow spikes that persist this many observations to be accepted.
_PRC_MAX_SPIKE_PERIODS = 5

logger = logging.getLogger(__name__)


def keepa_to_datetime(keepa_time):
    if keepa_time is not None:
        return datetime.utcfromtimestamp((keepa_time + 21564000) * 60)


@dataclass
class Seller:
    seller_id: str
    seller_name: Optional[str]
    domain_id: int
    tracked_since: Optional[datetime]
    last_update: Optional[datetime]
    is_scammer: Optional[bool]
    ships_from_china: Optional[bool]
    has_fba: Optional[bool]
    current_rating: Optional[int]
    current_rating_count: Optional[int]
    ratings_last_30_days: Optional[int]
    positive_rating: Optional[List[int]]
    neutral_rating: Optional[List[int]]
    negative_rating: Optional[List[int]]
    rating_count: Optional[List[int]]
    rating: Optional[pd.Series] = None
    rating_count_history: Optional[pd.Series] = None
    total_storefront_asins: Optional[int] = None
    asin_list: Optional[List[str]] = None
    business_name: Optional[str] = None
    address: Optional[List[str]] = None


@dataclass
class Product:
    asin: str
    title: str
    brand: Optional[str]
    manufacturer: Optional[str]
    tracking_since: datetime
    product_group: Optional[str]
    release_date: Optional[datetime]
    variations: List[str]
    last_update: datetime
    root_category: int
    categories: List[int]
    price: pd.Series
    parent_rating: Optional[pd.Series] = None
    parent_rating_count: Optional[pd.Series] = None
    parent_asin: Optional[str] = None
    rating_count: Optional[pd.Series] = None
    review_count: Optional[pd.Series] = None
    sales_ranks: Optional[pd.Series] = None
    monthly_sold: Optional[pd.Series] = None
    parent_asin_history: Optional[pd.Series] = None


def get_asins(
        api_key: str,
        *,
        domain: int = 1,
        title: Optional[str] = None,
        brand: Optional[str] = None,
        manufacturer: Optional[str] = None,
        single_variation: bool = False,
        min_ratings: Optional[int] = None,
        page_size: int = 1000,
        pages: Optional[int] = None,
        sort_by: Optional[str] = None,
        ascending: bool = False,
        min_variation_count: Optional[int] = None,
        max_variation_count: Optional[int] = None,
        buy_box_seller_id: Optional[List[str]] = None,
        historical_seller_id: Optional[List[str]] = None,
        retry_initial_interval: int = 120,
        retry_max_interval: Optional[int] = None,
        max_tries: int = 10,
        retry_multiplier: int = 1,
) -> List[str]:
    """
    COUNT_REVIEWS_current
    """
    query = {"perPage": page_size, "singleVariation": single_variation}
    if title is not None:
        query["title"] = title
    if brand is not None:
        query["brand"] = brand
    if manufacturer is not None:
        query["manufacturer"] = manufacturer
    if min_ratings is not None:
        query["current_COUNT_REVIEWS_gte"] = min_ratings
    if sort_by is not None:
        query["sort"] = [[sort_by, "asc" if ascending else "desc"]]
    if min_variation_count is not None:
        query["variationCount_gte"] = min_variation_count
    if max_variation_count is not None:
        query["variationCount_lte"] = max_variation_count
    if buy_box_seller_id is not None:
        query["buyBoxSellerId"] = buy_box_seller_id
    if historical_seller_id is not None:
        query["historicalSellerIds"] = historical_seller_id

    asins = []
    page = 0
    while True:
        logger.info(f"Getting page {page + 1} of results")
        query["page"] = page
        req = HttpRequest(
            base_url=BASE_URL,
            endpoint="/query",
            method=HttpMethod.GET,
            params={
                "key": api_key,
                "domain": domain,
                "selection": json.dumps(query),
            },
            headers={"Accept-Encoding": "gzip"},
        )

        res = retry(
            _send_request, args=(req,),
            initial_interval=retry_initial_interval,
            max_interval=retry_max_interval,
            max_tries=max_tries,
            multiplier=retry_multiplier
        ).json()
        if page == 0:
            # total results is total results matching query, not number of results
            # returned on page
            logger.info(f"Total results: {res['totalResults']}")

        asins_ = res["asinList"]
        asins.extend(asins_)
        if len(asins_) < page_size:
            break

        # can get max of 10000 results per query
        page += 1
        if (page + 1) * page_size > 10000:
            break
        if pages is not None and page >= pages:
            break

    return asins


def _get_products(
        api_key: str,
        asins: Collection[str],
        *,
        domain: int = 1,
        retry_initial_interval: int = 120,
        retry_max_interval: Optional[int] = None,
        max_tries: int = 10,
        retry_multiplier: int = 1,
        days: Optional[int] = None,
) -> List[Product]:
    params = {
        "key": api_key,
        "asin": ",".join(asins),
        "domain": domain,
        "history": 1,
        "rating": 1,
        "update": 12,
    }
    if days is not None:
        params["days"] = days
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/product",
        method=HttpMethod.GET,
        params=params,
        headers={"Accept-Encoding": "gzip"},
    )
    res = retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=max_tries,
        multiplier=retry_multiplier
    ).json()

    products = []
    for product in res["products"]:

        parent_rating = None
        if product["csv"][16] is not None:
            parent_rating = _keepa_series_to_pandas(product["csv"][16])

        parent_rating_count = None
        if product["csv"][17] is not None:
            parent_rating_count = _keepa_series_to_pandas(product["csv"][17])
            parent_rating_count = parent_rating_count.replace(-1, np.nan)

        rating_count = None
        review_count = None
        if "reviews" in product:
            reviews = product["reviews"]
            if reviews.get("ratingCount") is not None:
                rating_count = _keepa_series_to_pandas(reviews["ratingCount"])
                rating_count = rating_count.replace(-1, np.nan)
            if reviews.get("reviewCount") is not None:
                review_count = _keepa_series_to_pandas(reviews["reviewCount"])
                review_count = review_count.replace(-1, np.nan)

        sales_rank = None
        if product.get("salesRanks") is not None:
            sales_rank = stack(
                {
                    k: _keepa_series_to_pandas(v)
                    for k, v in product["salesRanks"].items()
                },
                names=["category"],
            )

        monthly_sold = None
        if product.get("monthlySoldHistory") is not None:
            monthly_sold = _keepa_series_to_pandas(
                product["monthlySoldHistory"]
            )

        parent_asin_history = None
        if product.get("parentAsinHistory") is not None:
            pah = product["parentAsinHistory"]
            times = [keepa_to_datetime(int(pah[i])) for i in range(0, len(pah), 2)]
            asins = [None if pah[i + 1] == "-1" else pah[i + 1] for i in
                     range(0, len(pah), 2)]
            parent_asin_history = pd.Series(asins, index=times)

        variations = []
        if product.get("variationCSV") is not None:
            variations = product["variationCSV"].split(",")

        products.append(
            Product(
                price=_keepa_series_to_pandas(product["csv"][0]),
                tracking_since=keepa_to_datetime(product["trackingSince"]),
                brand=product["brand"],
                title=product["title"],
                manufacturer=product["manufacturer"],
                asin=product["asin"],
                product_group=product["productGroup"],
                release_date=keepa_to_datetime(product["releaseDate"]),
                parent_asin=product["parentAsin"],
                variations=variations,
                last_update=keepa_to_datetime(product["lastUpdate"]),
                root_category=product["rootCategory"],
                categories=product["categories"],
                parent_rating=parent_rating,
                parent_rating_count=parent_rating_count,
                rating_count=rating_count,
                review_count=review_count,
                sales_ranks=sales_rank,
                monthly_sold=monthly_sold,
                parent_asin_history=parent_asin_history,
            )
        )

    return products


def _parse_seller(seller: dict) -> Seller:
    rating = None
    rating_count_history = None
    if seller.get("csv") is not None:
        csv = seller["csv"]
        if csv[0] is not None:
            rating = _keepa_series_to_pandas(csv[0])
        if csv[1] is not None:
            rating_count_history = _keepa_series_to_pandas(csv[1])

    total_storefront_asins = None
    if seller.get("totalStorefrontAsins") is not None:
        total_storefront_asins = seller["totalStorefrontAsins"][1]

    return Seller(
        seller_id=seller["sellerId"],
        seller_name=seller.get("sellerName"),
        domain_id=seller["domainId"],
        tracked_since=keepa_to_datetime(seller.get("trackedSince")),
        last_update=keepa_to_datetime(seller.get("lastUpdate")),
        is_scammer=seller.get("isScammer"),
        ships_from_china=seller.get("shipsFromChina"),
        has_fba=seller.get("hasFBA"),
        current_rating=seller.get("currentRating"),
        current_rating_count=seller.get("currentRatingCount"),
        ratings_last_30_days=seller.get("ratingsLast30Days"),
        positive_rating=seller.get("positiveRating"),
        neutral_rating=seller.get("neutralRating"),
        negative_rating=seller.get("negativeRating"),
        rating_count=seller.get("ratingCount"),
        rating=rating,
        rating_count_history=rating_count_history,
        total_storefront_asins=total_storefront_asins,
        asin_list=seller.get("asinList"),
        business_name=seller.get("businessName"),
        address=seller.get("address"),
    )


def get_seller(
        api_key: str,
        seller_ids: Collection[str],
        *,
        domain: int = 1,
        storefront: bool = False,
        update: Optional[int] = None,
        retry_initial_interval: int = 120,
        retry_max_interval: Optional[int] = None,
        max_tries: int = 10,
        retry_multiplier: int = 1,
) -> List[Seller]:
    """
    Retrieve seller information from Keepa.

    Args:
        api_key: Keepa API key.
        seller_ids: Seller IDs to query (e.g., 'A2L77EE7U53NWQ').
        domain: Amazon locale (1=US, 2=UK, 3=DE, etc.).
        storefront: If True, include ASIN list and total storefront count.
            Cannot be used with batch requests (multiple seller IDs).
        update: If specified, force a new storefront collection if the last
            one is older than this many hours. Only used when storefront=True.
        retry_initial_interval: Initial retry interval in seconds.
        retry_max_interval: Maximum retry interval in seconds.
        max_tries: Maximum number of retry attempts.
        retry_multiplier: Multiplier for retry interval.

    Returns:
        List of Seller objects.
    """
    sellers = []
    batch_size = 1 if storefront else 100

    for i in range(0, len(seller_ids), batch_size):
        batch = list(seller_ids)[i:i + batch_size]
        logger.info(f"Getting seller data for {len(batch)} seller(s)")

        params = {
            "key": api_key,
            "domain": domain,
            "seller": ",".join(batch),
        }
        if storefront:
            params["storefront"] = 1
            if update is not None:
                params["update"] = update

        req = HttpRequest(
            base_url=BASE_URL,
            endpoint="/seller",
            method=HttpMethod.GET,
            params=params,
            headers={"Accept-Encoding": "gzip"},
        )

        res = retry(
            _send_request,
            args=(req,),
            initial_interval=retry_initial_interval,
            max_interval=retry_max_interval,
            max_tries=max_tries,
            multiplier=retry_multiplier
        ).json()

        for seller_id, seller_data in res["sellers"].items():
            sellers.append(_parse_seller(seller_data))

    return sellers


def get_products(
        api_key: str,
        asins: Collection[str],
        *,
        domain: int = 1,
        retry_initial_interval: int = 120,
        retry_max_interval: Optional[int] = None,
        max_tries: int = 10,
        retry_multiplier: int = 1,
        days: Optional[int] = None
) -> List[Product]:
    products = []
    for i in range(0, len(asins), 100):
        logger.info(f"Getting data for ASINs {i + 1} to {i + 100}")
        products.extend(_get_products(
            api_key, asins[i: i + 100], domain=domain,
            retry_initial_interval=retry_initial_interval,
            retry_max_interval=retry_max_interval,
            max_tries=max_tries,
            retry_multiplier=retry_multiplier, days=days)
        )
    return products


def remove_outliers(series, method='mad', threshold=3.5):
    s = pd.to_numeric(series, errors='coerce')

    if method == 'iqr':
        Q1, Q3 = s.quantile(0.25), s.quantile(0.75)
        IQR = Q3 - Q1
        mask = (s >= Q1 - threshold * IQR) & (s <= Q3 + threshold * IQR)

    elif method == 'zscore':
        z = (s - s.mean()) / s.std()
        mask = z.abs() <= threshold

    elif method == 'mad':
        median = s.median()
        mad = (s - median).abs().median()
        modified_z = 0.6745 * (s - median) / mad
        mask = modified_z.abs() <= threshold

    cleaned = s.where(mask)  # sets outliers to NaN, keeps rest unchanged
    print(f"Nulled {(~mask).sum()} outliers ({(~mask).mean():.1%} of data)")
    return cleaned


def clean_rating_series(rc):
    rc = rc.resample("1D").last().interpolate("linear")
    diff = rc.diff()
    diff = diff.where(diff >= 0)
    # must use iqr not mad
    diff = remove_outliers(diff, method="iqr", threshold=10)
    return diff.fillna(0)


def _build_parent_mappings(product: Product) -> pd.DataFrame:
    """
    Converts a product's parent_asin_history into a period-format mapping table
    with columns [asin, parent_asin, start_time, end_time], suitable for map_ids.

    Each entry in parent_asin_history is (T_ceased, old_parent), meaning old_parent
    was valid in the half-open interval [prev_T_ceased, T_ceased). The current
    parent_asin is valid from the last T_ceased onwards.
    """
    asin = product.asin
    rows = []

    if product.parent_asin_history is not None and not product.parent_asin_history.empty:
        hist = product.parent_asin_history.sort_index()
        prev_time = None
        for end_time, old_parent in hist.items():
            rows.append({
                "asin": asin,
                "parent_asin": old_parent,
                "start_time": prev_time,
                "end_time": end_time,
            })
            prev_time = end_time
        rows.append({
            "asin": asin,
            "parent_asin": product.parent_asin,
            "start_time": prev_time,
            "end_time": None,
        })
    else:
        rows.append({
            "asin": asin,
            "parent_asin": product.parent_asin,
            "start_time": None,
            "end_time": None,
        })

    return pd.DataFrame(rows)


def compute_seller_rating_count(products: List[Product]) -> pd.Series:
    """
    Parent ASIN history is only available after 2024-03-18.

    Before this time we only consider products which have either always been
    standalone (i.e., had no parent) and so rating_count is None, or have
    been belonged to a parent ASIN. In the latter case, we ignore the parent rating
    count of the product, and only look at rating count (i.e., variation ratings).
    This isn't perfect, but it's the best we can do.

    TODO: After this time, we should stitch together all parent rating count segments
     where parent ASIN is same asin. Then clean_rating_series on resulting series.

    At the moment we u
    """
    print("***\nEstimating daily ratings pre 2024-03-18\n***")
    pre = {}
    for p in products:
        parent_rating_count_size = 0
        rating_count_size = 0
        if p.parent_rating_count is not None:
            parent_rating_count_size = p.parent_rating_count.size
        if p.rating_count is not None:
            rating_count_size = p.rating_count.size
            if rating_count_size > 5:
                s = clean_rating_series(p.rating_count)
        # if rating count is None, then product is a standalone and parent rating
        # count gives correct rating series
        elif parent_rating_count_size > 5:
            s = clean_rating_series(p.parent_rating_count)
        else:
            print(
                f"Ignoring product ratings for ASIN: {p.asin}; {rating_count_size=}, {parent_rating_count_size=}")
            continue
        s = s[s.index < PARENT_ASIN_HISTORY_START]
        if not s.empty:
            pre[p.asin] = s

    if pre:
        pre = pd.DataFrame(pre)
        pre = pre.sum(axis=1, min_count=1)
    else:
        pre = pd.Series(dtype=float)

    print("***\nEstimating daily ratings post 2024-03-18\n***")
    post = {}
    for p in products:
        if p.parent_rating_count is not None and p.parent_rating_count.size > 5:
            s = clean_rating_series(p.parent_rating_count)
            s = s[s.index >= PARENT_ASIN_HISTORY_START]
            if not s.empty:
                post[p.asin] = s

    if post:
        post = pd.DataFrame(post)
        post.index.name = "time"
        post.columns.name = "asin"
        post = post.stack(future_stack=True).rename("value").reset_index()
        post = post.dropna(subset=["value"])

        mappings = pd.concat(
            [_build_parent_mappings(p) for p in products],
            ignore_index=True,
        )
        post = map_ids(post, mappings, on="asin")

        # For products with a parent, group_key = parent_asin (shared across
        # variations, so the parent's rating count is counted only once).
        # For standalones (parent_asin is None at this time), group_key = asin.
        post["group_key"] = post["parent_asin"].where(
            post["parent_asin"].notna(), post["asin"]
        )
        # TODO: might be better to groupby to get cumulative rating count for each
        #  parent, and then do diff afterwards
        post = post.groupby(["time", "group_key"])["value"].mean()
        post = post.groupby("time").sum(min_count=1)
    else:
        post = pd.Series(dtype=float)

    return pd.concat([pre, post]).rename("rating_count")
