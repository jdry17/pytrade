import pandas as pd
import pytest

from pytrade.data.processing import compute_xs_avg, merge_overlapping_intervals, \
    interval_difference
from pytrade.utils.pandas import str_to_pandas


@pytest.mark.parametrize(
    ["data", "weights", "expected"],
    [
        pytest.param(
            str_to_pandas("""
                index  A  B
                    0  0  1
                    1  2  3
                    2  4  5
      """, index_col="index"),
            None,
            str_to_pandas(
                """
                index average
                0         0.5
                1         2.5
                2         4.5
                """, index_col="index",
                squeeze=True
            ),
            id="unweighted"
        ),
        pytest.param(
            str_to_pandas("""
              index  A  B
                  0  0  1
                  1  2  3
                  2  4  5
            """, index_col="index"),
            {"A": 1, "B": 2},
            str_to_pandas(
                """
                index average
                0     0.666
                1     2.666
                2     4.666
                """, index_col="index",
                squeeze=True
            ),
            id="weighted"
        ),
    ]
)
def test_compute_xs_avg(data, weights, expected):
    actual = compute_xs_avg(data, weights)
    pd.testing.assert_series_equal(actual, expected, check_names=False, atol=1e-3)


@pytest.mark.parametrize(
    ["intervals", "expected"],
    [
        pytest.param(
            str_to_pandas("""
                index  start  end
                    0      1    6
                    1      4    8
                    2      2    3
                    3      -1   2
                    4      12  15
      """, index_col="index"),
            str_to_pandas("""
                index  start  end
                    0     -1    8
                    1     12   15
      """, index_col="index"),
        ),
        # a null start reads as the beginning of time and a null end as the end of
        # it, so the first interval swallows one that starts after it and the last
        # runs on past everything. The gap between them survives
        pytest.param(
            str_to_pandas("""
                index  start       end
                    0  NaT         2004-01-01
                    1  2002-01-01  2003-01-01
                    2  2010-01-01  2012-01-01
                    3  2011-01-01  NaT
      """, index_col="index", parse_dates=["start", "end"]),
            str_to_pandas("""
                index  start       end
                    0  NaT         2004-01-01
                    1  2010-01-01  NaT
      """, index_col="index", parse_dates=["start", "end"]),
            id="null_edges_are_unbounded",
        ),
        # the same shape over a nullable integer column, which has to survive the
        # round trip through float that the merge needs
        pytest.param(
            str_to_pandas("""
                index  start  end
                    0  NA     4
                    1  1      3
                    2  10     12
                    3  11     NA
      """, index_col="index", dtype={"start": "Int64", "end": "Int64"}),
            str_to_pandas("""
                index  start  end
                    0  NA     4
                    1  10     NA
      """, index_col="index", dtype={"start": "Int64", "end": "Int64"}),
            id="nullable_integer_edges",
        ),
        pytest.param(
            str_to_pandas("""
                index  start  end
                    0  NaN    4.0
                    1  1.0    3.0
                    2  10.0   12.0
                    3  11.0   NaN
      """, index_col="index"),
            str_to_pandas("""
                index  start  end
                    0  NaN    4.0
                    1  10.0   NaN
      """, index_col="index"),
            id="float_edges",
        ),
    ]
)
def test_merge_overlapping_intervals(intervals, expected):
    actual = merge_overlapping_intervals(intervals)
    pd.testing.assert_frame_equal(actual, expected, check_names=False)


@pytest.mark.parametrize(
    ["intervals_1", "intervals_2", "expected"],
    [
        pytest.param(
            str_to_pandas("""
            index  start  end
                0     -5   3
      """, index_col="index"),
            str_to_pandas("""
                index  start  end
                    0      1    6
                    1      4    8
                    2      2    3
                    3      -1   2
                    4      12  15
      """, index_col="index"),
            str_to_pandas("""
                index  start  end
                    0     -5   -1
      """, index_col="index"),
        ),
        pytest.param(
            str_to_pandas("""
                  index  start  end
                      0      6   20
            """, index_col="index"),
            str_to_pandas("""
              index  start  end
                  0      1    6
                  1      4    8
                  2      2    3
                  3      -1   2
                  4      12  15
            """, index_col="index"),
            str_to_pandas("""
              index  start  end
                  0      8   12
                  1     15   20
            """, index_col="index"),
        ),
        pytest.param(
            str_to_pandas("""
                  index  start  end
                      0      0    5
                      1     10   15
            """, index_col="index"),
            str_to_pandas("""
              index  start  end
                  0     -2    2
                  1      3    6
                  2     12   20
                  3     25   30
            """, index_col="index"),
            str_to_pandas("""
              index  start  end
                  0      2    3
                  1     10   12
            """, index_col="index"),
        )
    ]
)
def test_interval_difference(intervals_1, intervals_2, expected):
    actual = interval_difference(intervals_1, intervals_2)
    pd.testing.assert_frame_equal(actual, expected, check_names=False)
