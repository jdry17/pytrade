import re
from datetime import datetime
from typing import List, Optional

import numpy as np
import pandas as pd


def _assign_expiries(timestamps: pd.DatetimeIndex,
                     expiries: list[datetime]) -> pd.DataFrame:
    """For each timestamp, find the near (next upcoming) and far (one after) expiry."""
    exp_arr = np.array(expiries, dtype="datetime64[ns]")
    ts_arr = timestamps.values
    idx = np.searchsorted(exp_arr, ts_arr, side="right")
    n = len(exp_arr)
    near_exp = pd.array([expiries[i] if i < n else pd.NaT for i in idx],
                        dtype="datetime64[ns]")
    far_exp = pd.array([expiries[i + 1] if i + 1 < n else pd.NaT for i in idx],
                       dtype="datetime64[ns]")
    near_dte = (pd.to_datetime(near_exp) - timestamps).total_seconds() / 86400
    far_dte = (pd.to_datetime(far_exp) - timestamps).total_seconds() / 86400
    return pd.DataFrame({
        "near_expiry": near_exp,
        "far_expiry": far_exp,
        "near_dte": near_dte,
        "far_dte": far_dte,
    }, index=timestamps)


def _parse_delivery_date(symbol: str) -> datetime:
    """Extract delivery date from a symbol like BTCUSDT_250328."""
    m = re.search(r"_(\d{6})$", symbol)
    if not m:
        raise ValueError(f"Cannot parse delivery date from symbol: {symbol}")
    return datetime.strptime(m.group(1), "%y%m%d")


def compute_annualized_basis(quarterly_klines: dict[str, pd.DataFrame],
                             spot: pd.DataFrame) -> tuple[pd.DataFrame, list[datetime]]:
    """Compute annualized basis for each quarterly contract relative to spot.

    Parameters
    ----------
    quarterly_klines
        Dict mapping symbol name (e.g. "BTCUSDT_250328") to a klines DataFrame
        with a ``close`` column and a datetime index.
    spot
        Spot/perpetual klines DataFrame with a ``close`` column and datetime index.

    Returns
    -------
    tuple[pd.DataFrame, list[datetime]]
        - Stacked DataFrame with columns: ``delivery_date``, ``annualized_basis``,
          indexed by the kline timestamps.
        - Sorted list of unique delivery datetimes.
    """
    frames = []
    delivery_dates = []

    for symbol, klines in quarterly_klines.items():
        delivery_date = _parse_delivery_date(symbol)
        delivery_dates.append(delivery_date)

        # Align futures close with spot close on their shared index
        aligned = klines[["close"]].join(spot[["close"]], how="inner",
                                         lsuffix="_fut", rsuffix="_spot")
        if aligned.empty:
            continue

        dte = (delivery_date - aligned.index).total_seconds() / 86400
        dte = dte.where(dte > 0, np.nan)

        basis = (aligned["close_fut"] / aligned["close_spot"] - 1) * (365 / dte)

        frame = pd.DataFrame({
            "delivery_date": delivery_date,
            "annualized_basis": basis,
        }, index=aligned.index)
        frames.append(frame)

    if not frames:
        return pd.DataFrame(columns=["delivery_date", "annualized_basis"]), []

    result = pd.concat(frames, axis=0).sort_index()
    expiries = sorted(set(delivery_dates))
    return result, expiries


def constant_maturity_basis(basis_df: pd.DataFrame,
                            expiries: list[datetime],
                            target_days: int = 90) -> pd.DataFrame:
    """Compute constant-maturity futures basis by DTE-weighted interpolation.

    Parameters
    ----------
    basis_df
        Stacked DataFrame from ``compute_annualized_basis()`` with columns
        ``delivery_date`` and ``annualized_basis``, indexed by timestamp.
    expiries
        Sorted list of delivery datetimes.
    target_days
        Target constant maturity in calendar days (default 90).

    Returns
    -------
    pd.DataFrame
        Columns: ``basisRate``, ``near_dte``, ``far_dte``, ``weight_near``, ``weight_far``.
    """
    # Pivot so each delivery_date becomes its own column of annualized_basis
    pivoted = basis_df.pivot_table(index=basis_df.index, columns="delivery_date",
                                   values="annualized_basis", aggfunc="first")

    timestamps = pivoted.index
    exp_df = _assign_expiries(timestamps, expiries)

    records = []
    for ts in timestamps:
        near_exp = exp_df.loc[ts, "near_expiry"]
        far_exp = exp_df.loc[ts, "far_expiry"]
        near_dte = exp_df.loc[ts, "near_dte"]
        far_dte = exp_df.loc[ts, "far_dte"]

        near_val = pivoted.loc[ts, near_exp] if (pd.notna(near_exp) and near_exp in pivoted.columns) else np.nan
        far_val = pivoted.loc[ts, far_exp] if (pd.notna(far_exp) and far_exp in pivoted.columns) else np.nan

        if pd.notna(near_val) and pd.notna(far_val) and far_dte != near_dte:
            w_near = (far_dte - target_days) / (far_dte - near_dte)
            w_far = 1.0 - w_near
            cm = w_near * near_val + w_far * far_val
        elif pd.notna(near_val):
            w_near = 1.0
            w_far = 0.0
            cm = near_val
        else:
            w_near = np.nan
            w_far = np.nan
            cm = np.nan

        records.append({
            "basisRate": cm,
            "near_dte": near_dte,
            "far_dte": far_dte,
            "weight_near": w_near,
            "weight_far": w_far,
        })

    result = pd.DataFrame(records, index=timestamps)
    result.index.name = "time"
    return result
