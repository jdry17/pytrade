from contextlib import nullcontext
from typing import Dict, Any, Iterable, Union

import pytest

from pytrade.graph import n, GraphRun, LRUCache
from pytrade.graph.core import Graph, _get_input_refs


def graph_1():
    g = Graph()
    g.add_node(2, "a")
    g.add_node(lambda x: x * 3, "b", x=n("a"))
    g.add_node(2, "c")
    g.add_node(5, "d")
    g.add_node(lambda x, y: x * y, "e", x=n("c"), y=n("d"))
    g.add_node(lambda x, y: x + y, "f", x=n("c"), y=n("d"))
    g.add_node(lambda x, y: x * y, "g", args=("e",), y=n("c"))
    return g


def _raise():
    raise ValueError("boom")


#   a --> b(x) --> c
#
#   d
def graph_with_error():
    g = Graph()
    g.add_node(2, "a")
    g.add_node(lambda x: _raise(), "b", x=n("a"))
    g.add_node(lambda x: x, "c", x=n("b"))
    g.add_node(7, "d")
    return g


#   a --> b(x) --> c --> d
def graph_with_error_chain():
    g = Graph()
    g.add_node(2, "a")
    g.add_node(lambda x: _raise(), "b", x=n("a"))
    g.add_node(lambda x: x, "c", x=n("b"))
    g.add_node(lambda x: x, "d", x=n("c"))
    return g


#   a --> b(x)
#
#   c --> d(x)
def graph_with_two_errors():
    g = Graph()
    g.add_node(2, "a")
    g.add_node(lambda x: _raise(), "b", x=n("a"))
    g.add_node(3, "c")
    g.add_node(lambda x: _raise(), "d", x=n("c"))
    return g


@pytest.mark.parametrize(
    ["graph", "node", "expected"],
    [
        pytest.param(
            graph_1(),
            "a",
            GraphRun({
                n("a"): 2
            }, {"succeeded": 1, "failed": 0, "upstream_failed": 0, "skipped": 6})
        ),
        pytest.param(
            graph_1(),
            ["f", "e", "b", "g"],
            GraphRun({
                n("f"): 7,
                n("e"): 10,
                n("b"): 6,
                n("g"): "ee",
            }, {"succeeded": 7, "failed": 0, "upstream_failed": 0, "skipped": 0})
        ),

    ]
)
def test_graph_run(graph: Graph, node: Union[str, Iterable[str]],
                   expected: Dict[str, Any]):
    actual = graph.run(node)
    assert actual == expected


