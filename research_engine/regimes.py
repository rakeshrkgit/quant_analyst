"""Classify each session using information available before its open."""

from collections.abc import Sequence

from research_engine.indicators import Bar

TREND_SESSIONS = 63
TREND_THRESHOLD = 0.05
TREND_DESCRIPTION = (
    "Market regime uses the scrip’s trailing 63-session closing return, known before the session opens. "
    "Above +5% is Bull, below −5% is Bear, and the interval between is Sideways. "
    "Sessions without sufficient prior prices are Warm-up."
)


def market_regimes(bars: Sequence[Bar]) -> list[str]:
    """Label every bar from prior closes, including the first warm-up bar."""
    labels = ["Warm-up"] * min(TREND_SESSIONS + 1, len(bars))
    for index in range(TREND_SESSIONS + 1, len(bars)):
        ratio = bars[index - 1].close / bars[index - 1 - TREND_SESSIONS].close
        labels.append(
            "Bull"
            if ratio > 1 + TREND_THRESHOLD
            else "Bear"
            if ratio < 1 - TREND_THRESHOLD
            else "Sideways"
        )
    return labels
