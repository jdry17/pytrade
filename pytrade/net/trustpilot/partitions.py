"""
Splitting a business unit's reviews into partitions: subsets, defined by filters (see
api), that its listing can page through in full -- logged out, at most MAX_RESULTS
reviews -- and that together hold each review exactly once.

A star rating (and, if there are too many, a language) whose reviews are too many is
split by searching words: reviews containing a word, and the rest, `piece && word` and
`piece && NOT (... | word)`, Trustpilot's search counting them exactly, until each part
is small enough. Searches are capped at MAX_SEARCH_LENGTH characters, so a part of short,
similar reviews can run out of room first; it's still a partition, of more than
MAX_RESULTS reviews, the rest of which only a logged in listing can page through
(get_partition_tails).

A build is the tree of these splits, a list of nodes, each a dict of filters, the count
they were split by, and its parent's index -- None for the root, all the business
unit's reviews. A node's children split it exactly, so its leaves, the partitions,
together hold each review once:

    {"parent": 7, "stars": [5], "languages": ["en"], "date_posted": "all",
     "search": "great && NOT (bad)", "count": 182, "leaf": True}

Exactness rests on these assumptions:

1. search is exact set logic: `q && w` and `q && NOT w` split `q`, and listings and the
   count endpoint take searches alike;
2. a review doesn't change partition -- its text, language or rating edited -- while
   its business unit's reviews are being got;
3. a star rating's reviews by language, as its listing gives them, add up to all of
   them, else it's split in all languages together;
4. listings are newest first, and reviews are only posted newest, or removed, between
   a partition's pages being got;
5. a review isn't removed and another posted between two of one partition's pages
   being got (see get_partition_reviews);
6. a page's reviews and total are of the same state of its listing;
7. logged in listings filter and order as logged out ones do.
"""
import logging
import math
import re
import time
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from pytrade.net.trustpilot.api import (MAX_RESULTS, MAX_SEARCH_LENGTH, NO_FILTERS, PER_PAGE,
                                        count_many, get_language_counts, get_pages)

logger = logging.getLogger(__name__)

# pages between logs of progress getting listings
LOG_EVERY = 200

# partitions whose reviews are got at a time, each chunk kept in the cache once got
CHUNK_SIZE = 100

DEFAULT_PARAMS = {
    # words, from a sample of a language's reviews, to count against all of them, and how
    # many of those that best split them to try first in every part
    "language_pages": 5,
    "language_words": 40,
    "shortlist": 40,
    # words tried at a time for a part, until one splits it at least min_share each side
    "top_k": 3,
    "min_share": 0.1,
    # words from a sample of a part's own reviews, tried once it's tried sample_after
    # rounds -- or straight away if it lacks min_common_excluded of its language's
    # common words (in common_share of its reviews), so is mostly short reviews
    "sample_k": 10,
    "sample_after": 2,
    "common_share": 0.5,
    "min_common_excluded": 3,
    # how much a word's length counts against it, every part below carrying it; and how
    # far the characters left must exceed those a part needs to stop minding
    "length_penalty": 0.02,
    "slack": 1.5,
}


def build_search(and_words: List[str], not_words: List[str]) -> str:
    """
    Search matching reviews with all of and_words and none of not_words.

    Examples
    --------
    >>> build_search(["great", "fast"], ["the", "and"])
    'great && fast && NOT (the|and)'
    """
    parts = list(and_words)
    if not_words:
        parts.append(f"NOT ({'|'.join(not_words)})")
    return " && ".join(parts)


def _filters(part: Dict) -> Dict:
    """The filters part's reviews match."""
    return {**part["filters"], "search": build_search(part["and"], part["not"])}


def _node(part: Dict, parent: Optional[int]) -> Dict:
    """part as a node of a build, under the node at index parent."""
    return {"parent": parent, **_filters(part), "count": part["n"]}


def _make_part(filters: Dict, and_words: List[str], not_words: List[str], n: int,
               parent: Optional[Dict] = None, sibling: Optional[Dict] = None) -> Dict:
    """A part of the reviews matching filters, while it's being split: those with all
    and_words and none of not_words, with the counts of words in it and its parent."""
    return {"filters": filters, "and": and_words, "not": not_words, "n": n, "counts": {},
            "parent": parent["counts"] if parent else {}, "parent_n": parent["n"] if parent else 0,
            "sibling": sibling}


