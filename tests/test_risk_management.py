"""Risk configuration compatibility and validation."""

from json import loads
from pathlib import Path

import pytest
from pydantic import ValidationError

from backtest.engine import Result, execute
from dsl.rules import Strategy
from research_engine.indicators import Bar


def test_old_strategy_loads_without_management() -> None:
    assert Strategy.model_validate_json("{}").risk is None


@pytest.mark.parametrize(("volume", "expected"), [(237, 20), (0, 0)])
def test_entry_cap_uses_prior_volume_and_lot_rounding(
    volume: int, expected: int
) -> None:
    strategy = Strategy.model_validate(
        {
            "risk": {
                "sizing": {"kind": "quantity", "value": 100, "lot_size": 5},
                "execution": {"entry_volume_pct": 10},
            }
        }
    )
    bars = [Bar(100, 100, 100, 100, volume), Bar(100, 100, 100, 100, 50_000)]
    result = execute(bars, [(True, False), (False, False)], strategy, 42)
    assert (
        sum(fill.quantity for trade in result.trades for fill in trade.fills)
        == expected
    )
    assert "volume cap" in result.risk_notes[-1]


@pytest.mark.parametrize(
    "risk",
    [
        {"version": 2},
        {"stop": {"kind": "percent", "value": 0}},
        {"targets": [{"kind": "r", "value": 2}]},
        {"sizing": {"kind": "risk", "value": 1}},
        {
            "targets": [
                {"kind": "points", "value": 5, "fraction_pct": 60},
                {"kind": "points", "value": 10, "fraction_pct": 60},
            ]
        },
    ],
)
def test_invalid_risk_is_rejected(risk: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Strategy.model_validate({"risk": risk})


@pytest.mark.parametrize(("kind", "gap"), [("LONG_EQUITY", 90), ("SHORT_EQUITY", 110)])
def test_gap_uses_open(kind: str, gap: int) -> None:
    bars = [Bar(100, 100, 100, 100, 1)] * 2 + [Bar(gap, gap, gap, gap, 1)]
    strategy = Strategy.model_validate(
        {
            "strategy_type": kind,
            "risk": {
                "stop": {"kind": "points", "value": 5},
                "execution": {"slippage": 0, "transaction_pct": 0},
            },
        }
    )
    (trade,) = execute(
        bars, [(True, False), (False, False), (False, False)], strategy, 42
    ).trades
    assert trade.exit_reason == "stop loss"
    assert trade.exit_price == gap


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize(
    ("policy", "reason", "distance"),
    [
        ("stop", "stop loss", -5),
        ("target", "take profit", 4),
        ("nearest", "take profit", 4),
    ],
)
def test_both_touched(side: int, policy: str, reason: str, distance: int) -> None:
    result = _managed(
        side,
        [(100, 110, 90, 100)],
        {
            "stop": {"kind": "points", "value": 5},
            "targets": [{"kind": "points", "value": 4}],
        },
        ambiguity=policy,
    )
    (trade,) = result.trades
    assert (trade.exit_reason, trade.exit_price, result.ambiguous_bars) == (
        reason,
        100 + side * distance,
        1,
    )


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("kind", ["percent", "points", "atr", "swing", "price"])
def test_stop_types(side: int, kind: str) -> None:
    expected = 98 if side == 1 else 102
    value = {"percent": 2, "points": 2, "atr": 0.5, "swing": 1, "price": expected}[kind]
    result = _managed(
        side,
        [(100, 103, 97, 100)],
        {"stop": {"kind": kind, "value": value, "period": 2}},
    )
    (trade,) = result.trades
    assert (trade.exit_reason, trade.exit_price) == ("stop loss", expected)


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("kind", ["percent", "points", "atr", "r", "price"])
def test_target_types(side: int, kind: str) -> None:
    expected = 102 if side == 1 else 98
    value = {"percent": 2, "points": 2, "atr": 0.5, "r": 2, "price": expected}[kind]
    result = _managed(
        side,
        [(100, 103, 97, 100)],
        {
            "stop": {"kind": "points", "value": 1},
            "targets": [{"kind": kind, "value": value, "period": 2}],
        },
        ambiguity="target",
    )
    (trade,) = result.trades
    assert (trade.exit_reason, trade.exit_price) == ("take profit", expected)


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("kind", ["percent", "points", "atr", "ema", "sma", "step"])
def test_trail_is_causal_and_ratchets(side: int, kind: str) -> None:
    prices = (
        [(100, 110, 99, 108), (108, 109, 107, 107), (101, 102, 100, 101)]
        if side == 1
        else [(100, 101, 90, 92), (92, 93, 91, 93), (99, 100, 98, 99)]
    )
    result = _managed(
        side,
        prices,
        {
            "trail": {
                "kind": kind,
                "value": 4 if kind != "atr" else 0.5,
                "period": 2,
                "basis": "close",
                "step_trigger": 4,
            },
        },
    )
    (trade,) = result.trades
    assert trade.exit_reason == "trailing stop"
    assert trade.exit_bar > trade.entry_bar


@pytest.mark.parametrize("side", [1, -1])
def test_partial_exit_breakeven_and_risk_quantity(side: int) -> None:
    prices = (
        [(100, 106, 98, 104), (104, 105, 99, 102)]
        if side == 1
        else [(100, 102, 94, 96), (96, 101, 95, 98)]
    )
    result = _managed(
        side,
        prices,
        {
            "starting_capital": 10000,
            "sizing": {"kind": "risk", "value": 1},
            "stop": {"kind": "points", "value": 5},
            "targets": [{"kind": "r", "value": 1, "fraction_pct": 50}],
            "breakeven_after_first": True,
        },
    )
    (trade,) = result.trades
    assert [(fill.reason, fill.price, fill.quantity) for fill in trade.fills] == [
        ("take profit", 100 + 5 * side, 10),
        ("breakeven stop", 100, 10),
    ]
    assert trade.r_multiple == 0.5


def test_cooldown_and_kill_switch() -> None:
    prices = [
        (100, 101, 94, 95),
        (100, 100, 100, 100),
        (100, 100, 100, 100),
        (100, 100, 100, 100),
    ]
    cooled = _managed(
        1,
        prices,
        {"stop": {"kind": "points", "value": 5}, "reentry": "cooldown", "cooldown": 2},
        repeat=True,
    )
    assert [trade.entry_bar for trade in cooled.trades] == [2, 5]
    killed = _managed(1, prices, {"drawdown_pct": 4}, repeat=True)
    (trade,) = killed.trades
    assert (trade.exit_reason, trade.exit_price) == ("kill switch", 95)


def test_off_regression() -> None:
    bars = [
        Bar(100, 100, 100, 100, 1),
        Bar(100, 112, 99, 110, 1),
        Bar(120, 121, 119, 120, 1),
    ]
    flags = [(True, False), (False, True), (False, False)]
    expected = 120 * 0.999 / (100 * 1.001) - 1
    legacy = execute(bars, flags, Strategy(), 42)
    assert legacy == execute(bars, flags, Strategy(risk=None), 42)
    assert legacy.trades[0].net_return == pytest.approx(expected)


def _managed(
    side: int,
    prices: list[tuple[int, int, int, int]],
    config: dict[str, object],
    *,
    ambiguity: str = "stop",
    repeat: bool = False,
) -> Result:
    bars = [Bar(100, 102, 98, 100, 1)] * 2 + [Bar(*price, 1) for price in prices]
    strategy = Strategy.model_validate(
        {
            "strategy_type": "LONG_EQUITY" if side == 1 else "SHORT_EQUITY",
            "risk": {
                **config,
                "execution": {
                    "slippage": 0,
                    "transaction_pct": 0,
                    "ambiguity": ambiguity,
                },
            },
        }
    )
    return execute(
        bars,
        [(repeat or i == 1, False) if i else (False, False) for i in range(len(bars))],
        strategy,
        42,
    )


@pytest.mark.parametrize(
    ("opens", "settings", "entry", "exit_", "reason"),
    [
        (0, {"stop": {"kind": "points", "value": 100}}, 24653, 24553, "stop loss"),
        (
            1,
            {"targets": [{"kind": "points", "value": 200}]},
            24616.50,
            24980.75,
            "take profit",
        ),
        (3, {"max_hold": 1}, 24818.849609375, 24741, "time exit"),
    ],
)
def test_nifty_observed_fills(
    opens: int,
    settings: dict[str, object],
    entry: float,
    exit_: float,
    reason: str,
) -> None:
    fixture = Path("tests/fixtures/nifty_daily_indicator_sample.json")
    rows = loads(fixture.read_text(encoding="utf-8"))["rows"][:6]
    bars = [
        Bar(row["open"], row["high"], row["low"], row["close"], row["volume"])
        for row in rows
    ]
    strategy = Strategy.model_validate(
        {"risk": {**settings, "execution": {"slippage": 0, "transaction_pct": 0}}}
    )
    (trade,) = execute(
        bars, [(i == opens, False) for i in range(len(bars))], strategy, 42
    ).trades
    assert (trade.entry_price, trade.exit_price, trade.exit_reason) == (
        entry,
        exit_,
        reason,
    )


def test_same_close_ignores_earlier_session_extremes() -> None:
    bars = [Bar(100, 120, 80, 100, 1), Bar(101, 103, 99, 102, 1)]
    strategy = Strategy.model_validate(
        {
            "risk": {
                "stop": {"kind": "points", "value": 3},
                "max_hold": 1,
                "execution": {
                    "entry_fill": "same_bar_close",
                    "slippage": 0,
                    "transaction_pct": 0,
                },
            }
        }
    )
    (trade,) = execute(bars, [(True, False), (False, False)], strategy, 42).trades
    assert (trade.entry_bar, trade.exit_bar, trade.exit_price, trade.exit_reason) == (
        0,
        1,
        102,
        "time exit",
    )


def test_one_percent_stop_counts_type_and_distance() -> None:
    strategy = Strategy.model_validate(
        {"risk": {"stop": {"kind": "percent", "value": 1}}}
    )
    assert strategy.risk is not None
    assert strategy.risk.parameter_count() == 2
