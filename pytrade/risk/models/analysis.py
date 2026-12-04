import logging
import operator
from dataclasses import dataclass
from functools import reduce
from typing import Tuple, Optional, Dict, Union

import numpy as np
import pandas as pd
from pytrade.portfolio import markowitz_opt
from pytrade.portfolio.analysis import compute_portfolio_returns
from pytrade.portfolio.construction import vol_scale
from pytrade.portfolio.opt import MarkowitzObj
from pytrade.portfolio.utils import nan_weights_until_all_valid, random_weights
from pytrade.risk.models.cov import get_valid_assets, \
    compute_portfolio_var
from pytrade.risk.models.factor.returns import FactorReturnModel, BarraModel
from pytrade.risk.models.full import compute_ew_sample_cov
from pytrade.signal.analysis import compute_xs_corr
from pytrade.utils.pandas import stack
from scipy import stats
from tqdm import tqdm

logger = logging.getLogger(__name__)


@dataclass
class BarraModelAnalytics:
    pvalues: pd.DataFrame
    vifs: pd.DataFrame
    loadings_corr: pd.DataFrame
    corr2: pd.Series
    factor_returns: pd.DataFrame
    specific_returns: pd.DataFrame
    sample_size: pd.Series
    min_var_portfolio_weights: pd.DataFrame
    min_var_portfolio_returns: pd.Series

    pvalue_cdf_probs: pd.Series
    vif_cdf_probs: pd.Series
    corr2_cdf_probs: pd.Series
    loadings_corr_quantiles: pd.Series
    target_vol_test: Optional[pd.DataFrame]
    realized_vol_test: Optional[pd.DataFrame]


def compute_realized_vol_test(models: Dict[str, BarraModel],
                              realized_cov: pd.DataFrame,
                              K: int = 5,
                              N: int = 1000,
                              seed: Optional[int] = None):
    """
    Parameters
    ----------
    models
    realized_cov
    K
        Number of assets to
    N
    seed
    """
    if seed is not None:
        np.random.seed(seed)

    times = realized_cov.index.unique(0)
    assets = realized_cov.columns

    valid_assets = []
    for k in models:
        valid_assets.append(get_valid_assets(models[k].asset_cov))
    valid_assets.append(get_valid_assets(realized_cov))
    valid_assets = reduce(operator.and_, valid_assets)

    def compute_weights() -> pd.DataFrame:
        weights = pd.DataFrame(0, index=times, columns=assets)
        weights.iloc[:, np.random.choice(len(assets), size=K, replace=False)] = 1
        weights[~valid_assets] = np.nan
        return weights.divide(weights.abs().sum(axis=1), axis=0)

    portfolio_weights = stack({
        i: compute_weights() for i in range(N)
    }, names=["portfolio"])

    ts_corr = {}
    xs_corr = {}
    realized_portfolio_var = compute_portfolio_var(
        portfolio_weights, realized_cov).unstack()
    for model in models:
        model_portfolio_var = compute_portfolio_var(
            portfolio_weights, models[model].asset_cov
        ).unstack().shift()
        ts_corr[model] = realized_portfolio_var.stack(
            future_stack=True).corr(model_portfolio_var.stack(future_stack=True))
        xs_corr[model] = realized_portfolio_var.corrwith(
            model_portfolio_var, axis=1).mean()
    ts_corr = pd.Series(ts_corr)
    xs_corr = pd.Series(xs_corr)
    return ts_corr, xs_corr


def compute_target_vol_test(
        models: Dict[str, BarraModel],
        asset_returns: pd.DataFrame,
        target_vol: float,
        N: int = 100,
        seed: Optional[int] = None,
        show_progress: bool = False,
) -> pd.Series:
    if seed is not None:
        np.random.seed(seed)

    times = asset_returns.index
    assets = asset_returns.columns

    portfolio_weights = stack({

        i: random_weights(times, assets, low=-1, high=1) for i in range(N)
    }, names=["portfolio"])

    scaled_weights = {}
    for k in tqdm(models, disable=not show_progress):
        m = models[k]
        asset_cov = (m.loadings, m.factor_cov, m.specific_var)
        scaled_weights[k] = vol_scale(
            portfolio_weights, asset_cov, target_vol=target_vol
        )

    scaled_weights = stack(scaled_weights, names=["model"])
    scaled_weights = nan_weights_until_all_valid(scaled_weights)
    returns = compute_portfolio_returns(scaled_weights, asset_returns=asset_returns)
    return returns.groupby(level="model").std()


