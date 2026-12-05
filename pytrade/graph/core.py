import fnmatch
import itertools
import logging
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Any, MutableMapping
from typing import Optional, Callable
from typing import Set
from typing import Union, Iterable, Tuple, List

import networkx as nx
from IPython.utils.capture import capture_output
from matplotlib import pyplot as plt

from pytrade.utils.collections import ensure_list, ensure_set
from pytrade.utils.formatting import format_bytes
from pytrade.utils.functions import partial, map_args_and_kwargs
from pytrade.utils.random import generate_uid

try:
    import memray
except ImportError:
    # memray has no Windows build; only needed when profile_mem is enabled
    memray = None

logger = logging.getLogger(__name__)

if memray is not None:
    # suppress memray's native "correcting symbol" warnings; unrelated to our
    # usage
    memray.set_log_level(logging.ERROR)


def _profile_call(
        fn: Callable, args: Tuple, kwargs: Dict) -> Tuple[Any, float, float, float]:
    """
    Call ``fn(*args, **kwargs)``, measuring elapsed time, peak memory
    increment, and memory retained by the call (leaked allocations).

    get_leaked_allocation_records() walks every allocation still live when
    tracking stops, which for a call that processes hundreds of millions of
    rows can take far longer than the call itself -- e.g. tens of minutes on
    top of reddit/pushshift's ~30 minute month-file processing. memray has no
    cheaper way to get this figure (its own CLI computes it the same way), and
    nothing in this repo consumes it beyond the log line it's printed in --
    see run()'s profile_mem, off by default for exactly this reason.
    """
    if memray is None:
        raise RuntimeError(
            "profile_mem requires memray, which is not installed; memray is"
            " only available on Linux and macOS")
    t0 = time.time()
    path = tempfile.mktemp(suffix=".bin")
    tracker = memray.Tracker(path)
    with capture_output(display=True):
        # only Tracker's own entry (which prints the greenlet warning, if
        # applicable) needs its output suppressed -- fn's own output must stay
        # visible; capture_output covers both a Jupyter display_pub message and
        # a plain stderr write, depending on whether a shell is active
        tracker.__enter__()
    try:
        res = fn(*args, **kwargs)
    finally:
        tracker.__exit__(None, None, None)
    reader = memray.FileReader(path)
    incr = reader.metadata.peak_memory
    leaked = sum(r.size for r in reader.get_leaked_allocation_records())
    os.remove(path)

    time_ = time.time() - t0
    return res, time_, incr, leaked


# allow "=" and "." below since useful to set namespace to "alpha=0.5" when
# doing experiments
NODE_PATH_REGEX = "^[a-zA-Z0-9_\.=]+(\/[a-zA-Z0-9_\.=]+)*$"

NodeRefOrStr = Union["NodeRef", str]

# TODO: change to just allow \w word characters?
NAMESPACE_REGEX = "^[a-zA-Z0-9_\.=-]+$"

_NAMESPACE_STACK: List[str] = []


class UnknownRefException(Exception):
    pass


class ExecutorType(Enum):
    SYNC = 0
    PROC = 2


@contextmanager
def set_ns(namespaces: Union[str, Iterable[str]]):
    global _NAMESPACE_STACK
    namespaces = ensure_list(namespaces)
    namespaces = [y for x in namespaces for y in x.split("/")]
    for ns in namespaces:
        if not re.match(NAMESPACE_REGEX, ns):
            raise ValueError(f"Error creating namespace: {ns};"
                             f" namespace can only contain alphanumeric"
                             f" characters, \"=\", \"_\", and \".\" ")

    prev_stack = _NAMESPACE_STACK.copy()
    try:
        _NAMESPACE_STACK.extend(namespaces)
        yield
    finally:
        _NAMESPACE_STACK = prev_stack


def get_ns() -> Tuple[str]:
    return tuple(_NAMESPACE_STACK)


def fully_qualified_name(name: str, namespace: Tuple[str, ...]):
    return "/".join(list(namespace) + [name])


@dataclass(frozen=True)
class NodeRef:
    name: str
    # namespace must be tuple for NodeRef to be hashable
    namespace: Tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.namespace, tuple):
            raise ValueError(
                "Error creating NodeRef; namespace must be a tuple")

    @property
    def path(self):
        return fully_qualified_name(self.name, self.namespace)