def _fits(part: Dict, word: str) -> bool:
    """Whether splitting part by word keeps both its parts' searches short enough."""
    return (word not in part["and"] and word not in part["not"]
            and len(build_search(part["and"] + [word], part["not"])) <= MAX_SEARCH_LENGTH
            and len(build_search(part["and"], part["not"] + [word])) <= MAX_SEARCH_LENGTH)


def _pieces_needed(n: int) -> int:
    """Fewest partitions n reviews can end up in."""
    return math.ceil(n / MAX_RESULTS)


def _word_score(share: float, word: str, params: Dict) -> float:
    """How good a word is to split by, lower being better: how far from half it splits,
    plus a penalty for its length."""
    return abs(share - 0.5) + params["length_penalty"] * len(word)


def _chars_to_finish(n: int, m: int, word: str) -> float:
    """Characters splitting n reviews into partitions takes with words like word, which
    has m of them -- the larger part shrinking by the same fraction each split."""
    return (len(word) + 2) * math.log(n / MAX_RESULTS) / -math.log(max(m, n - m) / n)


def _best_split(part: Dict, params: Dict) -> Optional[Tuple[str, int]]:
    """
    The counted word to split part by: for a part of at most 2 * MAX_RESULTS, the one
    whose sides need the fewest partitions, so it finishes in one split; otherwise the
    best scoring, unless its search has little room left, when the one finishing it in
    the fewest characters.
    """
    n = part["n"]
    options = [(w, m) for w, m in part["counts"].items() if 0 < m < n]
    if not options:
        return None
    if n <= 2 * MAX_RESULTS:
        return min(options, key=lambda x: (_pieces_needed(x[1]) + _pieces_needed(n - x[1]),
                                           _word_score(x[1] / n, x[0], params)))
    room = MAX_SEARCH_LENGTH - len(build_search(part["and"], part["not"]))
    if room > params["slack"] * min(_chars_to_finish(n, m, w) for w, m in options):
        return min(options, key=lambda x: _word_score(x[1] / n, x[0], params))
    return min(options, key=lambda x: _chars_to_finish(n, x[1], x[0]))


def _good_split(part: Dict, params: Dict) -> bool:
    """Whether a counted word splits part well enough to stop looking: at least
    min_share of it on each side, or, for a part of at most 2 * MAX_RESULTS, at most
    MAX_RESULTS on each."""
    n = part["n"]
    return any(params["min_share"] * n <= m <= (1 - params["min_share"]) * n
               or (n <= 2 * MAX_RESULTS and 0 < m < n and m <= MAX_RESULTS and n - m <= MAX_RESULTS)
               for m in part["counts"].values())


def _candidate_order(part: Dict, words: List[str], extra: List[str], params: Dict) -> List[str]:
    """The words usable for part in the order to try them: words by how well they scored
    on its parent, then extra."""
    parent, parent_n = part["parent"], part["parent_n"]
    ranked = sorted((w for w in words if _fits(part, w)),
                    key=lambda w: _word_score(parent[w] / parent_n, w, params)
                    if w in parent and parent_n else 1 + params["length_penalty"] * len(w))
    return ranked + [w for w in extra if _fits(part, w)]


def _count_words(client: Dict, business_unit: Dict, items: List[Tuple[Dict, str]]) -> None:
    """Counts the reviews in each (part, word)'s part containing word, into its counts."""
    counts = count_many(client, business_unit,
                        [{**_filters(p), "search": build_search(p["and"] + [w], p["not"])}
                         for p, w in items])
    for (p, w), m in zip(items, counts):
        p["counts"][w] = m


def _sample_words(part: Dict, reviews: List[Dict], k: int, params: Dict) -> List[str]:
    """The k words usable for part that best split a sample of its reviews."""
    docs = [set(re.findall(r"[a-z]+", re.sub(r"<[^>]+>", " ", f"{r['title']} {r['text']}").lower()))
            for r in reviews]
    freq = defaultdict(int)
    for doc in docs:
        for w in doc:
            freq[w] += 1
    usable = [w for w, c in freq.items() if 0 < c < len(docs) and w not in part["counts"]
              and _fits(part, w)]
    return sorted(usable, key=lambda w: _word_score(freq[w] / len(docs), w, params))[:k]


