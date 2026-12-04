from typing import Union, Tuple

import numpy as np
import pandas as pd
from pytrade.utils.collections import is_iterable_of
from pytrade.utils.pandas import pandas_to_numpy
from pytrade.utils.pandas import stack


def _numpy_compute_factor_exposure(portfolio_weights: np.ndarray,
                                   loadings: np.ndarray) -> np.ndarray:
    """
    Computes portfolio factor exposures: x_P = X^T · h (eq 3A.8).

    Parameters
    ----------
    portfolio_weights : (T, M, N) or (T, N)
        Portfolio weights.
    loadings : (T, K, N)
        Factor loadings.

    Returns
    -------
    out : (T, M, K) or (T, K)
        Portfolio factor exposures.
    """
    squeeze = False
    if portfolio_weights.ndim == 2:
        squeeze = True
        portfolio_weights = np.expand_dims(portfolio_weights, axis=1)

    f_exp = np.einsum("tkn,tmn->tmk", loadings, portfolio_weights)

    if squeeze:
        return f_exp.squeeze(axis=1)
    return f_exp


def _pandas_compute_factor_exposure(portfolio_weights: pd.DataFrame,
                                    loadings: pd.DataFrame) -> pd.DataFrame:
    factors = loadings.index.unique(1)
    f_exp = _numpy_compute_factor_exposure(
        pandas_to_numpy(portfolio_weights), pandas_to_numpy(loadings))
    return pd.DataFrame(np.vstack(f_exp), index=portfolio_weights.index,
                        columns=factors)


def compute_factor_exposure(portfolio_weights, loadings):
    array_like = [portfolio_weights]
    if is_iterable_of(array_like, pd.DataFrame):
        return _pandas_compute_factor_exposure(portfolio_weights, loadings)
    elif is_iterable_of(array_like, np.ndarray):
        return _numpy_compute_factor_exposure(portfolio_weights, loadings)
    raise ValueError("portfolio_weights must be a dataframe or numpy array")


def _numpy_mctr(portfolio_weights: np.ndarray,
                asset_cov: Union[np.ndarray, Tuple[
                    np.ndarray, np.ndarray, np.ndarray]]):
    """
    Computes marginal contribution to total risk (MCTR = ∂σ_P/∂h = Vh / σ_P).

    Parameters
    ----------
    portfolio_weights : (T, M, N) or (T, N)
        Portfolio weights.
    asset_cov : (T, N, N) or tuple of (loadings, factor_cov, specific_var)
        Either a full asset covariance matrix with shape (T, N, N), or a tuple of
        (loadings, factor_cov, specific_var). Loadings must have shape (T, K, N).
        Factor covariance must have shape (T, K, K) and specific var must have
        shape (T, N).

    Returns
    -------
    out : (T, M, N) or (T, N)
        Marginal contribution to total risk.
    """
    squeeze = False
    if portfolio_weights.ndim == 2:
        squeeze = True
        portfolio_weights = np.expand_dims(portfolio_weights, axis=1)

    if isinstance(asset_cov, np.ndarray):
        loadings = None
        factor_cov = asset_cov
        specific_var = None
        invalid_assets_mask = np.isnan(np.diagonal(factor_cov, axis1=1, axis2=2))
        factor_cov = np.nan_to_num(factor_cov)
    else:
        loadings, factor_cov, specific_var = asset_cov
        invalid_assets_mask = (np.isnan(specific_var) |
                               np.any(np.isnan(loadings), axis=1))
        loadings = np.nan_to_num(loadings)
        factor_cov = np.nan_to_num(factor_cov)
        specific_var = np.nan_to_num(specific_var)

    portfolio_weights = np.nan_to_num(portfolio_weights)
    weights_mask = np.abs(portfolio_weights) > 0
    invalid_port_mask = np.any(
        weights_mask & np.expand_dims(invalid_assets_mask, 1), axis=2)
    # MCTR is NaN if portfolio is invalid, or the asset itself is invalid
    invalid_mctr_mask = (
        np.expand_dims(invalid_port_mask, -1) |
        np.expand_dims(invalid_assets_mask, 1)
    )

    if loadings is not None:
        # factor exposure of each portfolio: (T, M, K)
        f_exp = np.einsum("tkn,tmn->tmk", loadings, portfolio_weights)
        # F * f_exp: (T, M, K)
        Ff = np.einsum("tpk,tmk->tmp", factor_cov, f_exp)
        # [X^T F X h]_n for each portfolio: (T, M, N)
        hV = np.einsum("tpn,tmp->tmn", loadings, Ff)
        # add specific contribution: delta_n * h_n
        hV += specific_var[:, np.newaxis, :] * portfolio_weights
    else:
        # hV[t,m,n] = sum_j w[t,m,j] * V[t,j,n]
        hV = np.einsum("tmj,tjn->tmn", portfolio_weights, factor_cov)

    portfolio_var = np.einsum("tmn,tmn->tm", portfolio_weights, hV)
    portfolio_vol = np.sqrt(portfolio_var)

    mctr = np.divide(hV, np.expand_dims(portfolio_vol, -1))
    mctr = np.where(invalid_mctr_mask, np.nan, mctr)

    if squeeze:
        return mctr.squeeze(axis=1)
    return mctr


