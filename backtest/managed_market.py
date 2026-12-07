"""Prepare causal indicators and price conventions for managed equity execution."""

from collections.abc import Sequence
from dataclasses import dataclass

from dsl.risk import Distance, Risk
from research_engine.indicators import Bar, Values, indicator_values


@dataclass(frozen=True)
class Market:
    """Signed price conventions and causally prepared indicator series."""

    bars: Sequence[Bar]
    risk: Risk
    side: int
    series: dict[str, Values]
    offset: int = 0

    def indicator(self, kind: str, period: int, index: int) -> float | None:
        """Read the indicator as of the supplied session."""
        return (
            self.series[f"{kind}{period}"][index + self.offset]
            if index + self.offset >= 0
            else None
        )

    def distance(
        self, spec: Distance, entry: float, initial: float | None, index: int
    ) -> float | None:
        """Convert a relative threshold into points using known data."""
        if spec.kind == "percent":
            return entry * spec.value / 100
        if spec.kind == "r":
            return initial * spec.value if initial is not None else None
        if spec.kind == "atr":
            atr = self.indicator("atr", spec.period, index)
            return atr * spec.value if atr is not None else None
        return spec.value

    def fill(self, price: float, direction: int) -> float:
        """Apply adverse slippage to an executable OHLC quote."""
        ex = self.risk.execution
        slip = (
            price * ex.slippage / 100 if ex.slippage_unit == "percent" else ex.slippage
        )
        if price + direction * slip <= 0:
            raise ValueError(
                "Slippage exceeds a fill price. Reduce the points setting."
            )
        return price + direction * slip

    def fee(self, price: float, qty: float) -> float:
        """Apply the configured brokerage and transaction charge per order."""
        ex = self.risk.execution
        return ex.brokerage + price * qty * ex.transaction_pct / 100

    def entry_capacity(self, index: int, requested_qty: float) -> float:
        """Cap entry size by the prior completed session and round to whole lots."""
        fraction = self.risk.execution.entry_volume_pct
        if fraction is None:
            return requested_qty
        prior = index + self.offset - 1
        if prior < 0:
            return 0
        lot = self.risk.sizing.lot_size
        volume = self.bars[prior].volume
        capacity = int(volume * (fraction / 100) / lot) * lot
        return min(requested_qty, capacity)


def prepare(
    bars: Sequence[Bar], risk: Risk, short: bool, history: Sequence[Bar]
) -> Market:
    """Prepare shared indicators without borrowing future observations."""
    specs = [
        risk.stop,
        risk.trail,
        *risk.targets,
        risk.trail.activation if risk.trail else None,
        risk.breakeven.trigger if risk.breakeven else None,
    ]
    tokens = {
        f"{spec.kind}{spec.period}"
        for spec in specs
        if spec and spec.kind in {"atr", "ema", "sma"}
    }
    full = (*history, *bars)
    return Market(
        full,
        risk,
        -1 if short else 1,
        {token: indicator_values(token, full) for token in tokens},
        len(history),
    )
