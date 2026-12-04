import pytest
import numpy as np
from pytrade.risk.models.factor.returns import \
    _numpy_fit_single_period_factor_return_model, _numpy_fit_factor_return_model


@pytest.mark.parametrize(
    ["returns", "loadings", "weights", "min_nonzero_loadings",
     "factor_returns", "specific_returns", "pvalues"],
    [
        # pytest.param(
        #     np.array([0.02, 0.09, 0.04, 0.02, -0.03, 0.06]),
        #     np.array([
        #         [1, 1, 1, 1, 1, 1],
        #         [-0.5, 0.5, 0.2, -0.2, 0.4, -0.4],
        #         [0.5, 0.5, -0.2, -0.2, -0.4, -0.4]
        #     ]),
        #     None,
        #     1,
        #     np.array([0.03473881, 0.00333333, 0.04216418]),
        #     np.array([-0.03415423, 0.03251244, 0.01302736, -0.0056393, -0.04920647,
        #               0.0434602]),
        #     np.array([0.17152351, 0.95098748, 0.4620562]),
        #     id="six_assets"
        # ),
        # pytest.param(
        #     np.array([0.02, 0.09, np.nan, 0.04, 0.02, -0.03, 0.06]),
        #     np.array([
        #         [1, 1, 1, 1, 1, 1, 1],
        #         [-0.5, 0.5, 0.5, 0.2, -0.2, 0.4, -0.4],
        #         [0.5, 0.5, 0.5, -0.2, -0.2, -0.4, -0.4]
        #     ]),
        #     None,
        #     1,
        #     np.array([0.03473881, 0.00333333, 0.04216418]),
        #     np.array([-0.03415423, 0.03251244, np.nan,
        #               0.01302736, -0.0056393, -0.04920647, 0.0434602]),
        #     np.array([0.17152351, 0.95098748, 0.4620562]),
        #     id="seven_assets_invalid_asset"
        # ),
        pytest.param(
            np.array([0.02, 0.09, 0.04, 0.02, -0.03, 0.06]),
            np.array([
                [1, 1, 1, 1, 1, 1],
                [-0.5, 0.5, 0.2, -0.2, 0.4, -0.4],
                [0.5, 0.5, -0.2, -0.2, -0.4, -0.4],
                [np.nan, -3, np.nan, np.nan, np.nan, 3],
            ]),
            None,
            3,
            np.array([np.nan, np.nan, np.nan, np.nan]),
            np.array([np.nan, np.nan,
                      np.nan, np.nan, np.nan, np.nan]),
            np.array([np.nan, np.nan, np.nan, np.nan]),
            id="six_assets_invalid_factor"
        )
    ]
)
def test__numpy_fit_single_period_factor_return_model(
        returns, loadings, weights, min_nonzero_loadings,
        factor_returns, specific_returns, pvalues
):
    model = _numpy_fit_single_period_factor_return_model(
        returns=returns, loadings=loadings, weights=weights,
        min_nonzero_loadings=min_nonzero_loadings,
    )
    np.testing.assert_allclose(model.factor_returns, factor_returns,
                               atol=1e-3, rtol=0)
    np.testing.assert_allclose(model.specific_returns, specific_returns,
                               atol=1e-3, rtol=0)
    np.testing.assert_allclose(model.pvalues, pvalues, atol=1e-3, rtol=0)


@pytest.mark.parametrize(
    ["returns", "loadings", "weights", "min_nonzero_loadings",
     "factor_returns", "specific_returns", "pvalues"],
    [
        pytest.param(
            np.array([
                [np.nan, np.nan, np.nan, np.nan, np.nan, np.nan],
                [0.02, 0.09, 0.04, 0.02, -0.03, 0.06]
            ]),
            np.concatenate((np.array([[
                [1, 1, 1, 1, 1, 1],
                [-0.5, 0.5, 0.2, -0.2, 0.4, -0.4],
                [0.5, 0.5, -0.2, -0.2, -0.4, -0.4]
            ]]), np.full((1, 3, 6), np.nan))),
            None,
            1,
            np.array([[np.nan, np.nan, np.nan],
                      [0.03473881, 0.00333333, 0.04216418]]),
            np.array([[np.nan, np.nan, np.nan, np.nan, np.nan, np.nan],
                      [-0.03415423, 0.03251244, 0.01302736, -0.0056393, -0.04920647,
                       0.0434602]]),
            np.array([[np.nan, np.nan, np.nan],
                      [0.17152351, 0.95098748, 0.4620562]]),
        )
    ]
)
def test__numpy_fit_factor_return_model(
        returns, loadings, weights, min_nonzero_loadings,
        factor_returns, specific_returns, pvalues
):
    model = _numpy_fit_factor_return_model(
        returns=returns, loadings=loadings, weights=weights,
        min_nonzero_loadings=min_nonzero_loadings,
    )
    np.testing.assert_allclose(model.factor_returns, factor_returns,
                               atol=1e-3, rtol=0)
    np.testing.assert_allclose(model.specific_returns, specific_returns,
                               atol=1e-3, rtol=0)
    np.testing.assert_allclose(model.pvalues, pvalues, atol=1e-3, rtol=0)