def _pandas_mctr(portfolio_weights: pd.DataFrame,
                 asset_cov: Union[pd.DataFrame, Tuple[
                     pd.DataFrame, pd.DataFrame, pd.DataFrame]]):
    mctr = _numpy_mctr(pandas_to_numpy(portfolio_weights),
                       pandas_to_numpy(asset_cov))
    return pd.DataFrame(np.vstack(mctr), index=portfolio_weights.index,
                        columns=portfolio_weights.columns)


def mctr(portfolio_weights, asset_cov):
    array_like = [portfolio_weights]
    if is_iterable_of(array_like, pd.DataFrame):
        return _pandas_mctr(portfolio_weights, asset_cov)
    elif is_iterable_of(array_like, np.ndarray):
        return _numpy_mctr(portfolio_weights, asset_cov)
    raise ValueError("portfolio_weights must be a dataframe or numpy array")


def _numpy_mctr_risk_decomp(portfolio_weights: np.ndarray,
                            asset_cov: Union[np.ndarray, Tuple[
                                np.ndarray, np.ndarray, np.ndarray]]):
    """
    Computes risk decomposition using marginal contribution to risk.
    """
    _mctr = _numpy_mctr(portfolio_weights, asset_cov)
    return _mctr * portfolio_weights


def _pandas_mctr_risk_decomp(portfolio_weights: pd.DataFrame,
                             asset_cov: Union[pd.DataFrame, Tuple[
                                 pd.DataFrame, pd.DataFrame, pd.DataFrame]]):
    squeeze = False
    if portfolio_weights.index.nlevels == 1:
        squeeze = True
        portfolio_weights = stack([portfolio_weights])

    mctr_decomp = _numpy_mctr_risk_decomp(pandas_to_numpy(portfolio_weights),
                                          pandas_to_numpy(asset_cov))
    mctr_decomp = pd.DataFrame(np.vstack(mctr_decomp),
                               index=portfolio_weights.index,
                               columns=portfolio_weights.columns)

    if squeeze:
        mctr_decomp = mctr_decomp.xs(0, level=1)

    return mctr_decomp


def mctr_risk_decomp(portfolio_weights, asset_cov):
    array_like = [portfolio_weights]
    if is_iterable_of(array_like, pd.DataFrame):
        return _pandas_mctr_risk_decomp(portfolio_weights, asset_cov)
    elif is_iterable_of(array_like, np.ndarray):
        return _numpy_mctr_risk_decomp(portfolio_weights, asset_cov)
    raise ValueError("portfolio_weights must be a dataframe or numpy array")


def _numpy_fmctr(portfolio_weights: np.ndarray,
                 asset_cov: Tuple[np.ndarray, np.ndarray, np.ndarray]):
    """
    Computes factor marginal contribution to total risk.

    FMCTR_k = [F · x_P]_k / σ_P  (eq 3A.38)

    where x_P = X^T h is the portfolio's factor exposure vector. The risk
    decomposition satisfies: x_P^T · FMCTR = systematic_risk / σ_P, and
    x_P^T · FMCTR + h^T Δ h / σ_P = σ_P (Euler decomposition).

    Parameters
    ----------
    portfolio_weights : (T, M, N) or (T, N)
        Portfolio weights.
    asset_cov : tuple of (loadings, factor_cov, specific_var)
        Loadings must have shape (T, K, N). Factor covariance must have shape
        (T, K, K) and specific var must have shape (T, N).

    Returns
    -------
    out : (T, M, K) or (T, K)
        Factor marginal contribution to total risk.
    """
    squeeze = False
    if portfolio_weights.ndim == 2:
        squeeze = True
        portfolio_weights = np.expand_dims(portfolio_weights, axis=1)

    loadings, factor_cov, specific_var = asset_cov

    invalid_assets_mask = (np.isnan(specific_var) |
                           np.any(np.isnan(loadings), axis=1))
    invalid_factors_mask = np.isnan(np.diagonal(factor_cov, axis1=1, axis2=2))

    loadings = np.nan_to_num(loadings)
    factor_cov = np.nan_to_num(factor_cov)
    specific_var = np.nan_to_num(specific_var)
    portfolio_weights = np.nan_to_num(portfolio_weights)

    weights_mask = np.abs(portfolio_weights) > 0
    invalid_port_mask = np.any(
        weights_mask & np.expand_dims(invalid_assets_mask, 1), axis=2)
    # FMCTR_k is NaN if portfolio is invalid, or factor k has NaN variance
    invalid_fmctr_mask = (
        np.expand_dims(invalid_port_mask, -1) |
        np.expand_dims(invalid_factors_mask, 1)
    )

    # factor exposure x_P = X^T h: (T, M, K)
    f_exp = np.einsum("tkn,tmn->tmk", loadings, portfolio_weights)
    # F · x_P: (T, M, K)
    Ff = np.einsum("tkj,tmj->tmk", factor_cov, f_exp)

    # portfolio variance: x_P^T F x_P + h^T Δ h
    systematic_var = np.einsum("tmk,tmk->tm", f_exp, Ff)
    specific_contrib = np.einsum("tmn,tn,tmn->tm", portfolio_weights,
                                 specific_var, portfolio_weights)
    portfolio_vol = np.sqrt(systematic_var + specific_contrib)

    fmctr = np.divide(Ff, np.expand_dims(portfolio_vol, -1))
    fmctr = np.where(invalid_fmctr_mask, np.nan, fmctr)

    if squeeze:
        return fmctr.squeeze(axis=1)
    return fmctr