def _sample_parts(client: Dict, business_unit: Dict, parts: List[Dict],
                  params: Dict) -> List[List[str]]:
    """For each of parts, the words that best split the first page of its reviews."""
    pages = get_pages(client, business_unit, [(_filters(p), 1) for p in parts])
    return [_sample_words(p, page["reviews"], params["sample_k"], params)
            for p, page in zip(parts, pages)]


def _split_level(client: Dict, business_unit: Dict, level: List[Dict], words: List[str],
                 extra: List[str], common: set, params: Dict, nodes: List[Dict]) -> List[Dict]:
    """
    Splits every part in level at once, adding their parts to nodes and returning those
    still too big. A part tries words top_k at a time until one splits it well, the words
    from a sample of its own reviews next once it's tried sample_after rounds, run out
    of words, or straight away if it's mostly short reviews. A part whose sibling has
    counted a word has it counted by subtraction from their parent's count.
    """
    in_level = {id(p) for p in level}
    order = {id(p): _candidate_order(p, words, extra, params) for p in level}
    tried = {id(p): 0 for p in level}
    sampled = set()
    top_k = params["top_k"]
    while True:
        to_sample = [p for p in level if not _good_split(p, params) and id(p) not in sampled
                     and (tried[id(p)] >= params["sample_after"] * top_k
                          or tried[id(p)] >= len(order[id(p)])
                          or len(set(p["not"]) & common) >= params["min_common_excluded"])]
        if to_sample:
            for p, sample in zip(to_sample, _sample_parts(client, business_unit, to_sample, params)):
                rest = [w for w in order[id(p)][tried[id(p)]:] if w not in sample]
                order[id(p)] = order[id(p)][:tried[id(p)]] + sample + rest
            sampled.update(id(p) for p in to_sample)
        todo = [p for p in level if not _good_split(p, params) and tried[id(p)] < len(order[id(p)])]
        if not todo:
            break
        batch = {id(p): order[id(p)][tried[id(p)]:tried[id(p)] + top_k] for p in todo}
        for p in todo:
            tried[id(p)] += top_k
        derivable = [p for p in todo if p["sibling"] is not None and id(p["sibling"]) in in_level]
        derivable_ids = {id(p) for p in derivable}
        _count_words(client, business_unit, [(p, w) for p in todo if id(p) not in derivable_ids
                                             for w in batch[id(p)] if w not in p["counts"]])
        missing = []
        for p in derivable:
            for w in batch[id(p)]:
                if not _fits(p, w) or w in p["counts"]:
                    continue
                if w in p["parent"] and w in p["sibling"]["counts"]:
                    p["counts"][w] = p["parent"][w] - p["sibling"]["counts"][w]
                else:
                    missing.append((p, w))
        _count_words(client, business_unit, missing)
    next_level = []
    for part in level:
        choice = _best_split(part, params)
        if choice is None:
            logger.warning(f"Can't split {part['n']} reviews matching {_filters(part)}")
            continue
        word, m = choice
        with_word = _make_part(part["filters"], part["and"] + [word], part["not"], m, part)
        without_word = _make_part(part["filters"], part["and"], part["not"] + [word], part["n"] - m,
                                  part, with_word)
        for child in [with_word, without_word]:
            nodes.append(_node(child, part["node"]))
            child["node"] = len(nodes) - 1
            if child["n"] > MAX_RESULTS:
                next_level.append(child)
    return next_level


def _language_words(client: Dict, business_unit: Dict, root: Dict, params: Dict) -> List[str]:
    """The words that best split a sample of root's reviews -- its newest pages."""
    pages = get_pages(client, business_unit,
                      [(root["filters"], page) for page in range(1, params["language_pages"] + 1)])
    return _sample_words(root, [r for page in pages for r in page["reviews"]],
                         params["language_words"], params)


