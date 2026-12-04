from typing import Iterable

import numpy as np
import pandas as pd


def reindex_weights_to_returns(weights: pd.DataFrame,
                               returns: pd.DataFrame) -> pd.DataFrame:
    res = pd.DataFrame(np.nan, index=returns.index, columns=returns.columns)
    weights_ = None
    times = returns.index
    for time in times:
        if time in weights.index:
            weights_ = weights.loc[time]
            res.loc[time] = weights_
        elif weights_ is not None:
            weights_ = weights_ * (1 + returns.loc[time])
            res.loc[time] = weights_
    return res


def nan_weights_until_all_valid(weights: pd.DataFrame) -> pd.DataFrame:
    """
    You might want to use this function prior to analysing portfolios so you can
    compare portfolios across the same period of time.
    """
    weights = weights.copy(deep=False)
    first_valid_index = weights.abs().sum(1).gt(0).groupby(level=0).all().idxmax()
    weights.loc[weights.index.get_level_values(
        "time") < first_valid_index] = np.nan
    return weights


def random_weights(times: pd.DatetimeIndex, assets: Iterable[str], low: float = -1,
                   high: float = 1) -> pd.DataFrame:
    assets = list(assets)
    return pd.DataFrame(
        np.random.uniform(
            low, high, size=(len(times), len(assets))
        ),
        index=times,
        columns=assets,
    )

# def single_weights(i, times, assets):
#     weights = pd.DataFrame(0, index=times, columns=assets)
#     weights.iloc[:, i] = 1
#     weights[~valid_assets] = np.nan
#     return weights
