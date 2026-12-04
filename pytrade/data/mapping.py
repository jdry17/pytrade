from typing import Collection, Optional, Literal

import numpy as np
import pandas as pd
from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype
from pytrade.utils.pandas import empty_df


def validate_mappings(
        mappings: pd.DataFrame, on: str,
        relationship: Literal["many_to_one", "one_to_many", "many_to_many"]):
    if len(mappings.columns) != 4 or not all(
            x in mappings.columns for x in ["start_time", "end_time", on]
    ):
        raise ValueError(
            "Error mapping IDs; mappings must have start and end time"
            " columns, as well as one for the internal IDs and one for"
            " the external IDs"
        )

    if is_datetime64_any_dtype(mappings["start_time"]) and is_datetime64_any_dtype(
            mappings["end_time"]):
        start_of_time = pd.Timestamp.min
        end_of_time = pd.Timestamp.max
    elif is_numeric_dtype(mappings["start_time"]) and is_numeric_dtype(
            mappings["end_time"]):
        start_of_time = -np.inf
        end_of_time = np.inf
    else:
        raise ValueError("Start and end time columns must either both be of datetime"
                         " type, or both be numeric")

    mappings = mappings.copy(deep=False)
    mappings["start_time"] = mappings["start_time"].fillna(start_of_time)
    mappings["end_time"] = mappings["end_time"].fillna(end_of_time)

    external_id_col = mappings.columns.difference(["start_time", "end_time", on])[0]

    if relationship == "many_to_many":
        return
    elif relationship == "many_to_one":
        many_col = on
        one_col = external_id_col
        many_id_type = "internal"
        one_id_type = "external"
    elif relationship == "one_to_many":
        many_col = external_id_col
        one_col = on
        many_id_type = "external"
        one_id_type = "internal"
    else:
        raise ValueError("Error validating mappings; relationship must be"
                         " \"many_to_one\", \"one_to_many\" or \"many_to_many\"")

    times = np.sort(np.unique(
        np.concatenate([mappings["start_time"].values, mappings["end_time"].values])
    ))
    res = []
    for start_time_, end_time_ in zip(times[:-1], times[1:]):
        # must have >= below for end time comparision!
        res_ = mappings[
            (mappings["start_time"] <= start_time_) &
            (mappings["end_time"] >= end_time_)
            ][[many_col, one_col]].copy(deep=False)
        if not res_.empty:
            res_["start_time_"] = start_time_
            res_["end_time_"] = end_time_
            res.append(res_)

    if res:
        res = pd.concat(res, ignore_index=True)
    else:
        res = pd.DataFrame(columns=[many_col, one_col, "start_time_"])

    count = res.groupby(["start_time_", "end_time_", many_col])[one_col].nunique()
    count = count.loc[count > 1]

    if not count.empty:
        errors = ""
        for (start_time_, end_time_, many_id) in count.index:
            mapped_ = res[
                (res["start_time_"] == start_time_) &
                (res[many_col] == many_id)
                ]
            error_ids = mapped_[one_col].unique().tolist()
            errors += (
                f"- {many_id} maps to {', '.join(map(str, error_ids))}"
                f" from {start_time_} to {end_time_}\n"
            )

        raise ValueError(
            f"{many_id_type.capitalize()} ID maps to multiple "
            f"{one_id_type} IDs at single point in time:\n{errors}"
        )


# TODO: rename to map_data?
def map_ids(
        data: pd.DataFrame,
        mappings: pd.DataFrame,
        on: str,
        validate: Optional[Literal[
            "many_to_one", "one_to_many", "many_to_many"]] = None,
        dropna: bool = False,
) -> pd.DataFrame:
    """
    Maps identifiers in data to an external ID. At each point in time, each internal
    ID must map to at most one external ID.

    Parameters
    ----------
    data
        Must have time column.
    mappings
        Must have start_time and end_time columns, as well as one for the internal IDs
        and one for the external IDs.
    on
        Column to map. Must exist in both data and mappings.
    validate
        May be "one_to_many", "many_to_one" or "many_to_many".
    dropna
        Whether to drop unampped rows.

    Returns
    -------
    Mapped data.
    """
    # TODO: check data doesn't have duplicates on time and on columns?
    if len(mappings.columns) != 4 or not all(
            x in mappings.columns for x in ["start_time", "end_time", on]):
        raise ValueError("Error mapping IDs; mappings must have start and end time"
                         " columns, as well as one for the internal IDs and one for"
                         " the external IDs")

    if validate is not None:
        validate_mappings(mappings, on, relationship=validate)

    index_cols = ["time", on]
    mapped = pd.merge(data[index_cols], mappings, on=on, how="inner")
    mapped = mapped[
        ((mapped["time"] >= mapped["start_time"]) | mapped["start_time"].isnull()) &
        ((mapped["time"] < mapped["end_time"]) | mapped["end_time"].isnull())
        ]
    mapped = mapped.drop(columns=["start_time", "end_time"])
    # below guards against duplicate mapping information
    mapped = mapped.loc[~mapped.duplicated(keep="first")]
    how: Literal["inner", "left"] = "inner" if dropna else "left"
    return pd.merge(data, mapped, how=how, on=index_cols)