def split(client: Dict, business_unit: Dict, filters: Dict, n: int,
          params: Optional[Dict] = None) -> List[Dict]:
    """
    The tree splitting the n reviews of business_unit matching filters -- its root --
    into partitions of at most MAX_RESULTS, by searching words, a level at a time.

    Examples
    --------
    >>> filters = {"stars": [5], "languages": ["en"], "date_posted": "all", "search": ""}
    >>> nodes = split(client, business_unit, filters, 87449)
    >>> parents = {x["parent"] for x in nodes}
    >>> sum(x["count"] for i, x in enumerate(nodes) if i not in parents)
    87449
    """
    params = {**DEFAULT_PARAMS, **(params or {})}
    root = {**_make_part(filters, [], [], n), "node": 0}
    nodes = [_node(root, None)]
    if n <= MAX_RESULTS:
        return nodes
    _count_words(client, business_unit, [(root, w) for w in _language_words(client, business_unit,
                                                                              root, params)])
    ranked = sorted((w for w, m in root["counts"].items() if 0 < m < n),
                    key=lambda w: _word_score(root["counts"][w] / n, w, params))
    words, extra = ranked[:params["shortlist"]], ranked[params["shortlist"]:]
    common = {w for w, m in root["counts"].items() if m >= params["common_share"] * n}
    level, depth, start = [root], 0, time.time()
    while level:
        level = _split_level(client, business_unit, level, words, extra, common, params, nodes)
        depth += 1
        logger.info(f"{business_unit['name']} {filters['stars']}-star {filters['languages']} depth "
                    f"{depth}: {len(nodes)} nodes, {len(level)} to split "
                    f"({sum(p['n'] for p in level)} reviews), {client['stats']}, "
                    f"{time.time() - start:.0f}s")
    return nodes


def _split_star(client: Dict, business_unit: Dict, filters: Dict, n: int,
                params: Optional[Dict]) -> Tuple[Optional[Dict], List[List[Dict]]]:
    """
    The n reviews of a star rating, matching filters, split: its node -- None if it's
    split in all languages together, the subtree's root standing for it -- and the
    subtrees under it, by language or not.
    """
    language_counts = get_language_counts(client, business_unit, filters) if n > MAX_RESULTS else {}
    if language_counts and sum(language_counts.values()) == n:
        return {**filters, "count": n}, [
            split(client, business_unit, {**filters, "languages": [l]}, m, params)
            for l, m in sorted(language_counts.items(), key=lambda x: -x[1])]
    if language_counts:
        logger.warning(f"{business_unit['name']} {filters['stars']}-star reviews by language"
                       f" add up to {sum(language_counts.values())}, not {n}; splitting"
                       f" them in all languages")
    return None, [split(client, business_unit, filters, n, params)]


def build_partitions(client: Dict, business_unit: Dict, date_posted: str = "all",
                     params: Optional[Dict] = None, cache: Optional[Dict] = None) -> List[Dict]:
    """
    The tree splitting business_unit's reviews posted in date_posted into partitions:
    by star rating, each a partition if it has at most MAX_RESULTS reviews, else by
    language, each a partition if it has at most MAX_RESULTS, else split by searching
    words. A star rating whose reviews by language don't add up to all of them is
    split by searching words in all languages together, so none are left out.

    A star rating's split is kept in cache, if given, so building again -- e.g. after
    the browser fails partway -- only splits the star ratings not yet split.

    Examples
    --------
    >>> nodes = build_partitions(client, get_business_unit(client, "tesco.com"))
    >>> partitions = [x for x in nodes if x["leaf"]]
    >>> [p for p in partitions if p["count"] > MAX_RESULTS]  # only logged in can get all of
    """
    root = {**NO_FILTERS, "date_posted": date_posted}
    star_filters = [{**root, "stars": [s]} for s in range(1, 6)]
    star_counts = count_many(client, business_unit, star_filters)
    nodes = [{"parent": None, **root, "count": sum(star_counts)}]
    cache = {} if cache is None else cache
    for filters, n in zip(star_filters, star_counts):
        star = filters["stars"][0]
        if star not in cache:
            cache[star] = _split_star(client, business_unit, filters, n, params)
        star_node, subtrees = cache[star]
        parent = 0
        if star_node is not None:
            nodes.append({"parent": 0, **star_node})
            parent = len(nodes) - 1
        for subtree in subtrees:
            offset = len(nodes)
            nodes += [{**x, "parent": parent if x["parent"] is None else x["parent"] + offset}
                      for x in subtree]
    parents = {x["parent"] for x in nodes}
    return [{**x, "leaf": i not in parents} for i, x in enumerate(nodes)]