def path_to_ref(path: str, namespace: Tuple[str, ...] = ()):
    # TODO: validate path/ namespace
    while path.startswith("../"):
        path = path.removeprefix("../")
        namespace = namespace[:-1]

    split = tuple(path.split("/"))
    if path.startswith("/"):
        return NodeRef(name=split[-1], namespace=split[1:-1])
    return NodeRef(name=split[-1], namespace=namespace + split[:-1])


def n(path: str):
    # the node ref you get depends on current namespace
    namespace = tuple(_NAMESPACE_STACK)
    return path_to_ref(path, namespace)


def _deref_arg(arg: Any, res: Dict[NodeRef, Any], aliases: Dict[NodeRef, NodeRef]):
    _deref_fn = partial(_deref_arg, res=res, aliases=aliases)
    if isinstance(arg, NodeRef):
        return res[aliases.get(arg, arg)]
    elif isinstance(arg, Dict):
        return {_deref_fn(k): _deref_fn(v) for k, v in arg.items()}
    elif isinstance(arg, Tuple):
        return tuple(_deref_fn(x) for x in arg)
    elif isinstance(arg, List):
        return list(_deref_fn(x) for x in arg)
    return arg


@dataclass
class Result:
    """A node's output as held in the cache; written if read_fn can reload it."""
    data: Any
    written: bool


def _get_data(node: NodeRef, done: Dict[NodeRef, Optional[bool]],
          cache: MutableMapping[NodeRef, Result], read_fn: Optional[Callable]):
    """Gets a computed node's output from the cache, reloading it if evicted."""
    try:
        return cache[node].data
    except KeyError:
        pass
    # tracked outside the cache since an evicted result takes its flag with it
    if not done[node]:
        raise ValueError(f"Error loading node: {node.path}; cache evicted it but it"
                         f" wasn't written, and caches must not evict unwritten"
                         f" results")
    data = read_fn(node)
    if data is None:
        raise ValueError(f"Error reloading evicted node: {node.path}; read_fn"
                         f" returned no data")
    # read-through, so the cache can make room by evicting other outputs
    cache[node] = Result(data, True)
    return data

def _extract_refs(*args, **kwargs) -> Set[NodeRef]:
    def _extract(node_refs: Set, arg: Any) -> None:
        if isinstance(arg, NodeRef):
            node_refs.add(arg)
        elif isinstance(arg, Dict):
            for x in itertools.chain(arg.keys(), arg.values()):
                _extract(node_refs, x)
        # must use (Tuple, List) instead of Iterable below since strings are
        # instances of Iterable
        elif isinstance(arg, (Tuple, List)):
            for x in arg:
                _extract(node_refs, x)

    node_refs = set()
    _extract(node_refs, args)
    _extract(node_refs, kwargs)
    return node_refs


def _str_to_node_ref(x: Any):
    if isinstance(x, str):
        return n(x)
    return x


def _get_nodes_from_patterns(
        graph: "Graph", patterns: Set[NodeRefOrStr]) -> Set[NodeRef]:
    nodes = set()
    nodes.update([x for x in patterns if isinstance(x, NodeRef)])
    nodes.update(graph.search([x for x in patterns if isinstance(x, str)]))
    return nodes


def _get_input_refs(graph: "Graph", node: NodeRef) -> Set[NodeRef]:
    """Gets the nodes passed to a node as args, excluding add_edge-only ones."""
    attrs = graph._nx.nodes[graph._aliases.get(node, node)]
    # placeholders have no args until filled
    refs = _extract_refs(*attrs.get("args", ()), **attrs.get("kwargs", {}))
    return {graph._aliases.get(x, x) for x in refs}


