import json
from pathlib import Path

import pytest

from backtest.engine import run_backtest
from codegen.signals import compile_strategy, missing_history, signals
from dsl.builder import compile_draft, import_text, schema
from dsl.registry import INDICATORS
from dsl.rules import parse_idea
from research_engine.indicators import Bar, indicator_columns, indicator_values

BASE = [
    Bar(close - 1, close + 2, close - 2, close, 100 + i)
    for i, close in enumerate(100 + i * 0.3 + (i % 7) * 0.5 for i in range(300))
]


def _tokens() -> list[str]:
    return [
        token.format(
            id=item.id, period=item.parameters[0].default if item.parameters else 1
        )
        for item in INDICATORS
        for token in item.lines.values()
    ]


def test_registry_lines_round_trip_and_cannot_see_future() -> None:
    tokens = _tokens()
    full = indicator_columns(tokens, BASE)
    prefix = indicator_columns(tokens, BASE[:270])
    assert len(tokens) == len(set(tokens))
    for token in tokens:
        assert full[token][:270] == pytest.approx(prefix[token], nan_ok=True), token
        result = compile_draft(
            import_text(f"Buy NIFTY when {token} == {token}; exit when close > open")
        )
        assert not result["errors"], (token, result)
        assert compile_draft(import_text(result["text"]))["text"] == result["text"]
    assert all(
        item.aliases and item.typical_use and item.warmup and item.explanation
        for item in INDICATORS
    )


def test_hand_calculated_prices_ranges_and_statistics() -> None:
    bars = [Bar(8, 12, 6, 9, 3), Bar(15, 18, 13, 17, 6), Bar(10, 13, 9, 11, 0)]
    expected = {"typical": 9, "median_price": 9, "weighted_close": 9, "turnover": 27}
    for token, value in expected.items():
        assert indicator_values(token, bars)[0] == value
    assert indicator_values("prior_high", bars) == [None, 12, 18]
    assert indicator_values("classic_pivot", bars)[1] == 9
    assert indicator_values("classic_r1", bars)[1] == 12
    assert indicator_values("fibonacci_s1", bars)[1] == pytest.approx(9 - 6 * 0.382)
    assert indicator_values("camarilla_r4", bars)[1] == pytest.approx(12.3)
    assert indicator_values("cpr_bc", bars)[1] == 9
    assert indicator_values("gap", bars)[1] == pytest.approx(100 * (15 / 9 - 1))
    assert indicator_values("tr", bars)[1] == 9
    assert indicator_values("roc_1", bars)[1] == pytest.approx(100 * (17 / 9 - 1))
    assert indicator_values("drawdown_3", bars)[2] == pytest.approx(100 * (11 / 17 - 1))
    assert indicator_values("obv", bars) == [0, 6, 6]
    assert indicator_values("volratio_2", bars)[1] == pytest.approx(6 / 4.5)
    assert indicator_values("vwap_2", bars)[1] == pytest.approx((9 * 3 + 16 * 6) / 9)
    assert indicator_values("wma_average_2", bars)[1] == pytest.approx((9 + 2 * 17) / 3)
    assert indicator_values("bollinger_upper_2", bars)[1] == 21
    assert indicator_values("zscore_2", bars)[1] == 1
    assert indicator_values("linreg_2", bars)[1] == 8
    assert indicator_values("streak", bars) == [0, 1, -1]


def test_flat_and_zero_volume_hand_calculated_fixtures() -> None:
    flat = [Bar(100, 100, 100, 100, 0)] * 270
    ones = (
        "ema25",
        "sma200",
        "hma_average_20",
        "wma_average_20",
        "dema_average_20",
        "tema_average_20",
        "kama_average_20",
        "supertrend_line_10",
        "sar",
        "ichimoku_senkou_b_52",
        "yearly_high",
    )
    zeros = (
        "macd_histogram_26",
        "adx_adx_14",
        "awesome",
        "momentum_10",
        "histvol_20",
        "natr_14",
        "trix_15",
        "drawdown_63",
        "chandelier_long_22__falling_2",
    )
    for token in ones:
        assert indicator_values(token, flat)[-1] == pytest.approx(100), token
    for token in zeros:
        assert indicator_values(token, flat)[-1] == pytest.approx(0), token
    for token in (
        "volratio_20",
        "vwap_20",
        "cmf_20",
        "willr_14",
        "cci_20",
        "zscore_20",
    ):
        assert indicator_values(token, flat)[-1] is None, token
    for token in ("rsi14", "mfi_14", "stoch_k_14", "stochrsi_d_14"):
        assert indicator_values(token, flat)[-1] == 50, token
    assert indicator_values("ichimoku_senkou_b_52", flat).index(100.0) == 77
    assert indicator_values("bollinger_middle_20", flat)[:19] == [None] * 19