def _get_listings(client: Dict, business_unit: Dict, starts: List[Tuple[Dict, int]],
                  max_page: Optional[int] = None) -> List[Dict]:
    """
    Each (filters, first_page) listing of business_unit's reviews, from first_page to
    its last -- or max_page, if before -- all fetched together, as {"reviews", "count":
    its total, "time": when first_page was got, just after, UTC, "first_page",
    "last_page", "consistent"}, consistent if no page redirected -- momentarily, as
    Trustpilot's pages sometimes do -- every page gave the same total, and the reviews
    are as many distinct as the pages should hold.
    """
    firsts, times = [], []
    # a batch at a time, so each is timed by when it was got rather than the last
    for j in range(0, len(starts), client["batch_size"]):
        batch = starts[j:j + client["batch_size"]]
        firsts += get_pages(client, business_unit, batch, redirects=True)
        times += [datetime.utcnow()] * len(batch)
        if len(firsts) // LOG_EVERY > j // LOG_EVERY or len(firsts) == len(starts):
            logger.info(f"{business_unit['name']}: got first pages of {len(firsts)}/{len(starts)}"
                        f" listings; {client['stats']}")
    listings = []
    for (filters, first_page), props, fetch_time in zip(starts, firsts, times):
        # None for a page that redirected, so its listing isn't consistent
        total = None if "__N_REDIRECT" in props else props["filters"]["pagination"]["totalCount"]
        listings.append({"filters": filters, "reviews": list(props.get("reviews", [])),
                         "totals": [total], "count": total, "time": fetch_time,
                         "first_page": first_page,
                         "last_page": first_page if total is None else
                         max(first_page, min(math.ceil(total / PER_PAGE), max_page or math.inf))})
    rest = [(x, page) for x in listings for page in range(x["first_page"] + 1, x["last_page"] + 1)]
    for j in range(0, len(rest), LOG_EVERY):
        chunk = rest[j:j + LOG_EVERY]
        for (x, _), props in zip(chunk, get_pages(client, business_unit,
                                                  [(x["filters"], page) for x, page in chunk],
                                                  redirects=True)):
            x["reviews"] += props.get("reviews", [])
            x["totals"].append(None if "__N_REDIRECT" in props
                               else props["filters"]["pagination"]["totalCount"])
        logger.info(f"{business_unit['name']}: got {j + len(chunk)}/{len(rest)} more pages;"
                    f" {client['stats']}")
    for x in listings:
        totals = x.pop("totals")
        x["consistent"] = (None not in totals and set(totals) == {x["count"]} and len(
            {r["id"] for r in x["reviews"]}) == max(0, min(x["count"], x["last_page"] * PER_PAGE)
                                                   - (x["first_page"] - 1) * PER_PAGE))
        del x["filters"]
    return listings