def _eval_node(graph: "Graph", nodes: Set[NodeRef], node: NodeRef,
               done: Dict[NodeRef, Optional[bool]], dirty_nodes: Set[NodeRef],
               read_fn: Optional[Callable] = None,
               write_fn: Optional[Callable] = None, raise_if_error: bool = True,
               *, run_nodes: Set[NodeRef], stats: Dict[str, int],
               out_sizes: Dict[NodeRef, float], profile_mem: bool = False,
               cache: MutableMapping[NodeRef, Result]):
    # done maps completed nodes to whether written; None for failed ones
    if node in done:
        return

    attrs = graph._nx.nodes[node]
    if read_fn is not None and node not in dirty_nodes:
        logger.debug(f"Trying to read: {node.path}")
        if profile_mem:
            data, node_time, node_incr, node_leaked = \
                _profile_call(read_fn, (node,), {})
        else:
            t0 = time.time()
            data = read_fn(node)
            node_time = time.time() - t0
        if data is not None:
            if profile_mem:
                logger.info(
                    f"Read: {node.path} (time={node_time:.2f}s, "
                    f"incr={format_bytes(node_incr)}, "
                    f"size={format_bytes(node_leaked)})")
                out_sizes[node] = node_leaked
            else:
                logger.info(f"Read: {node.path} (time={node_time:.2f}s)")
            # data read from the store can always be reloaded
            done[node] = True
            cache[node] = Result(data, True)
            stats["succeeded"] += 1
            _maybe_clear(graph, node, nodes, done, run_nodes=run_nodes,
                         out_sizes=out_sizes, profile_mem=profile_mem, cache=cache)
            return
        else:
            logger.debug(f"No data found for: {node.path}")

    # sorted, as set order follows str hashes, which are randomised per process
    # - so execution order (and with it peak memory) would vary run to run
    for predecessor in sorted(graph.predecessors(node), key=lambda x: x.path):
        _eval_node(graph, nodes, predecessor, done, dirty_nodes, read_fn,
                   write_fn, raise_if_error, run_nodes=run_nodes, stats=stats,
                   out_sizes=out_sizes, profile_mem=profile_mem, cache=cache)
    # node marked complete if predecessor errored and raise_if_error=False
    if node in done:
        return

    logger.info(f"Computing: {node.path}")
    # only refs passed as args are loaded; order-only edges (add_edge) aren't
    aliases = graph.aliases
    inputs = {ref: _get_data(ref, done, cache, read_fn)
              for ref in _get_input_refs(graph, node)}
    node_args, node_kwargs = map_args_and_kwargs(
        partial(_deref_arg, res=inputs, aliases=aliases),
        attrs["args"], attrs["kwargs"])
    del inputs

    try:
        if profile_mem:
            data, node_time, node_incr, node_leaked = \
                _profile_call(attrs["fn"], node_args, node_kwargs)
            logger.info(
                f"Computed: {node.path} (time={node_time:.2f}s, "
                f"incr={format_bytes(node_incr)}, "
                f"size={format_bytes(node_leaked)})")
            out_sizes[node] = node_leaked
        else:
            t0 = time.time()
            data = attrs["fn"](*node_args, **node_kwargs)
            node_time = time.time() - t0
            logger.info(f"Computed: {node.path} (time={node_time:.2f}s)")

        # write_fn returns True if read_fn can reload the data, which tells the
        # cache it may evict it
        done[node] = (write_fn is not None and write_fn(node, data) is True
                      and read_fn is not None)
        # counted only once the write has also succeeded, so a failing write_fn
        # marks the node failed rather than succeeded
        stats["succeeded"] += 1
    except Exception:
        if raise_if_error:
            logger.critical(f"Error computing node {node}", exc_info=True)
            raise
        logger.warning(f"Error computing node {node}; proceeding to compute"
                       f" non-descendant nodes since raise_if_error=False",
                       exc_info=True)
        stats["failed"] += 1
        done[node] = None
        for descendant in graph.descendants(node):
            # only descendants that would otherwise have run are attributed to
            # this failure; ones outside the run's closure were never going to
            # be evaluated, so they stay in the skipped bucket
            if descendant not in done and descendant in run_nodes:
                stats["upstream_failed"] += 1
            done[descendant] = None
    else:
        # outside the try so an error raised by the cache (e.g., a strict
        # LRUCache over budget) propagates, rather than failing the node
        cache[node] = Result(data, done[node])

    # the node itself too, which may have no successors that need its data
    for x in [node, *graph.predecessors(node)]:
        _maybe_clear(graph, x, nodes, done, run_nodes=run_nodes,
                     out_sizes=out_sizes, profile_mem=profile_mem, cache=cache)