@pytest.mark.parametrize(
    ["graph", "node", "raise_if_error", "expected"],
    [
        # only a runs; the other 6 nodes of graph_1 were never requested
        pytest.param(
            graph_1(),
            "a",
            False,
            {"succeeded": 1, "failed": 0, "upstream_failed": 0, "skipped": 6},
            id="unrequested_nodes_are_skipped"
        ),
        # requesting b pulls in its dependency a, leaving the other 5 skipped
        pytest.param(
            graph_1(),
            "b",
            False,
            {"succeeded": 2, "failed": 0, "upstream_failed": 0, "skipped": 5},
            id="dependencies_of_request_are_run"
        ),
        # every node in the graph is evaluated, including those reached only as
        # predecessors of the requested nodes
        pytest.param(
            graph_1(),
            ["f", "e", "b", "g"],
            False,
            {"succeeded": 7, "failed": 0, "upstream_failed": 0, "skipped": 0},
            id="all_nodes_succeed"
        ),
        # b raises: b is failed, its descendant c is not attempted, and a and
        # the independent d are unaffected
        pytest.param(
            graph_with_error(),
            ["c", "d"],
            False,
            {"succeeded": 2, "failed": 1, "upstream_failed": 1, "skipped": 0},
            id="failure_marks_descendant_upstream_failed"
        ),
        # every node downstream of the failure is attributed to it, not just
        # the first
        pytest.param(
            graph_with_error_chain(),
            "d",
            False,
            {"succeeded": 1, "failed": 1, "upstream_failed": 2, "skipped": 0},
            id="failure_marks_all_descendants_upstream_failed"
        ),
        # d is downstream of the failure but was never requested, so it counts
        # as skipped rather than upstream_failed
        pytest.param(
            graph_with_error_chain(),
            "c",
            False,
            {"succeeded": 1, "failed": 1, "upstream_failed": 1, "skipped": 1},
            id="unrequested_descendant_of_failure_is_skipped"
        ),
        # failures in disjoint branches are tallied separately, and neither has
        # descendants to attribute
        pytest.param(
            graph_with_two_errors(),
            ["b", "d"],
            False,
            {"succeeded": 2, "failed": 2, "upstream_failed": 0, "skipped": 0},
            id="independent_failures_counted_separately"
        ),
        # raise_if_error=True propagates instead of tallying
        pytest.param(
            graph_with_error(),
            ["c", "d"],
            True,
            ValueError(),
            id="raise_if_error_propagates"
        ),
    ]
)
def test_graph_run_stats(graph: Graph, node: Union[str, Iterable[str]],
                         raise_if_error: bool, expected: Union[Dict[str, int], Exception]):
    error = False

    ctx = nullcontext()
    if isinstance(expected, Exception):
        error = True
        ctx = pytest.raises(type(expected))

    with ctx:
        res = graph.run(node, raise_if_error=raise_if_error)
    if not error:
        assert res.stats == expected
        # the four buckets partition the graph
        assert sum(res.stats.values()) == len(graph._nx.nodes)


def _store_fns(written: bool = True):
    """In-memory read_fn/write_fn pair, recording which nodes were read."""
    store, reads = {}, []

    def write_fn(node, data):
        store[node] = data
        return written

    def read_fn(node):
        reads.append(node)
        return store.get(node)

    return read_fn, write_fn, reads


@pytest.mark.parametrize(
    ["max_bytes", "expected_reads"],
    [
        # nothing fits, so every output is reloaded when needed, including the
        # requested ones when collecting results
        pytest.param(0, {"a", "b", "c", "d", "e", "f", "g"}, id="evict_everything"),
        # everything fits, so nothing is reloaded
        pytest.param(10_000, set(), id="evict_nothing"),
    ]
)
def test_graph_run_with_cache(max_bytes: int, expected_reads: set):
    read_fn, write_fn, reads = _store_fns()
    res = graph_1().run(["f", "e", "b", "g"], read_fn=read_fn, write_fn=write_fn,
                        cache=LRUCache(max_bytes))
    assert res == GraphRun({n("f"): 7, n("e"): 10, n("b"): 6, n("g"): "ee"},
                           {"succeeded": 7, "failed": 0, "upstream_failed": 0,
                            "skipped": 0})
    assert {x.path for x in reads} == expected_reads


def test_graph_run_with_cache_keeps_unwritten_outputs():
    # write_fn not returning True means read_fn can't reload, so nothing is evicted
    read_fn, write_fn, reads = _store_fns(written=False)
    res = graph_1().run("g", read_fn=read_fn, write_fn=write_fn, cache=LRUCache(0))
    assert res[n("g")] == "ee"
    assert reads == []


def test_graph_run_with_cache_skips_order_only_edges():
    # b depends on a via add_edge only, so a is never passed to b and never reloaded
    g = Graph()
    g.add_node(1, "a")
    g.add_node(2, "b")
    g.add_edge("a", "b")
    read_fn, write_fn, reads = _store_fns()
    res = g.run("b", read_fn=read_fn, write_fn=write_fn, cache=LRUCache(0))
    assert res[n("b")] == 2
    assert n("a") not in reads


def test_graph_run_with_cache_but_no_read_fn():
    # without read_fn nothing can be reloaded, so nothing is evicted
    _, write_fn, _ = _store_fns()
    res = graph_1().run("g", write_fn=write_fn, cache=LRUCache(0))
    assert res[n("g")] == "ee"


