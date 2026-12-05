import pytest

from backtest.engine import run_backtest
from dsl.rules import parse_idea
from research_engine.indicators import Bar
from research_engine.regimes import market_regimes
from validation.windows import run_period


@pytest.mark.parametrize(
    ("direction", "level", "regime"), [("Buy", 90, "Bear"), ("Short", 110, "Bull")]
)
def test_filter_blocks_only_new_entries_and_respects_window_history(
    direction: str,
    level: int,
    regime: str,
) -> None:
    bars = [Bar(price, price, price, price, 1) for price in [100] * 63 + [level] * 8]
    base = parse_idea(f"{direction} NIFTY when close == {level}; exit when close < 50")
    filtered = base.model_copy(update={"avoid_adverse_regime": True})
    assert market_regimes(bars)[64] == regime
    assert market_regimes(bars[:65]) == market_regimes(bars)[:65]
    assert run_backtest(base, bars).trades[0].entry_bar == 64
    assert not run_backtest(filtered, bars).trades
    assert not run_period(filtered, bars, 63, len(bars), 42).trades
    open_before_regime = filtered.model_copy(
        update={"entry_conditions": ("close > 80",)}
    )
    trade = run_backtest(open_before_regime, bars).trades[0]
    assert trade.entry_bar == 1 and trade.exit_bar == len(bars) - 1


@pytest.mark.parametrize("level", [95, 105])
def test_exact_threshold_is_sideways(level: int) -> None:
    bars = [Bar(price, price, price, price, 1) for price in [100] * 63 + [level, 100]]
    regimes = market_regimes(bars)
    assert regimes[63] == "Warm-up"
    assert regimes[64] == "Sideways"