def _pandas_fmctr(portfolio_weights: pd.DataFrame,
                  asset_cov: Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]):
    factors = asset_cov[0].index.unique(1)
    fmctr = _numpy_fmctr(pandas_to_numpy(portfolio_weights),
                          pandas_to_numpy(asset_cov))
    return pd.DataFrame(np.vstack(fmctr), index=portfolio_weights.index,
                        columns=factors)


def fmctr(portfolio_weights, asset_cov):
    if not isinstance(asset_cov, tuple):
        raise ValueError(
            "fmctr requires a factor model: asset_cov must be a "
            "(loadings, factor_cov, specific_var) tuple")
    array_like = [portfolio_weights]
    if is_iterable_of(array_like, pd.DataFrame):
        return _pandas_fmctr(portfolio_weights, asset_cov)
    elif is_iterable_of(array_like, np.ndarray):
        return _numpy_fmctr(portfolio_weights, asset_cov)
    raise ValueError("portfolio_weights must be a dataframe or numpy array")


def _numpy_fmctr_risk_decomp(portfolio_weights: np.ndarray,
                              asset_cov: Tuple[np.ndarray, np.ndarray, np.ndarray]):
    """
    Computes factor risk decomposition: x_P[k] * FMCTR[k] for each factor k.

    The sum over factors gives the systematic risk contribution to σ_P.
    The remaining specific contribution is h^T Δ h / σ_P.
    """
    squeeze = False
    if portfolio_weights.ndim == 2:
        squeeze = True
        portfolio_weights = np.expand_dims(portfolio_weights, axis=1)

    loadings = np.nan_to_num(asset_cov[0])
    f_exp = np.einsum("tkn,tmn->tmk", loadings, np.nan_to_num(portfolio_weights))
    fmctr_vals = _numpy_fmctr(portfolio_weights, asset_cov)

    result = fmctr_vals * f_exp

    if squeeze:
        return result.squeeze(axis=1)
    return result


def _pandas_fmctr_risk_decomp(portfolio_weights: pd.DataFrame,
                               asset_cov: Tuple[pd.DataFrame, pd.DataFrame,
                                                pd.DataFrame]):
    factors = asset_cov[0].index.unique(1)
    decomp = _numpy_fmctr_risk_decomp(pandas_to_numpy(portfolio_weights),
                                       pandas_to_numpy(asset_cov))
    return pd.DataFrame(np.vstack(decomp), index=portfolio_weights.index,
                        columns=factors)


def fmctr_risk_decomp(portfolio_weights, asset_cov):
    if not isinstance(asset_cov, tuple):
        raise ValueError(
            "fmctr_risk_decomp requires a factor model: asset_cov must be a "
            "(loadings, factor_cov, specific_var) tuple")
    array_like = [portfolio_weights]
    if is_iterable_of(array_like, pd.DataFrame):
        return _pandas_fmctr_risk_decomp(portfolio_weights, asset_cov)
    elif is_iterable_of(array_like, np.ndarray):
        return _numpy_fmctr_risk_decomp(portfolio_weights, asset_cov)
    raise ValueError("portfolio_weights must be a dataframe or numpy array")


def compute_risk_exposure():
    pass