def test_graph_run_with_cache_evicting_unwritten_output():
    class DropAll(dict):
        def __setitem__(self, key, value):
            pass

    with pytest.raises(ValueError, match="wasn't written"):
        graph_1().run("g", cache=DropAll())


def test_graph_run_with_strict_cache_raises():
    # nothing is written, so outputs can't be evicted and the budget can't be
    # met; the cache's error propagates rather than failing the node
    with pytest.raises(ValueError, match="Error caching"):
        graph_1().run("g", raise_if_error=False, cache=LRUCache(0, strict=True))


def test_graph_run_with_cache_size_fn():
    # every output counts as one "byte", so the cache holds at most two
    read_fn, write_fn, reads = _store_fns()
    cache = LRUCache(2, size_fn=lambda x: 1)
    res = graph_1().run(["f", "e", "b", "g"], read_fn=read_fn, write_fn=write_fn,
                        cache=cache)
    assert res[n("g")] == "ee"
    assert len(cache) <= 2


def test_graph_run_clears_node_with_unrequested_successor():
    # values also feeds live, which isn't requested so never runs; values must
    # still be cleared once postgres, its only successor in the run, is done
    g = Graph()
    g.add_node(1, "raw")
    g.add_node(lambda x: x, "values", x=n("raw"))
    g.add_node(lambda x: x, "live", x=n("values"))
    g.add_node(lambda x: x, "postgres", x=n("values"))
    cache = {}
    res = g.run("postgres", cache=cache)
    assert res[n("postgres")] == 1
    assert list(cache) == [n("postgres")]


def _cached_when_run(cache: dict, seen: list):
    """Node fn recording which nodes were cached at the time it ran."""
    def fn(*args, **kwargs):
        seen.extend(x.path for x in cache)
        return True
    return fn


def test_graph_run_clears_node_with_only_order_only_successors():
    # status waits on values via add_edge only, so it never needs values' data;
    # values is cleared as soon as it's computed rather than held until status
    g = Graph()
    g.add_node(1, "raw")
    g.add_node(lambda x: x, "values", x=n("raw"))
    cache, seen = {}, []
    g.add_node(_cached_when_run(cache, seen), "status")
    g.add_edge("values", "status")
    res = g.run("status", cache=cache)
    assert res[n("status")] is True
    assert "values" not in seen
    assert list(cache) == [n("status")]


def test_graph_run_keeps_node_until_data_successor_runs():
    # values feeds b as an arg, and a only via add_edge; a running first must
    # not clear values, since b still needs it
    g = Graph()
    g.add_node(1, "values")
    cache, seen = {}, []
    g.add_node(_cached_when_run(cache, seen), "a")
    g.add_edge("values", "a")
    g.add_node(lambda x, y: x, "b", x=n("values"), y=n("a"))
    res = g.run("b", cache=cache)
    assert res[n("b")] == 1
    assert "values" in seen


@pytest.mark.parametrize("edge_first", [True, False])
def test_graph_inputs_include_arg_also_added_as_edge(edge_first: bool):
    # an arg that's also add_edge'd is still an input, whichever is added first
    g = Graph()
    g.add_node(1, "a")
    if edge_first:
        g.add_placeholder("b")
        g.add_edge("a", "b")
    g.add_node(lambda x: x + 1, "b", x=n("a"))
    if not edge_first:
        g.add_edge("a", "b")
    assert _get_input_refs(g, n("b")) == {n("a")}
    assert g.run("b")[n("b")] == 2


def test_graph_run_clears_read_node_with_only_order_only_successors():
    # with resume, values is read rather than computed; it's still cleared
    # straight away since its only successor doesn't take its data
    read_fn, write_fn, _ = _store_fns()
    write_fn(n("values"), 1)
    g = Graph()
    g.add_node(1, "values")
    cache, seen = {}, []
    g.add_node(_cached_when_run(cache, seen), "status")
    g.add_edge("values", "status")
    res = g.run("status", resume=True, read_fn=read_fn, cache=cache)
    assert res[n("status")] is True
    assert "values" not in seen