def get_partition_reviews(client: Dict, business_unit: Dict, partitions: List[Dict],
                          cache: Optional[Dict] = None) -> List[Dict]:
    """
    business_unit's reviews in each of partitions that a logged out listing reaches --
    all of them, or its newest MAX_RESULTS -- all fetched together, as _get_listings
    gives them: with the listing's total and the time its first page was got. Paged by
    that total, rather than partition's count, as reviews may have been posted or
    removed since it was counted.

    The goal is that a partition's reviews are exactly those on its listing's first
    MAX_RESULTS // PER_PAGE pages (its first min(total, MAX_RESULTS)) as of the time.
    A review posted or removed while the listing's being paged shifts the pages got
    after it, so a review is got twice or missed. A listing is paged again, after the
    client's transient_wait and up to its transient_tries times, unless no page of it
    redirected, every page gave the same total and it got
    min(total, MAX_RESULTS) distinct reviews:

    - a review posted, anywhere in the listing, changes the total of the pages got
      after it;
    - a review removed does too, and either shifts later pages up, missing one, or
      was on a page not yet got, leaving it short;
    - a review posted on top shifts later pages down, getting one twice.

    These guarantee the goal but for a review removed and another posted between two
    of the listing's pages being got: the total's unchanged, and if the one removed was
    on a page already got and the one posted is on a page not yet got, a review's
    missed with none got twice. That's two changes to one partition within seconds,
    which is left to chance.

    A partition's reviews are kept in cache, if given, by its filters, so getting them
    again -- e.g. after the browser fails partway -- only gets those not yet got.

    Examples
    --------
    >>> [(len(x["reviews"]), x["count"], x["last_page"])
    ...  for x in get_partition_reviews(client, business_unit, partitions)]
    [(182, 182, 10), (200, 431, 10)]
    """
    filters = [{k: p[k] for k in NO_FILTERS} for p in partitions]
    keys = [(tuple(f["stars"]), tuple(f["languages"]), f["date_posted"], f["search"]) for f in filters]
    cache = {} if cache is None else cache
    todo = [i for i, k in enumerate(keys) if k not in cache]
    for _ in range(client["transient_tries"]):
        failed = []
        for j in range(0, len(todo), CHUNK_SIZE):
            chunk = todo[j:j + CHUNK_SIZE]
            for i, x in zip(chunk, _get_listings(client, business_unit,
                                                 [(filters[i], 1) for i in chunk],
                                                 MAX_RESULTS // PER_PAGE)):
                if x.pop("consistent"):
                    cache[keys[i]] = x
                else:
                    failed.append(i)
            logger.info(f"{business_unit['name']}: got {len(cache)}/{len(partitions)} partitions;"
                        f" {client['stats']}")
        if not failed:
            return [cache[k] for k in keys]
        logger.warning(f"{business_unit['name']}: {len(failed)} listings changed or redirected while"
                       f" being paged; paging them again in {client['transient_wait']}s")
        time.sleep(client["transient_wait"])
        todo = failed
    raise RuntimeError(f"{business_unit['name']}: listings changed or redirected while being paged"
                       f" {client['transient_tries']} times: {[filters[i] for i in todo]}")


def get_partition_tails(client: Dict, business_unit: Dict, partitions: List[Dict]) -> List[Dict]:
    """
    The rest of each of partitions' reviews, beyond those get_partition_reviews got,
    from a logged in listing, which goes past MAX_RESULTS: each partition with "count",
    its listing's total then, and "held", the ids of its newest MAX_RESULTS it got. As
    get_partition_reviews', but from a later page to the last.

    Reviews posted since have moved those held down, by about as many as the total's
    gained, so a listing is paged from the page before the one the first not held
    should now be on. Checked as get_partition_reviews' are, and that the pages got
    include a review held: as reviews are only posted newest, every review older than
    it is got, and every one newer is held or newer than those held. If none is, as
    when a review's been posted among older ones, or those held removed, a listing's
    paged again a page earlier -- from page 1, it's got whole.

    Examples
    --------
    >>> x = get_partition_tails(client, business_unit, [{**partition, "count": 431,
    ...                                                  "held": held}])[0]
    >>> x["first_page"], x["last_page"], x["count"]
    (10, 22, 433)
    """
    filters = [{k: p[k] for k in NO_FILTERS} for p in partitions]
    counts = count_many(client, business_unit, filters)
    starts = [max(1, (len(p["held"]) + n - p["count"]) // PER_PAGE)
              for p, n in zip(partitions, counts)]
    results = [None] * len(partitions)
    todo, tries = list(range(len(partitions))), 0
    while todo:
        failed, changed = [], 0
        for i, x in zip(todo, _get_listings(client, business_unit,
                                            [(filters[i], starts[i]) for i in todo])):
            if not x.pop("consistent"):
                changed += 1
                failed.append(i)
            elif x["first_page"] > 1 and not {r["id"] for r in x["reviews"]} & partitions[i]["held"]:
                starts[i] -= 1
                failed.append(i)
            else:
                results[i] = x
        if changed:
            tries += 1
            if tries == client["transient_tries"]:
                raise RuntimeError(f"{business_unit['name']}: listings changed or redirected while"
                                   f" being paged {tries} times")
            logger.warning(f"{business_unit['name']}: {changed} listings changed or redirected while"
                           f" being paged; paging them again in {client['transient_wait']}s")
            time.sleep(client["transient_wait"])
        if len(failed) > changed:
            logger.warning(f"{business_unit['name']}: {len(failed) - changed} listings' pages don't"
                           f" reach those held; paging them from a page earlier")
        todo = failed
    return results