def _maybe_clear(graph: "Graph", node: NodeRef, nodes: Set[NodeRef],
                 done: Dict[NodeRef, Optional[bool]], *,
                 run_nodes: Set[NodeRef], out_sizes: Dict[NodeRef, float],
                 profile_mem: bool,
                 cache: MutableMapping[NodeRef, Result]) -> None:
    """Clears a node's data once no successor left to run is passed it."""
    # requested nodes are returned at the end, so are kept. Successors outside
    # run_nodes (e.g., unrequested live/values nodes) never run, and order-only
    # ones (add_edge) never read the data, so neither holds it
    if node in nodes or node not in cache:
        return
    if not all(x in done for x in graph._nx.successors(node)
               if x in run_nodes and node in _get_input_refs(graph, x)):
        return
    if profile_mem:
        # size is the value recorded when the node was computed, not a fresh
        # measurement -- wrong if the data was mutated in place since
        logger.info(f"Clearing: {node.path} "
                    f"(size={format_bytes(out_sizes.get(node, 0))})")
    else:
        logger.info(f"Clearing: {node.path}")
    cache.pop(node, None)


class GraphRun:
    def __init__(self, res: Dict, stats: Dict[str, int]):
        self._res = res
        self._stats = stats

    @property
    def stats(self) -> Dict[str, int]:
        return self._stats

    def __getitem__(self, item):
        if isinstance(item, str):
            item = n(item)
        return self._res[item]

    def __eq__(self, other):
        return self._res == other._res and self._stats == other._stats

    # TODO: accept pattern rather than regex like in graph.search?
    def list_nodes(self, regex: Optional[str] = None) -> Set[str]:
        nodes = [x.path for x in self._res.keys()]
        if regex is not None:
            nodes = [x for x in nodes if re.search(regex, x)]
        return set(nodes)