def map_ids_over_time(ids: Collection[str], times: pd.DatetimeIndex,
                      mappings: pd.DataFrame, on: str) -> pd.DataFrame:
    external_id_col = mappings.columns.difference(["start_time", "end_time", on])[0]

    res = []
    for id_ in ids:
        mappings_ = mappings.loc[mappings[on] == id_]
        mapped = map_ids(pd.DataFrame({"time": times, on: id_}), mappings_, on)
        res.append(mapped.set_index("time")[external_id_col].rename(id_))
    return pd.concat(res, axis=1).reindex(columns=ids)


def log_to_period_mappings(mappings: pd.Series) -> pd.DataFrame:
    """
    Converts mappings from log to period format.

    Parameters
    ----------
    mappings
        Log-style mappings. Must have multindex where the first level gives time
        and the second gives internal ID. The name of the series should be name of
        external ID. The first level must be named "time".

    Returns
    -------
    Period-style mappings.
    """
    mappings = mappings.copy()
    internal_id = mappings.index.names[1]
    external_id = mappings.name
    if internal_id is None:
        internal_id = "internal_id"
        mappings.index = mappings.index.set_names(internal_id, level=1)
    if external_id is None:
        external_id = "external_id"
        mappings.name = external_id

    if mappings.empty:
        return empty_df(columns=[internal_id, external_id, "start_time", "end_time"])

    end_times = mappings.groupby(level=1).apply(
        lambda x: x.index.get_level_values(0).to_series().shift(-1))
    end_times = end_times.swaplevel().sort_index()

    mappings = pd.merge(mappings, end_times.rename("end_time"), left_index=True,
                        right_index=True).reset_index()
    mappings = mappings.rename(columns={"time": "start_time"})
    return mappings[[internal_id, external_id, "start_time", "end_time"]]


def _per_entity_intervals(left: pd.DataFrame, right: pd.DataFrame, key_cols: list) -> pd.DataFrame:
    """Build atomic sub-intervals per entity (key_cols group) from both DataFrames' timestamps."""
    def times(df):
        s = df[key_cols + ["start_time"]].rename(columns={"start_time": "_t"})
        e = df[key_cols + ["end_time"]].rename(columns={"end_time": "_t"})
        return pd.concat([s, e], ignore_index=True)

    t = pd.concat([times(left), times(right)]).drop_duplicates().sort_values(key_cols + ["_t"])
    t["_t_end"] = t.groupby(key_cols)["_t"].shift(-1)
    return (
        t[t["_t_end"].notna()]
        .rename(columns={"_t": "start_time", "_t_end": "end_time"})
        [key_cols + ["start_time", "end_time"]]
        .reset_index(drop=True)
    )


def _expand(df: pd.DataFrame, intervals: pd.DataFrame, key_cols: list) -> pd.DataFrame:
    """Expand df rows onto atomic intervals by joining on key_cols and filtering by time containment."""
    id_cols = [c for c in df.columns if c not in ("start_time", "end_time")]
    df_r = df.rename(columns={"start_time": "_s", "end_time": "_e"})
    merged = pd.merge(df_r, intervals, on=key_cols) if key_cols else df_r.merge(intervals, how="cross")
    mask = (merged["start_time"] >= merged["_s"]) & (merged["end_time"] <= merged["_e"])
    return merged.loc[mask, id_cols + ["start_time", "end_time"]].drop_duplicates().reset_index(drop=True)


