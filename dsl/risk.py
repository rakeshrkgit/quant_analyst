"""Versioned daily equity risk and execution settings."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_PERCENT = 100
_MAX_DISTANCE_MULTIPLE = 100


class RiskModel(BaseModel):
    """Immutable settings with finite, explicit values."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Distance(RiskModel):
    """A positive distance or price in the selected units."""

    kind: Literal[
        "percent", "points", "atr", "r", "price", "swing", "ema", "sma", "step"
    ]
    value: float = Field(default=1, gt=0, le=100_000_000)
    period: int = Field(default=14, ge=2, le=250)

    @model_validator(mode="after")
    def check_units(self) -> Self:
        """Enforce sensible percentage and multiple bounds."""
        if self.kind == "percent" and self.value > MAX_PERCENT:
            raise ValueError("Percentage must be at most 100")
        if self.kind in {"atr", "r"} and self.value > _MAX_DISTANCE_MULTIPLE:
            raise ValueError("Multiplier must be at most 100")
        return self


class Target(Distance):
    """A profit target and the fraction of original quantity to close."""

    fraction_pct: float = Field(default=100, gt=0, le=100)


class Trail(Distance):
    """A ratcheting stop with optional delayed activation."""

    activation: Distance | None = None
    basis: Literal["close", "extreme"] = "extreme"
    step_trigger: float = Field(default=10, gt=0, le=100_000_000)


class Breakeven(RiskModel):
    """A profit trigger and favourable offset from the entry price."""

    trigger: Distance
    offset_points: float = Field(default=0, ge=0, le=100_000_000)


class Sizing(RiskModel):
    """Quantity selection and exchange lot rounding."""

    kind: Literal["quantity", "capital", "equity", "risk"] = "equity"
    value: float = Field(default=100, gt=0, le=1_000_000_000)
    lot_size: int = Field(default=1, ge=1, le=100_000)
    exposure: float = Field(default=1, gt=0, le=10)

    @model_validator(mode="after")
    def check_percent(self) -> Self:
        """Bound equity allocation and risk budgets."""
        if self.kind in {"equity", "risk"} and self.value > MAX_PERCENT:
            raise ValueError("Equity or risk allocation must be at most 100%")
        return self


class Execution(RiskModel):
    """Daily fill ordering and modeled per-order charges."""

    entry_fill: Literal["next_bar_open", "same_bar_close"] = "next_bar_open"
    slippage_unit: Literal["percent", "points"] = "percent"
    slippage: float = Field(default=0.05, ge=0, le=100_000)
    brokerage: float = Field(default=0, ge=0, le=100_000)
    transaction_pct: float = Field(default=0.10, ge=0, le=10)
    ambiguity: Literal["stop", "target", "nearest"] = "stop"
    entry_volume_pct: float | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def check_slippage(self) -> Self:
        """Reject percentage slippage that would erase the fill price."""
        if self.slippage_unit == "percent" and self.slippage >= MAX_PERCENT:
            raise ValueError("Slippage must be below 100%")
        return self


