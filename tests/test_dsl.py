import pytest

from dsl.rules import Parameters, Strategy, parse_idea, validate


def test_idea_rejects_unicode_ticker_that_lowercases_to_ascii() -> None:
    with pytest.raises(ValueError, match="supported entry"):
        parse_idea("Buy KOTAKBANK.NS when close > 1; exit when close < 1")


def test_parse_documented_put_idea() -> None:
    strategy = parse_idea(
        "Buy NIFTY puts when: EMA50 < EMA200\nEMA200 falling\nFresh 120-day low"
    )
    assert strategy.asset == "NIFTY"
    assert strategy.strategy_type == "OPTIONS_PUT"
    assert strategy.entry_conditions == (
        "ema50 < ema200",
        "ema200_slope < 0",
        "close < rolling_low_120",
    )
    assert strategy.exit_conditions == ("ema50 > ema200",)
    assert validate(strategy).valid


@pytest.mark.parametrize(
    ("idea", "asset", "kind"),
    [
        (
            "Short RELIANCE.NS when close < SMA20; exit when close > SMA20",
            "RELIANCE.NS",
            "SHORT_EQUITY",
        ),
        (
            "Buy NIFTY calls when close > Donchian_upper_20; exit when RSI > 70",
            "NIFTY",
            "OPTIONS_CALL",
        ),
        (
            "Buy NIFTY when ATR14 > 1 AND volume > 100; exit when close < EMA50",
            "NIFTY",
            "LONG_EQUITY",
        ),
        ("EMA50 > EMA200", "NIFTY", "LONG_EQUITY"),
    ],
)
def test_supported_intents(idea: str, asset: str, kind: str) -> None:
    strategy = parse_idea(idea)
    assert (strategy.asset, strategy.strategy_type) == (asset, kind)
    assert validate(strategy).valid


@pytest.mark.parametrize(
    ("idea", "operator"), [("EMA9 > EMA25", "<"), (" ema9<ema25 ", ">")]
)
def test_ema_shorthand_uses_opposite_exit(idea: str, operator: str) -> None:
    strategy = parse_idea(idea)
    assert strategy.asset == "NIFTY"
    assert strategy.exit_conditions == (f"ema9 {operator} ema25",)
    assert validate(strategy).valid


@pytest.mark.parametrize(
    ("entries", "exits", "reason"),
    [
        (("RSI > 70", "RSI < 30"), ("RSI < 50",), "contradictory"),
        (("RSI > 70", "RSI14 < 30"), ("RSI < 50",), "contradictory"),
        (("EMA50 > EMA200", "EMA200 > EMA50"), ("RSI < 50",), "contradictory"),
        (
            ("close < EMA20", "EMA20 <= EMA50", "EMA50 <= close"),
            ("close < 50",),
            "contradictory",
        ),
        (("close <= EMA20", "EMA20 <= EMA50", "EMA50 <= close"), ("close < 50",), ""),
        (
            ("close < EMA20", "EMA20 <= 30", "close >= 50"),
            ("close < 50",),
            "contradictory",
        ),
        (("RSI >= 50", "RSI <= 50"), ("RSI < 50",), ""),
        (("close > EMA-5",), ("close > ema20",), "window"),
        (("close > nope",), ("close > ema20",), "unknown"),
        (("close > sma20_slope",), ("close > ema20",), "unknown"),
        (("close > 2 or close < 1",), ("close > ema20",), "supported"),
        (("2 > 3",), ("close > ema20",), "contradictory"),
        (("2 < 3",), ("close > ema20",), ""),
        (("close > close",), ("close > ema20",), "contradictory"),
        (("3 <= close", "close < 2"), ("close > ema20",), "contradictory"),
        ((), ("close > ema20",), "entry"),
        (("close > 2",), (), "exit"),
        (("close > 2",), ("close < 2", "close > 3"), "contradictory"),
    ],
)
def test_validation_explains_rejection(
    entries: tuple[str, ...], exits: tuple[str, ...], reason: str
) -> None:
    outcome = validate(Strategy(entry_conditions=entries, exit_conditions=exits))
    assert outcome.valid == (not reason)
    assert reason in outcome.reason


def test_parser_rejects_unsupported_input() -> None:
    with pytest.raises(ValueError, match="supported"):
        parse_idea("take a guess and double it")
    with pytest.raises(ValueError, match="exit"):
        parse_idea("Buy NIFTY when close > 1")
    with pytest.raises(ValueError, match="long options"):
        parse_idea("Short NIFTY puts when close > 1; exit when close < 1")


def test_validation_rejects_impossible_combined_cost() -> None:
    strategy = Strategy(parameters=Parameters(costs_bps=6000, slippage_bps=5000))
    assert "costs" in validate(strategy).reason