def merge_mappings(*args: pd.DataFrame) -> pd.DataFrame:
    """
    Merges multiple mapping dataframes into a single mapping dataframe.

    Each input mapping has columns: start_time, end_time, and two identifier
    columns. The output has columns: start_time, end_time, and all identifier
    columns from every input, with each row giving the correct combined mapping
    at each point in time. Time intervals where only some mappings apply are
    included, with NaN for the missing identifier columns. Null start_time is
    treated as beginning of time; null end_time as end of time.

    Parameters
    ----------
    *args
        Mapping dataframes, each with columns start_time, end_time, and two
        identifier columns. Mappings that share an identifier column are joined
        on it; otherwise a cross product is produced at each time point.

    Returns
    -------
    Merged mapping dataframe.
    """
    if not args:
        return pd.DataFrame(columns=["start_time", "end_time"])
    if len(args) == 1:
        return args[0].copy()

    is_numeric = all(is_numeric_dtype(df["start_time"]) for df in args)
    if is_numeric:
        start_sentinel, end_sentinel = -np.inf, np.inf
    else:
        start_sentinel, end_sentinel = pd.Timestamp.min, pd.Timestamp.max

    filled = []
    for df in args:
        df = df.copy()
        if is_numeric:
            df["start_time"] = df["start_time"].fillna(start_sentinel)
            df["end_time"] = df["end_time"].fillna(end_sentinel)
        else:
            df["start_time"] = pd.to_datetime(df["start_time"]).astype("datetime64[ns]").fillna(start_sentinel)
            df["end_time"] = pd.to_datetime(df["end_time"]).astype("datetime64[ns]").fillna(end_sentinel)
        filled.append(df)

    result = filled[0]
    for df in filled[1:]:
        shared_id_cols = [
            c for c in result.columns
            if c in df.columns and c not in ("start_time", "end_time")
        ]
        if shared_id_cols:
            intervals = _per_entity_intervals(result, df, shared_id_cols)
        else:
            all_t = np.unique(np.concatenate([
                result[c].values for c in ("start_time", "end_time")] +
                [df[c].values for c in ("start_time", "end_time")]
            ))
            intervals = pd.DataFrame({"start_time": all_t[:-1], "end_time": all_t[1:]})

        left_exp = _expand(result, intervals, shared_id_cols)
        right_exp = _expand(df, intervals, shared_id_cols)
        result = pd.merge(left_exp, right_exp, on=shared_id_cols + ["start_time", "end_time"], how="outer")

    id_cols = [c for c in result.columns if c not in ("start_time", "end_time")]
    result = (
        result.drop_duplicates()
        .sort_values(id_cols + ["start_time"])
        .reset_index(drop=True)
    )

    id_changed = pd.DataFrame({
        col: (result[col] != result[col].shift()) &
             ~(result[col].isnull() & result[col].shift().isnull())
        for col in id_cols
    }).any(axis=1)
    gap = result["start_time"] != result["end_time"].shift()
    group_id = (gap | id_changed).cumsum()

    result = (
        result.groupby(group_id, sort=False)
        .agg({**{col: "first" for col in id_cols}, "start_time": "first", "end_time": "last"})
        .reset_index(drop=True)
    )

    result = result.sort_values("start_time").reset_index(drop=True)
    result.loc[result["start_time"] == start_sentinel, "start_time"] = None
    result.loc[result["end_time"] == end_sentinel, "end_time"] = None

    return result[["start_time", "end_time"] + id_cols]


def compact_mappings(mappings: pd.DataFrame) -> pd.DataFrame:
    """
    Merges overlapping and adjacent intervals in a mapping dataframe, producing
    the fewest rows possible while preserving all information.

    Parameters
    ----------
    mappings
        Mapping dataframe with columns start_time, end_time, and identifier
        columns. Null start_time is treated as beginning of time; null end_time
        as end of time.

    Returns
    -------
    Compacted mapping dataframe.
    """
    if mappings.empty:
        return mappings.copy()

    id_cols = [c for c in mappings.columns if c not in ("start_time", "end_time")]

    if is_datetime64_any_dtype(mappings["start_time"]):
        start_sentinel, end_sentinel = pd.Timestamp.min, pd.Timestamp.max
    else:
        start_sentinel, end_sentinel = -np.inf, np.inf

    df = mappings.copy()
    df["start_time"] = df["start_time"].fillna(start_sentinel)
    df["end_time"] = df["end_time"].fillna(end_sentinel)
    df = df.sort_values(id_cols + ["start_time"]).reset_index(drop=True)

    # Detect boundaries between different id combinations (NaN-safe).
    if id_cols:
        id_changed = pd.DataFrame({
            col: (df[col] != df[col].shift()) &
                 ~(df[col].isnull() & df[col].shift().isnull())
            for col in id_cols
        }).any(axis=1)
    else:
        id_changed = pd.Series(False, index=df.index)

    # Within each id group, compute the running max of end_time seen so far.
    # A new interval starts where start_time exceeds that running max (a true gap).
    id_group = id_changed.cumsum()
    prev_end_max = df.groupby(id_group)["end_time"].transform(
        lambda x: x.cummax().shift()
    )
    new_interval = id_changed | (df["start_time"] > prev_end_max)
    interval_group = new_interval.cumsum()

    result = (
        df.groupby(interval_group, sort=False)
        .agg({**{col: "first" for col in id_cols}, "start_time": "min", "end_time": "max"})
        .reset_index(drop=True)
    )

    result = result.sort_values("start_time").reset_index(drop=True)
    result.loc[result["start_time"] == start_sentinel, "start_time"] = np.nan
    result.loc[result["end_time"] == end_sentinel, "end_time"] = np.nan

    return result[["start_time", "end_time"] + id_cols]
