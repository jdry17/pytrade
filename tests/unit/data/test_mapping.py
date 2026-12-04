from contextlib import nullcontext

import numpy as np
import pytest
import pandas as pd
from pytrade.data import map_ids
from pytrade.data.mapping import merge_mappings, validate_mappings
from pytrade.utils.pandas import str_to_pandas


@pytest.mark.parametrize(
    ["mappings", "on", "relationship", "expected"],
    [
        pytest.param(
            pd.DataFrame({
                "app": ["a", "b"],
                "company": ["X", "X"],
                "start_time": [0, 0],
                "end_time": [2, 2],
            }),
            "app",
            "many_to_one",
            None,
            id="valid_many_to_one_single_interval"
        ),
        pytest.param(
            pd.DataFrame({
                "app": ["a", "a"],
                "company": ["X", "Y"],
                "start_time": [0, 0],
                "end_time": [2, 2],
            }),
            "app",
            "many_to_one",
            ValueError(),
            id="invalid_many_to_one_single_interval"
        ),
        pytest.param(
            pd.DataFrame({
                "app": ["a", "b", "a", "b"],
                "company": ["X", "X", "X", "X"],
                "start_time": [0, 0, 2, 1],
                "end_time": [2, 2, 4, 3],
            }),
            "app",
            "many_to_one",
            None,
            id="valid_many_to_one_many_interval"
        ),
        pytest.param(
            pd.DataFrame({
                "app": ["a", "a"],
                "company": ["X", "Y"],
                "start_time": [0, 0],
                "end_time": [2, 2],
            }),
            "app",
            "one_to_many",
            None,
            id="valid_one_to_many_single_interval"
        ),
        pytest.param(
            pd.DataFrame({
                "app": ["a", "b"],
                "company": ["X", "X"],
                "start_time": [0, 0],
                "end_time": [2, 2],
            }),
            "app",
            "one_to_many",
            ValueError(),
            id="invalid_many_to_one_single_interval"
        ),
    ])
def test__validate_mappings(mappings, on, relationship, expected):
    error = False

    ctx = nullcontext()
    if isinstance(expected, Exception):
        error = True
        ctx = pytest.raises(type(expected))
    with ctx:
        # noinspection PyTypeChecker
        actual = validate_mappings(mappings, on, relationship=relationship)

    if not error:
        assert actual is None


@pytest.mark.parametrize(
    ["data", "mappings", "on", "expected"],
    [
        pytest.param(
            pd.DataFrame({
                "time": [0, 0, 0, 0, 2, 2, 2, 2, 5, 5, 5, 10],
                "app": ["a", "b", "c", "d", "a", "b", "c", "d", "a", "b", "c", "a"],
                "downloads": [10, 20, 30, 20, 10, 20, 30, 10, 20, 30, 20, 10],
            }),
            # below deliberately contains duplicate mapping info for a
            pd.DataFrame({
                "app": ["a", "a", "b", "c", "a"],
                "company": ["X", "X", "X", "Z", "Q"],
                "start_time": [0, 2, 0, 0, 10],
                "end_time": [4, 3, 4, 6, 12],
            }),
            "app",
            str_to_pandas("""
              time app  downloads company
                 0   a         10       X
                 0   b         20       X
                 0   c         30       Z
                 0   d         20     NaN
                 2   a         10       X
                 2   b         20       X
                 2   c         30       Z
                 2   d         10     NaN
                 5   a         20     NaN
                 5   b         30     NaN
                 5   c         20       Z
                10   a         10       Q
            """)
        )
    ])
def test__map_ids(data, mappings, on, expected):
    error = False

    ctx = nullcontext()
    if isinstance(expected, Exception):
        error = True
        ctx = pytest.raises(type(expected))
    with ctx:
        actual = map_ids(data, mappings, on)

    if not error:
        pd.testing.assert_frame_equal(actual, expected, check_names=False,
                                      atol=1e-3)


@pytest.mark.parametrize(
    ["args", "expected"],
    [
        pytest.param(
            (
                pd.DataFrame({
                    "topic_id": [2],
                    "instagram_username": ["foo"],
                    "start_time": [1],
                    "end_time": [5],
                }),
                pd.DataFrame({
                    "topic_id": [2, 2],
                    "tiktok_username": ["bar", "qux"],
                    "start_time": [1, 4],
                    "end_time": [4, 5],
                }),
            ),
            # start/end return type will always be float
            pd.DataFrame({
                "start_time": [1.0, 4.0],
                "end_time": [4.0, 5.0],
                "topic_id": [2, 2],
                "instagram_username": ["foo", "foo"],
                "tiktok_username": ["bar", "qux"],
            }),
            id="single_topic_no_nans",
        ),
        pytest.param(
            (
                pd.DataFrame({
                    "topic_id": [1, 1],
                    "instagram_username": ["foo", "bar"],
                    "start_time": [1, 4],
                    "end_time": [4, 5],
                }),
                pd.DataFrame({
                    "topic_id": [1],
                    "tiktok_username": ["qux"],
                    "start_time": [np.nan],
                    "end_time": [np.nan],
                }),
            ),
            pd.DataFrame({
                "start_time": [np.nan, 1, 4, 5],
                "end_time": [1, 4, 5, np.nan],
                "topic_id": [1, 1, 1, 1],
                "instagram_username": [np.nan, "foo", "bar", np.nan],
                "tiktok_username": ["qux", "qux", "qux", "qux"],
            }),
            id="single_topic_nans",
        ),
        pytest.param(
            (
                pd.DataFrame({
                    "topic_id": [1, 2],
                    "instagram_username": ["foo", "bar"],
                    "start_time": [1, 1],
                    "end_time": [3, 5],
                }),
                pd.DataFrame({
                    "topic_id": [1],
                    "instagram_username": ["foo"],
                    "start_time": [3],
                    "end_time": [5],
                }),
            ),
            # start/end return type will always be float
            pd.DataFrame({
                "start_time": [1.0, 1.0],
                "end_time": [5.0, 5.0],
                "topic_id": [1, 2],
                "instagram_username": ["foo", "bar"],
            }),
            id="union_two_identifiers",
        ),
    ],
)
def test__merge_mappings(args, expected):
    actual = merge_mappings(*args)
    pd.testing.assert_frame_equal(actual, expected, check_like=True, check_names=False)
