import pytest

from backtest.engine import execute, prepare_execution
from backtest.options import OPTION_EXPIRY_SESSIONS, black_scholes, realized_volatility
from dsl.rules import Parameters, Strategy
from research_engine.indicators import Bar


def _bars(closes: list[float]) -> list[Bar]:
    return [Bar(price, price, price, price, 1) for price in closes]


def test_black_scholes_and_expiry() -> None:
    assert black_scholes(100, 100, 1, 0.2, 0.05, put=False) == pytest.approx(10.45058)
    assert black_scholes(100, 100, 1, 0.2, 0.05, put=True) == pytest.approx(5.57353)
    assert black_scholes(90, 100, 0, 0.2, 0.05, put=True) == 10
    assert black_scholes(90, 100, 0, 0.2, 0.05, put=False) == 0


def test_volatility_is_causal_and_uses_warmup_default() -> None:
    prices = [100.0, 101.0] * 14
    vol = realized_volatility(_bars(prices))
    assert vol[0] == 0.2
    assert vol[21] != 0.2
    assert realized_volatility(_bars(prices + [1000.0]))[:-1] == vol
    assert realized_volatility(_bars([100.0] * 25))[-1] == 0.05


def test_long_option_expires_with_bounded_premium_at_risk() -> None:
    bars = _bars([100.0] * (OPTION_EXPIRY_SESSIONS + 4))
    flags = [(True, False)] + [(False, False)] * (len(bars) - 1)
    result = execute(bars, flags, Strategy(strategy_type="OPTIONS_CALL"), 1)
    assert result.trades[0].exit_bar == 1 + OPTION_EXPIRY_SESSIONS
    assert result.trades[0].net_return == pytest.approx(-0.1)
    assert result.equity[-1] == pytest.approx(0.9)


def test_put_gains_from_price_drop_but_pays_friction() -> None:
    bars = _bars([100.0, 100.0, 90.0])
    flags = [(True, False), (False, True), (False, False)]
    strategy = Strategy(strategy_type="OPTIONS_PUT")
    free = strategy.model_copy(
        update={"parameters": Parameters(costs_bps=0, slippage_bps=0)}
    )
    free_result = execute(bars, flags, free, 1)
    paid_result = execute(bars, flags, strategy, 1)
    assert 1 < paid_result.equity[-1] < free_result.equity[-1]
    assert paid_result.trades[0].entry_bar == 1
    assert paid_result.trades[0].exit_bar == 2


def test_reused_market_preparation_keeps_option_paths_identical() -> None:
    bars = _bars([100.0 + (i % 4) for i in range(38)])
    strategy = Strategy(strategy_type="OPTIONS_PUT")
    prepared = prepare_execution(bars, strategy)
    for entry in (2, 7):
        flags = [(index == entry, index == entry + 4) for index in range(len(bars))]
        assert prepared.run(flags, 5) == execute(bars, flags, strategy, 5)
    with pytest.raises(ValueError, match="align"):
        prepared.run([], 5)