def test_oscillators_remain_within_their_domains() -> None:
    """Check bounded oscillator values on deterministic varying prices."""
    for token in (
        "rsi14",
        "adx_adx_14",
        "mfi_14",
        "stoch_k_14",
        "stochrsi_d_14",
        "rank_20",
    ):
        assert all(
            0 <= value <= 100
            for value in indicator_values(token, BASE)
            if value is not None
        ), token
    assert all(
        -100 <= value <= 0
        for value in indicator_values("willr_14", BASE)
        if value is not None
    )


def test_causal_operators_and_warmup() -> None:
    draft = import_text(
        "Buy NIFTY when close is rising for 2 bars AND close within 10% of close__lag_1; "
        "exit when close is lowest in 2 bars"
    )
    built = compile_draft(draft)
    assert not built["errors"]
    strategy = parse_idea(built["text"])
    program = compile_strategy(strategy)
    bars = [Bar(x, x, x, x, 1) for x in (100.0, 101.0, 104.0, 90.0)]
    assert signals(program, bars) == [
        (False, False),
        (False, False),
        (True, False),
        (False, True),
    ]
    cold = parse_idea(
        "Buy NIFTY when close > ichimoku_senkou_b_52; exit when close < open"
    )
    assert missing_history(cold, bars) == ["ichimoku_senkou_b_52"]


def test_independently_calculated_channel_flow_and_bar_values() -> None:
    bars = [Bar(8, 12, 6, 9, 3), Bar(15, 18, 13, 17, 6), Bar(10, 13, 9, 11, 0)]
    assert indicator_values("adl", bars) == pytest.approx([0, 3.6, 3.6])
    assert indicator_values("cmf_2", bars)[1] == pytest.approx(0.4)
    assert indicator_values("volsma_2", bars)[1:] == [4.5, 3]
    assert indicator_values("mfi_2", bars)[2] == 100
    assert indicator_values("willr_2", bars)[1] == pytest.approx(-100 / 12)
    assert indicator_values("stoch_k_2", bars)[1] == pytest.approx(100 * 11 / 12)
    assert indicator_values("bollinger_percent_b_2", bars)[1] == pytest.approx(0.75)
    assert indicator_values("bollinger_bandwidth_2", bars)[1] == pytest.approx(
        100 * 16 / 13
    )
    assert indicator_values("natr_2", bars)[1] == pytest.approx(100 * 7.5 / 17)
    assert indicator_values("chandelier_long_2", bars)[1] == pytest.approx(18 - 3 * 7.5)
    assert indicator_values("rank_2", bars)[1:] == [100, 50]
    assert indicator_values("candles_body_pct", bars)[0] == pytest.approx(100 / 6)
    assert indicator_values("candles_upper_wick_pct", bars)[0] == 50
    assert indicator_values("candles_lower_wick_pct", bars)[0] == pytest.approx(100 / 3)


def test_monotonic_window_reference_points() -> None:
    bars = [Bar(x, x + 1, x - 1, x, 10) for x in range(100, 370)]
    expected = {
        "aroon_up_25": 100,
        "aroon_down_25": 0,
        "adx_adx_14": 100,
        "awesome": 14.5,
        "momentum_10": 10,
        "linreg_20": 1,
        "ichimoku_tenkan_52": 365,
        "ichimoku_kijun_52": 356.5,
        "ichimoku_senkou_b_52": 317.5,
        "ichimoku_chikou_52": 369,
        "yearly_high": 370,
        "yearly_low": 117,
        "ultimate": 50,
        "stddev_2": 0.5,
        "squeeze_20": 0,
    }
    for token, value in expected.items():
        assert indicator_values(token, bars)[-1] == pytest.approx(value), token


def test_every_preset_executes_on_fixed_nifty_history() -> None:
    path = Path(__file__).parent / "fixtures/nifty_daily_indicator_sample.json"
    sample = json.loads(path.read_text(encoding="utf-8"))
    assert sample["asset"] == "NIFTY" and "Yahoo Finance" in sample["provider"]
    bars = [
        Bar(*(row[key] for key in ("open", "high", "low", "close", "volume")))
        for row in sample["rows"]
    ]
    for preset in schema()["presets"]:
        compiled = compile_draft(preset["draft"])
        assert not compiled["errors"], (preset["name"], compiled)
        assert len(run_backtest(parse_idea(compiled["text"]), bars).equity) == len(bars)