def _count_settings(value: object) -> int:
    if isinstance(value, dict):
        return sum(_count_settings(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return sum(map(_count_settings, value))
    return int(value is not None)


def _distance_parameters(spec: Distance | None) -> int:
    return 0 if spec is None else 2 + int(spec.kind == "atr")


class Risk(RiskModel):
    """Equity risk controls. Absence of the block selects legacy execution."""

    version: Literal[1] = 1
    stop: Distance | None = None
    targets: tuple[Target, ...] = Field(default=(), max_length=3)
    breakeven_after_first: bool = False
    trail: Trail | None = None
    breakeven: Breakeven | None = None
    max_hold: int | None = Field(default=None, ge=1, le=2500)
    unprofitable_after: int | None = Field(default=None, ge=1, le=2500)
    starting_capital: float = Field(default=1_000_000, gt=0, le=1_000_000_000_000)
    sizing: Sizing = Field(default_factory=Sizing)
    max_positions: int = Field(default=1, ge=1, le=10)
    max_adds: int = Field(default=0, ge=0, le=9)
    reentry: Literal["immediate", "cooldown", "fresh"] = "immediate"
    cooldown: int = Field(default=1, ge=1, le=250)
    daily_loss_pct: float | None = Field(default=None, gt=0, le=100)
    drawdown_pct: float | None = Field(default=None, gt=0, le=100)
    loss_streak: int | None = Field(default=None, ge=1, le=100)
    pause_sessions: int = Field(default=1, ge=1, le=250)
    execution: Execution = Field(default_factory=Execution)
    sensitivity: bool = False

    @model_validator(mode="after")
    def check_dependencies(self) -> Self:
        """Reject invalid combinations before a market request."""
        self._check_order_types()
        self._check_activation()
        self._check_position_limits()
        return self

    def _check_order_types(self) -> None:
        if self.stop and self.stop.kind not in {
            "percent",
            "points",
            "atr",
            "swing",
            "price",
        }:
            raise ValueError("Choose a supported stop-loss type")
        if self.trail and self.trail.kind not in {
            "percent",
            "points",
            "atr",
            "ema",
            "sma",
            "step",
        }:
            raise ValueError("Choose a supported trailing-stop type")
        if any(
            target.kind not in {"percent", "points", "atr", "r", "price"}
            for target in self.targets
        ):
            raise ValueError("Choose a supported profit-target type")

    def _activation_distances(self) -> tuple[Distance, ...]:
        return tuple(
            item
            for item in (
                self.trail.activation if self.trail else None,
                self.breakeven.trigger if self.breakeven else None,
            )
            if item
        )

    def _check_activation(self) -> None:
        triggers = self._activation_distances()
        if any(item.kind not in {"percent", "atr", "r"} for item in triggers):
            raise ValueError("Activation must use percent, ATR or R")
        if not self.stop and (
            any(item.kind == "r" for item in (*self.targets, *triggers))
            or self.sizing.kind == "risk"
        ):
            raise ValueError("R multiples and risk-based sizing require a stop loss")

    def _check_position_limits(self) -> None:
        if sum(target.fraction_pct for target in self.targets) > MAX_PERCENT:
            raise ValueError("Profit target fractions must total at most 100%")
        if self.breakeven_after_first and not self.targets:
            raise ValueError("Breakeven after target 1 requires a profit target")
        if self.max_adds >= self.max_positions:
            raise ValueError("Maximum adds must be below maximum concurrent positions")
        if self.sensitivity and (
            not self.stop or self.stop.kind not in {"percent", "atr"}
        ):
            raise ValueError("Stop sensitivity requires a percentage or ATR stop")

    def parameter_count(self) -> int:
        """Count active exit parameters and changes to portfolio and execution defaults."""

        exits = _distance_parameters(self.stop) + sum(
            _distance_parameters(target) + 1 for target in self.targets
        )
        if self.trail:
            exits += (
                _distance_parameters(self.trail)
                + 1
                + _distance_parameters(self.trail.activation)
                + int(self.trail.kind == "step")
            )
        if self.breakeven:
            exits += _distance_parameters(self.breakeven.trigger) + 1
        return exits + _count_settings(
            self.model_dump(
                exclude_defaults=True,
                exclude={
                    "version",
                    "sensitivity",
                    "stop",
                    "targets",
                    "trail",
                    "breakeven",
                },
            )
        )

    def summary(self) -> str:
        """Describe the main exit settings alongside daily rules."""

        parts = []
        if self.stop:
            parts.append(f"Stop {self._distance_label(self.stop)}")
        if self.targets:
            parts.append(
                "Targets "
                + ", ".join(
                    f"{self._distance_label(t)} ({t.fraction_pct:g}%)"
                    for t in self.targets
                )
            )
        if self.trail:
            after = (
                f" after +{self._distance_label(self.trail.activation)}"
                if self.trail.activation
                else " from entry"
            )
            parts.append(f"Trail {self._distance_label(self.trail)}{after}")
        if self.breakeven:
            parts.append(
                f"Breakeven after +{self._distance_label(self.breakeven.trigger)}"
            )
        if self.max_hold:
            parts.append(f"Max hold {self.max_hold} sessions")
        return ". ".join(parts or ["Managed sizing and execution"]) + "."

    @staticmethod
    def _distance_label(spec: Distance) -> str:
        if spec.kind in {"swing", "ema", "sma"}:
            return f"{spec.period}-session {spec.kind.upper()}"
        unit = {
            "percent": "%",
            "atr": " ATR",
            "r": "R",
            "points": " points",
            "price": " price level",
        }
        return f"{spec.value:g}{unit.get(spec.kind, ' point steps')}"

    def warnings(self) -> tuple[str, ...]:
        """Flag delayed activation beyond comparable configured targets."""
        activation = self.trail.activation if self.trail else None
        if activation and any(
            target.kind == activation.kind
            and target.period == activation.period
            and target.value < activation.value
            for target in self.targets
        ):
            return (
                "Trailing activation exceeds a profit target. That target can fill before the trail activates.",
            )
        return ()

    def direction_error(self, short: bool) -> str:
        """Reject fixed levels whose ordering cannot work for the selected side."""
        stop = self.stop
        if self._fixed_target_wrong_side(short):
            return "The fixed target must be above the fixed stop for longs and below it for shorts."
        if stop and stop.kind == "percent" and stop.value == MAX_PERCENT and not short:
            return "A long position needs a stop above zero. Set the stop below 100%."
        if short and self._has_unreachable_target():
            return (
                "A short position needs a target above zero. Set the target below 100%."
            )
        return ""

    def _has_unreachable_target(self) -> bool:
        return any(
            target.kind == "percent" and target.value == MAX_PERCENT
            for target in self.targets
        )

    def _fixed_target_wrong_side(self, short: bool) -> bool:
        stop = self.stop
        if stop is None or stop.kind != "price":
            return False
        direction = -1 if short else 1
        return any(
            target.kind == "price" and (target.value - stop.value) * direction <= 0
            for target in self.targets
        )
