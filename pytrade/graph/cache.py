import logging
import sys
from collections import OrderedDict
from collections.abc import MutableMapping
from typing import Any, Callable

import numpy as np
import pandas as pd

from pytrade.graph.core import Result
from pytrade.utils.formatting import format_bytes

logger = logging.getLogger(__name__)


def sizeof(x: Any) -> int:
    """Approximate in-memory size of x in bytes."""
    if isinstance(x, pd.DataFrame):
        return int(x.memory_usage(deep=True).sum())
    if isinstance(x, pd.Series):
        return int(x.memory_usage(deep=True))
    if isinstance(x, np.ndarray):
        return x.nbytes
    if isinstance(x, tuple):
        return sum(sizeof(e) for e in x)
    return sys.getsizeof(x)


class LRUCache(MutableMapping):
    """
    Graph output cache which, once the total size of its Results exceeds
    max_bytes, evicts the least recently used written ones. Unwritten Results
    count towards max_bytes but are never evicted, so may push the total over it.
    Written Results which don't fit are never cached.

    Parameters
    ----------
    max_bytes
        Budget for the total size of cached Results.
    size_fn
        Measures a Result's data in bytes.
    strict
        Whether to raise, rather than warn, if caching an unwritten Result would
        push the total over max_bytes.

    Examples
    --------
    >>> from pytrade.graph import n
    >>> cache = LRUCache(max_bytes=2_500_000)
    >>> cache[n("a")] = Result(np.zeros(125_000), written=True)  # 1MB
    >>> cache[n("b")] = Result(np.zeros(125_000), written=False)
    >>> cache[n("c")] = Result(np.zeros(125_000), written=True)  # over, so evicts a
    >>> [x.path for x in cache]
    ['b', 'c']
    """

    def __init__(self, max_bytes: int, size_fn: Callable[[Any], int] = sizeof,
                 strict: bool = False):
        self.max_bytes = max_bytes
        self.size_fn = size_fn
        self.strict = strict
        self.nbytes = 0
        self._data = OrderedDict()
        self._sizes = {}

    def __getitem__(self, key):
        value = self._data[key]
        self._data.move_to_end(key)
        return value

    def __setitem__(self, key, value):
        if key in self._data:
            del self[key]
        size = self.size_fn(value.data)
        # checked before adding value, so it isn't counted if this raises
        if (self.strict and not value.written
                and self._unwritten_bytes() + size > self.max_bytes):
            raise ValueError(f"Error caching: {key.path}; unwritten Results would"
                             f" total {format_bytes(self._unwritten_bytes() + size)}"
                             f" but max_bytes is {format_bytes(self.max_bytes)}")
        # unwritten Results can't be evicted, so a written one bigger than the space
        # left beside them would only evict everything else and then itself; don't
        # cache it, since the graph can reload it through read_fn when needed
        if value.written and size > self.max_bytes - self._unwritten_bytes():
            return
        logger.info(f"Caching: {key.path} (size={format_bytes(size)})")
        self._data[key] = value
        self._sizes[key] = size
        self.nbytes += size
        while self.nbytes > self.max_bytes:
            to_evict = next((k for k, v in self._data.items() if v.written), None)
            if to_evict is None:
                logger.warning(f"Cache over budget; unwritten Results total"
                               f" {format_bytes(self.nbytes)} but max_bytes is"
                               f" {format_bytes(self.max_bytes)}")
                break
            logger.info(f"Evicting: {to_evict.path}"
                        f" (size={format_bytes(self._sizes[to_evict])})")
            self._remove(to_evict)

    def _unwritten_bytes(self) -> int:
        return sum(self._sizes[k] for k, v in self._data.items() if not v.written)

    def _remove(self, key):
        del self._data[key]
        self.nbytes -= self._sizes.pop(key)

    def __delitem__(self, key):
        # removals by the cache itself are logged as evictions instead
        logger.info(f"Uncaching: {key.path} (size={format_bytes(self._sizes[key])})")
        self._remove(key)

    def __contains__(self, key):
        # overridden so a membership check doesn't count as a use
        return key in self._data

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)