class Graph:

    def __init__(self):
        self._nx = nx.DiGraph()
        self._aliases: Dict[NodeRef, NodeRef] = {}
        self._placeholders: Set[NodeRef] = set()

    def add_node(self, fn: Any, path: Optional[NodeRefOrStr] = None,
                 args: Tuple[Any, ...] = (), **kwargs) -> NodeRef:
        if path is None:
            path = generate_uid(6)

        if not callable(fn):
            if args or kwargs:
                raise ValueError("Error adding node; args and kwargs must be empty if"
                                 " fn isn't callable")
            const = fn
            # must return const below rather than fn!
            fn = lambda: const  # noqa: E731

        node_ref = path
        if isinstance(node_ref, str):
            node_ref = n(node_ref)

        node_attrs = dict(fn=fn, args=args, kwargs=kwargs)
        if node_ref in self._nx.nodes:
            if node_ref not in self._placeholders:
                raise ValueError(f"Node already exists with ref: {node_ref}")
            self._placeholders.remove(node_ref)

        if node_ref not in self._nx.nodes:
            self._nx.add_node(node_ref)

        self._nx.nodes[node_ref].update(node_attrs)
        for arg_ref in _extract_refs(*args, **kwargs):
            arg_ref_ = self._aliases.get(arg_ref, arg_ref)
            if arg_ref_ not in self._nx.nodes:
                raise UnknownRefException(
                    f"Error adding node: {node_ref.path}; {arg_ref.path} doesn't"
                    f" exist")
            self._nx.add_edge(arg_ref_, node_ref)
        return node_ref

    def add_placeholder(self, path: NodeRefOrStr) -> NodeRef:
        """
        Adds a placeholder node.
        """
        if isinstance(path, str):
            path = n(path)
        if path in self._placeholders or path in self.nodes:
            return
        self._nx.add_node(path)
        self._placeholders.add(path)

    def add_alias(self, src: NodeRefOrStr, alias: NodeRefOrStr) -> NodeRef:
        """
        Adds an alias for a node.

        Parameters
        ----------
        src
            Node to alias. May be an alias itself.
        alias
            Alias to create.

        Returns
        -------
        alias
        """
        if isinstance(src, str):
            src = n(src)
        if isinstance(alias, str):
            alias = n(alias)

        if src == alias:
            return alias

        if alias in self.nodes:
            if alias not in self._placeholders:
                raise ValueError("Error adding alias; alias already exists")

        if src not in self.nodes:
            raise UnknownRefException(
                f"Error adding alias: {alias.path}; {src.path} doesn't"
                f" exist")

        if src in self._aliases:
            src = self._aliases[src]

        if alias in self._placeholders:
            for edge in self._nx.out_edges(alias):
                self._nx.add_edge(src, edge[1])
            # below removes node and all edges
            self._nx.remove_node(alias)
            self._placeholders.remove(alias)

        self._aliases[alias] = src
        return alias

    def add_edge(self, u: NodeRefOrStr, v: NodeRefOrStr) -> None:
        """
        Can be used to add implicit dependency between nodes.
        """
        # TODO: add nodes if unknown
        if isinstance(u, str):
            u = n(u)
        if isinstance(v, str):
            v = n(v)
        u = self._aliases.get(u, u)
        v = self._aliases.get(v, v)
        self._nx.add_edge(u, v)

    @property
    def aliases(self) -> Dict[NodeRef, NodeRef]:
        return self._aliases.copy()

    @property
    def nodes(self) -> Set[NodeRef]:
        nodes = set(self._nx.nodes)
        aliases = set(self._aliases.keys())
        return nodes.union(aliases)

    def search(self, pattern: Union[str, Iterable[str]]) -> Set[NodeRef]:
        nodes = set()
        paths_str = set(x.path for x in self.nodes)
        for p in ensure_set(pattern):
            nodes.update([n(f"/{path}") for path in fnmatch.filter(paths_str, p)])
        return nodes

    def ancestors(self, node: NodeRef) -> Set[NodeRef]:
        """
        Gets node ancestors, i.e., dependencies.
        """
        node = self._aliases.get(node, node)
        return nx.ancestors(self._nx, node)

    def predecessors(self, node: NodeRef) -> Set[NodeRef]:
        """
        Gets node predecessors, i.e., direct dependencies of the node.
        """
        node = self._aliases.get(node, node)
        return set(self._nx.predecessors(node))

    def descendants(self, node: NodeRef) -> Set[NodeRef]:
        """
        Gets node descendants, i.e., nodes which depend on the node.
        """
        node = self._aliases.get(node, node)
        return nx.descendants(self._nx, node)

    def successors(self, node: NodeRef) -> Set[NodeRef]:
        """
        Gets node successors i.e., nodes which directly depend on the node.
        """
        node = self._aliases.get(node, node)
        return set(self._nx.successors(node))

    def subgraph(self, node: Union[NodeRef, Set[NodeRef]]):
        g = Graph()
        nodes = set(self._aliases.get(x, x) for x in ensure_set(node))
        ancestors = set()
        for node in nodes:
            ancestors.update(self.ancestors(node))

        aliases = {k: v for k, v in self._aliases.items() if v in ancestors}
        g._nx = self._nx.subgraph(ancestors)
        g._aliases = aliases
        return g

    def plot(
            self,
            figsize: Tuple[int, int] = (12, 3),
            font_color: str = "red",
            font_weight: str = "bold",
            edge_color: Optional[Union[str, Tuple]] = (0, 0, 0, 0.5)
    ):
        """
        Plots the graph.

        Notes
        -----
        See: https://networkx.org/documentation/stable/auto_examples/graph
        /plot_dag_layout.html
        """
        plt.figure(figsize=figsize)
        g = self._nx.copy()
        for alias in self._aliases:
            g.add_node(alias)
            g.add_edge(self._aliases[alias], alias)
        for layer, nodes in enumerate(nx.topological_generations(g)):
            for node in nodes:
                g.nodes[node]["layer"] = layer
        colors = ["#ffb399" if x in self._aliases else "#99ccff" for x in g.nodes]
        pos = nx.multipartite_layout(g, subset_key="layer")
        labels = {x: x.path for x in g.nodes}
        nx.draw_networkx(g, pos=pos, arrows=True, labels=labels, node_color=colors,
                         font_color=font_color, font_weight=font_weight,
                         edge_color=edge_color)

    def clear(self) -> None:
        self._nx.clear()
        self._aliases.clear()

    def _run_sync(self, nodes: Set[NodeRef], dirty_nodes: Set[NodeRef],
                  read_fn: Optional[Callable] = None,
                  write_fn: Optional[Callable] = None,
                  raise_if_error: bool = True,
                  *, run_nodes: Set[NodeRef],
                  stats: Dict[str, int],
                  profile_mem: bool = False,
                  cache: Optional[MutableMapping[NodeRef, Result]] = None
                  ) -> Dict[NodeRef, Any]:
        if cache is None:
            cache = {}
        done = {}
        out_sizes = {}
        nodes_ = set(self._aliases.get(x, x) for x in nodes)
        # sorted for a deterministic execution order - see _eval_node
        for node in sorted(nodes_, key=lambda x: x.path):
            _eval_node(self, nodes_, node, done, dirty_nodes, read_fn, write_fn,
                       raise_if_error=raise_if_error, run_nodes=run_nodes, stats=stats,
                       out_sizes=out_sizes, profile_mem=profile_mem, cache=cache)
        # failed nodes (done is None) have no output
        return {k: None if done[k] is None else _get_data(k, done, cache, read_fn)
                for k in nodes if k in done}

    def run(self, node: Union[NodeRefOrStr, Set[NodeRefOrStr]],
            resume: bool = False,
            exclude: Optional[Union[NodeRefOrStr, Set[NodeRefOrStr]]] = None,
            zap: Optional[Union[NodeRefOrStr, Set[NodeRefOrStr]]] = None,
            read_fn: Optional[Callable] = None,
            write_fn: Optional[Callable] = None,
            raise_if_error: bool = True,
            allow_unfilled_placeholders: bool = True,
            executor_type: ExecutorType = ExecutorType.SYNC,
            max_workers: Optional[int] = None,
            profile_mem: bool = False,
            cache: Optional[MutableMapping[NodeRef, Result]] = None
            ) -> GraphRun:
        """
        Parameters
        ----------
        cache
            Dict-like store mapping nodes to their Results until no longer needed,
            e.g., a size-bounded LRUCache. A Result is written if write_fn returned
            True, signalling read_fn can reload it. The cache may evict written
            Results, which are then reloaded through read_fn when next needed, but
            must never evict unwritten ones. Defaults to an unbounded dict.
        profile_mem
            Track peak memory and leaked-allocation size per node via memray
            (logged in the "Computing"/"Read"/"Clearing" lines). Off by
            default: leaked-allocation size in particular is walked from the
            full allocation trace after each node finishes, which for a node
            processing very large volumes of data can take much longer than
            the node itself -- see _profile_call. Nodes always time
            themselves via plain wall-clock time regardless of this flag;
            pass True to additionally get memory figures in the log.
        """
        logger.info("Running graph")

        nodes = _get_nodes_from_patterns(self, ensure_set(node))
        excludes = set()
        if exclude is not None:
            excludes = _get_nodes_from_patterns(self, ensure_set(exclude))

        if self._placeholders:
            if not allow_unfilled_placeholders:
                raise ValueError(f"Error running graph; unfilled placeholders:"
                                 f" {', '.join(x.path for x in self._placeholders)}")
            placeholder_excludes = set(self._placeholders)
            for placeholder in self._placeholders:
                placeholder_excludes.update(self.descendants(placeholder))
            logger.warning(f"Excluding nodes due to unfilled placeholders:"
                           f" {', '.join(x.path for x in placeholder_excludes)}")
            excludes.update(placeholder_excludes)

        nodes = nodes.difference(excludes)

        zaps = (set() if zap is None else
                _get_nodes_from_patterns(self, ensure_set(zap)))
        if zaps:
            logger.info(f"Zapping nodes: {', '.join([x.path for x in zaps])}")

        nodes_ = set(self._aliases.get(x, x) for x in nodes)
        zaps_ = set(self._aliases.get(x, x) for x in zaps)

        dirty_nodes_ = self._nx.nodes
        if resume:
            dirty_nodes_ = set(zaps_)
            for node in zaps_:
                dirty_nodes_.update(self.descendants(node))

        # we construct run_nodes just so we count nodes downstream of failure
        # as skipped if they weren't every in the subgraph to be computed
        run_nodes = set(nodes_)
        for node in nodes_:
            run_nodes.update(self.ancestors(node))

        stats = {"succeeded": 0, "failed": 0, "upstream_failed": 0, "skipped": 0}
        kwargs = {"nodes": nodes_, "dirty_nodes": dirty_nodes_,
                  "read_fn": read_fn, "write_fn": write_fn,
                  "raise_if_error": raise_if_error, "run_nodes": run_nodes,
                  "stats": stats, "profile_mem": profile_mem, "cache": cache}
        if executor_type in [ExecutorType.PROC]:
            kwargs["max_workers"] = max_workers

        if executor_type == ExecutorType.SYNC:
            res = self._run_sync(**kwargs)
        else:
            raise ValueError(f"Executor type must be: {ExecutorType.SYNC}")

        # derived rather than counted, so that nodes never visited - whether
        # outside the closure, excluded, or short-circuited by a read_fn cache
        # hit on a descendant - all land here, and the four buckets partition
        # the graph exactly
        stats["skipped"] = (len(self._nx.nodes) - stats["succeeded"]
                            - stats["failed"] - stats["upstream_failed"])

        return GraphRun(
            {node: res[self._aliases.get(node, node)] for node in nodes}, stats)
