import pytest

from backtest.engine import execute_reversals
from research_engine.indicators import Bar
from research_engine.swing import crossings, swing_setups


def test_swing_confirmation_and_interpolation() -> None:
    bars = [Bar(p, p, p, p, 1) for p in (10, 9, 8, 5, 7, 9)]
    assert swing_setups(bars, 1) == [0, 0, 0, 0, 1, 0]
    signals = crossings([1, 3, 1], [2, 2, 2], [0, 1, 0])
    assert signals == [(0, None), (1, 2.0), (0, None)]


def test_pending_setup_is_consumed_and_opposite_replaces_it() -> None:
    assert crossings([1, 1, 3, 1, 3], [2] * 5, [1, -1, 0, 0, 0]) == [
        (0, None),
        (0, None),
        (0, None),
        (-1, 2.0),
        (0, None),
    ]


def test_reversal_fills_next_open_and_charges_both_legs() -> None:
    bars = [Bar(p, p, p, p, 1) for p in (10, 20, 30, 15)]
    result = execute_reversals(bars, [1, -1, 0, 0])
    assert [(t.entry_bar, t.exit_bar) for t in result.trades] == [(1, 2), (2, 3)]
    assert result.equity[-1] == pytest.approx((30 * 0.999 / (20 * 1.001)) * 1.24925)