def analyse_barra_model(
        model: Union[BarraModel, Dict[str, BarraModel]],
        asset_prices: pd.DataFrame,
        *,
        pvalue_cdf_values: Tuple[float] = (0.05, 0.1, 0.2),
        vif_cdf_values: Tuple[float] = (5, 10),
        corr2_cdf_values: Tuple[float] = (0.25, 0.5, 0.75),
        loadings_corr_quantile_levels: Tuple[float] = (0.25, 0.5, 0.75),
        realized_cov: Optional[pd.DataFrame] = None,
        compute_min_var_portfolios: bool = False,
        target_vol_test_N: Optional[int] = None,
        target_vol_test_seed: Optional[int] = 0,
        target_vol_test_vol: float = 0.1,
        ann_factor: int = 252,
        realized_vol_test_seed: Optional[int] = 0,
        realized_vol_test_K: int = 5,
        realized_vol_test_N: int = 1000,
) -> BarraModelAnalytics:
    """
    Analyses a Barra model.

    Parameters
    ----------
    model
    asset_prices
    pvalue_cdf_values
    vif_cdf_values
        The rule of thumb is that if VIF is less than 5 then multicollinearity
        isn't a problem.
    corr2_cdf_values
    loadings_corr_quantile_levels
    realized_cov
        Realized asset covariance.
    compute_min_var_portfolios
    ann_factor
    target_vol_test_N
    target_vol_test_seed
    target_vol_test_vol
    realized_vol_test_seed
    realized_vol_test_K
    realized_vol_test_N

    Returns
    -------
    BarraModelAnalytics
    """
    logger.info("Analysing Barra models")
    single = False
    models = model
    if isinstance(models, FactorReturnModel):
        models = {"model": models}

    asset_returns = asset_prices.pct_change(fill_method=None)

    pvalues = {}
    vifs = {}
    corr2 = {}
    factor_returns = {}
    specific_returns = {}
    pvalue_cdf_probs = {}
    vif_cdf_probs = {}
    corr2_cdf_probs = {}
    loadings_corr = {}
    loadings_corr_quantiles = {}
    sample_size = {}
    min_var_portfolio_weights = {}
    min_var_portfolio_returns = {}
    asset_cov = {}
    for k in models:
        model = models[k]
        asset_cov[k] = (model.loadings, model.factor_cov, model.specific_var)

        loadings_corr[k] = compute_xs_corr(model.loadings)
        loadings_corr_quantiles[k] = loadings_corr[k].stack().groupby(
            level=[1, 2]).quantile(loadings_corr_quantile_levels)

        pvalue_cdf_probs[k] = model.pvalues.apply(lambda x: pd.Series(
            stats.percentileofscore(x, score=pvalue_cdf_values,
                                    nan_policy="omit") / 100.0,
            index=pvalue_cdf_values), axis=0)
        vif_cdf_probs[k] = model.vifs.apply(lambda x: pd.Series(
            stats.percentileofscore(x, score=vif_cdf_values,
                                    nan_policy="omit") / 100.0,
            index=vif_cdf_values), axis=0)
        corr2_cdf_probs[k] = pd.Series(
            stats.percentileofscore(
                model.corr2, score=corr2_cdf_values,
                nan_policy="omit") / 100.0, index=corr2_cdf_values)
        pvalues[k] = model.pvalues
        vifs[k] = model.vifs
        corr2[k] = model.corr2
        sample_size[k] = model.sample_size
        factor_returns[k] = model.factor_returns
        specific_returns[k] = model.specific_returns

    if compute_min_var_portfolios:
        logger.info("Computing minimum variance portfolios")
        for k in models:
            min_var_portfolio_weights[k] = markowitz_opt(
                asset_cov[k],
                objective=MarkowitzObj.MIN_VARIANCE,
                asset_returns=asset_returns,
                min_leverage=1,
                long_only=True)
            # TODO: nan weights prior to first valid index
            min_var_portfolio_returns[k] = compute_portfolio_returns(
                min_var_portfolio_weights[k], asset_returns)

    realized_vol_test = None
    if realized_cov is not None:
        logger.info("Performing realized vol tests")
        realized_vol_test = compute_realized_vol_test(
            models, realized_cov=realized_cov, K=realized_vol_test_K,
            N=realized_vol_test_N, seed=realized_vol_test_seed
        )

    target_vol_test = None
    if target_vol_test_N is not None:
        logger.info("Performing target volatility tests")
        target_vol_test = compute_target_vol_test(
            models, asset_returns, target_vol_test_vol, N=target_vol_test_N,
            seed=target_vol_test_seed)

    def out_(x: Dict, o: int = 1):
        if not x:
            return None
        res = x["model"] if single else stack(x, names=["model"])
        if res.index.nlevels > 1:
            return res.swaplevel(-1, o)
        return res

    return BarraModelAnalytics(
        pvalues=out_(pvalues),
        vifs=out_(vifs),
        corr2=out_(corr2),
        factor_returns=out_(factor_returns),
        specific_returns=out_(specific_returns),
        min_var_portfolio_weights=out_(min_var_portfolio_weights),
        min_var_portfolio_returns=out_(min_var_portfolio_returns),
        pvalue_cdf_probs=out_(pvalue_cdf_probs, 0),
        vif_cdf_probs=out_(vif_cdf_probs, 0),
        corr2_cdf_probs=out_(corr2_cdf_probs, 0),
        loadings_corr=out_(loadings_corr),
        loadings_corr_quantiles=out_(loadings_corr_quantiles),
        sample_size=out_(sample_size),
        realized_vol_test=realized_vol_test,
        target_vol_test=target_vol_test
    )


def fit_ew_risk_model(loadings, factor_returns: pd.DataFrame,
                      specific_returns: pd.DataFrame,
                      cov_lambda: float = 0.94, min_periods: int = 90):
    alpha = 1 - cov_lambda
    factor_cov = compute_ew_sample_cov(factor_returns, alpha=alpha,
                                       min_periods=min_periods)
    specific_var = specific_returns.ewm(alpha=alpha, min_periods=min_periods).var()
    return loadings, factor_cov, specific_var
