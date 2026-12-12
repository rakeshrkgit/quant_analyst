"""Deterministic positioning, volatility, flow, breadth and rotation diagnostics."""

from datetime import date, datetime, timedelta
from typing import Any

from research_engine.context_data import (
    IST,
    Breadth,
    ExchangeBreadth,
    Flows,
    Observation,
    Options,
    Prices,
    utc_key,
)
from research_engine.context_options import options_panel
from research_engine.context_panels import (
    OBSERVATION_STALE_DAYS,
    difference,
    history_by_session,
    panel,
    stamp,
)
from scripts.universe_study import UNIVERSE

_MINIMUM_BREADTH_HISTORY = 2
_CALENDAR_WEEK_DAYS = 7
_WEEKDAY_COUNT = 5
_FLOW_LOOKBACK_SESSIONS = 5
_SHORT_TREND_SESSIONS = 5
_LONG_TREND_SESSIONS = 20
_SKEW_ALERT_POINTS = 3
_OI_ALERT_DROP = 0.15
_BREADTH_ALERT_DROP = 0.15

SECTORS = {
    "Bank": "^NSEBANK",
    "IT": "^CNXIT",
    "Pharma": "^CNXPHARMA",
    "FMCG": "^CNXFMCG",
    "Auto": "^CNXAUTO",
    "Metal": "^CNXMETAL",
    "Realty": "^CNXREALTY",
    "Energy": "^CNXENERGY",
    "Financial services": "NIFTY_FIN_SERVICE.NS",
}


def _signed_streak(values: list[float]) -> int:
    signs = tuple((value > 0) - (value < 0) for value in values)
    length = 0
    for sign in reversed(signs):
        if sign != signs[-1] or sign == 0:
            break
        length += 1
    return length * signs[-1]


def _flow_movement(history: list[Flows], data: dict[str, Any]) -> None:
    for field in ("fii", "dii"):
        values = [getattr(item, field) for item in history]
        streak = _signed_streak(values)
        data[field + "_5"] = (
            sum(values[-_FLOW_LOOKBACK_SESSIONS:])
            if len(values) >= _FLOW_LOOKBACK_SESSIONS
            else None
        )
        data[field + "_streak"] = streak


def _flows(items: list[Flows], day: date) -> dict[str, Any]:
    if not items:
        return panel([], None, day)
    latest = max(items, key=lambda item: (item.session, utc_key(item.observed_at)))
    groups = []
    for provider, segment, unit in sorted(
        {(item.provider, item.segment, item.unit) for item in items}
    ):
        history = history_by_session(
            [
                item
                for item in items
                if (item.provider, item.segment, item.unit) == (provider, segment, unit)
            ]
        )
        current = history[-1]
        data = current.model_dump(mode="json")
        _flow_movement(history, data)
        groups.append(
            panel(
                data, current, day, insufficient=len(history) < _FLOW_LOOKBACK_SESSIONS
            )
        )
    return panel(groups, latest, day)


def _movement(members: dict[str, float | None]) -> dict[str, Any]:
    values = [value for value in members.values() if value is not None]
    up, down = sum(value > 0 for value in values), sum(value < 0 for value in values)
    return {
        "up": up,
        "down": down,
        "unchanged": len(values) - up - down,
        "covered": len(values),
        "members": len(members),
        "ratio": up / down if down else None,
        "advance_share": up / len(values) if values else None,
    }


def _recorded_breadth(items: list[Breadth], day: date) -> dict[str, Any]:
    universe = (
        "NIFTY 100"
        if any(item.universe == "NIFTY 100" for item in items)
        else "Research basket"
    )
    latest = max(
        (item for item in items if item.universe == universe),
        key=lambda item: (item.session, utc_key(item.observed_at)),
    )
    history = history_by_session(
        [
            item
            for item in items
            if item.universe == universe and item.provider == latest.provider
        ]
    )
    entries = [
        {"session": str(item.session), **_movement(item.members)} for item in history
    ]
    return panel(
        {"universe": universe, **entries[-1], "history": entries},
        latest,
        day,
        insufficient=len(entries) < _MINIMUM_BREADTH_HISTORY
        or entries[-1]["covered"] < entries[-1]["members"],
    )


def _basket_history(
    prices: dict[str, Prices], dates: list[date]
) -> list[dict[str, Any]]:
    history_rows = []
    for first, last in zip(dates, dates[1:]):
        members = {
            symbol: _return(prices.get(symbol), first, last) for symbol in UNIVERSE
        }
        history_rows.append({"session": str(last), **_movement(members)})
    return history_rows


def _latest_breadth_input(prices: dict[str, Prices], start: date, end: date) -> Prices:
    return max(
        (
            series
            for symbol, series in prices.items()
            if symbol in UNIVERSE and _return(series, start, end) is not None
        ),
        key=lambda row: utc_key(row.observed_at),
    )


def _breadth(
    items: list[Breadth], prices: dict[str, Prices], day: date
) -> dict[str, Any]:
    if items:
        return _recorded_breadth(items, day)
    index = prices.get("NIFTY")
    if not index:
        return panel(None, None, day)
    dates = sorted(index.closes)
    history_rows = _basket_history(prices, dates)
    current = history_rows[-1]
    if not current["covered"]:
        return panel({"universe": "Ten-stock research basket", **current}, None, day)
    latest_price = _latest_breadth_input(prices, dates[-2], dates[-1])
    result = panel(
        {"universe": "Ten-stock research basket", **current, "history": history_rows},
        index,
        day,
        insufficient=current["covered"] < current["members"],
    )
    result["source"]["observed_at"] = max(
        utc_key(index.observed_at), utc_key(latest_price.observed_at)
    )
    return result


def _return(series: Prices | None, start: date, end: date) -> float | None:
    if series is None or start not in series.closes or end not in series.closes:
        return None
    return series.closes[end] / series.closes[start] - 1


PeriodBounds = dict[str, tuple[date, date] | None]


def _rotation_periods(index: Prices, day: date) -> PeriodBounds:
    dates = sorted(index.closes)
    monday = (
        day
        - timedelta(days=day.weekday())
        + timedelta(days=_CALENDAR_WEEK_DAYS if day.weekday() >= _WEEKDAY_COUNT else 0)
    )
    completed = [d for d in dates if d < monday]
    week_end = completed[-1] if completed else None
    prior_week = [
        d
        for d in completed
        if week_end
        and (week_end - timedelta(days=week_end.weekday()) - d).days in range(1, 8)
    ]
    return {
        "five_sessions": (dates[-(_SHORT_TREND_SESSIONS + 1)], dates[-1])
        if len(dates) > _SHORT_TREND_SESSIONS
        else None,
        "completed_week": (prior_week[-1], week_end)
        if prior_week and week_end
        else None,
    }


def _sector_status(
    series: Prices | None, day: date, row: dict[str, Any], periods: PeriodBounds
) -> str:
    if series is None:
        return "missing"
    if (day - series.session).days > OBSERVATION_STALE_DAYS:
        return "stale"
    if any(row[key] is None for key in periods):
        return "insufficient history"
    return "available"


def _sector_row(
    name: str,
    symbol: str,
    series: Prices | None,
    index: Prices,
    day: date,
    periods: PeriodBounds,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "sector": name,
        "symbol": symbol,
        "source": stamp(series) if series else None,
    }
    for key, pair in periods.items():
        row[key] = (
            difference(_return(series, *pair), _return(index, *pair)) if pair else None
        )
    row["status"] = _sector_status(series, day, row, periods)
    return row


def _rank_sectors(rows: list[dict[str, Any]], periods: PeriodBounds) -> None:
    rows.sort(
        key=lambda row: (row["five_sessions"] is None, -(row["five_sessions"] or 0))
    )
    for key in periods:
        ranked = sorted(
            (row for row in rows if row[key] is not None and row["status"] != "stale"),
            key=lambda row: (-row[key], row["sector"]),
        )
        for rank, row in enumerate(ranked, 1):
            row[key + "_rank"] = rank


def _rotation(prices: dict[str, Prices], day: date) -> dict[str, Any]:
    index = prices.get("NIFTY")
    if index is None:
        return panel([], None, day)
    periods = _rotation_periods(index, day)
    rows = [
        _sector_row(name, symbol, prices.get(symbol), index, day, periods)
        for name, symbol in SECTORS.items()
    ]
    _rank_sectors(rows, periods)
    return panel(
        {
            "periods": {
                key: list(map(str, pair)) if pair else None
                for key, pair in periods.items()
            },
            "sectors": rows,
        },
        index,
        day,
        insufficient=any(row["status"] != "available" for row in rows),
    )


def _options_alerts(options: dict[str, Any]) -> list[dict[str, Any]]:
    alerts = []
    if options["status"] not in {"missing", "stale"}:
        data = options["data"]
        change = difference(data["skew_pp"], data["prior_skew_pp"])
        if change is not None and change >= _SKEW_ALERT_POINTS:
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "ATM skew change (pp)",
                    "value": change,
                    "comparison": "at least +3 pp versus prior comparable chain",
                    **options["source"],
                }
            )
        oi = data["near_spot_oi_change"]
        if oi is not None and oi <= -_OI_ALERT_DROP:
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "Near-spot OI change",
                    "value": oi,
                    "comparison": "at most -15% on identical strikes",
                    **options["source"],
                }
            )
    return alerts


def _flow_alerts(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alerts = []
    for group in groups:
        if (
            group["status"] != "stale"
            and group["data"]["fii_streak"] <= -_FLOW_LOOKBACK_SESSIONS
        ):
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "FII selling streak",
                    "value": group["data"]["fii_streak"],
                    "comparison": "at least five consecutive reported sessions",
                    **group["source"],
                }
            )
    return alerts


def _breadth_alerts(
    breadth: dict[str, Any], price: dict[str, Any]
) -> list[dict[str, Any]]:
    alerts = []
    if (
        breadth["status"] == "available"
        and price["status"] == "available"
        and len(breadth["data"]["history"]) >= _MINIMUM_BREADTH_HISTORY
    ):
        history = breadth["data"]["history"]
        latest, prior = history[-1], history[-2]
        change = difference(latest["advance_share"], prior["advance_share"])
        if (
            change is not None
            and change <= -_BREADTH_ALERT_DROP
            and price["data"]["daily_return"] > 0
            and latest["session"] == price["source"]["session"]
            and prior["covered"] == prior["members"]
        ):
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "Breadth divergence",
                    "value": change,
                    "comparison": "advance share down at least 15 pp while NIFTY rose",
                    **breadth["source"],
                }
            )
    return alerts


def _alerts(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        *(_options_alerts(report["options"]) if "options" in report else []),
        *_flow_alerts(report["flows"]["data"]),
        *_breadth_alerts(report["breadth"], report["nifty"]),
    ]


def _latest_prices(items: list[Observation]) -> dict[str, Prices]:
    prices: dict[str, Prices] = {}
    for item in sorted(items, key=lambda obs: (obs.session, utc_key(obs.observed_at))):
        if isinstance(item, Prices):
            prices[item.symbol] = item
    return prices


def _nifty_panel(index: Prices | None, day: date) -> dict[str, Any]:
    dates = sorted(index.closes) if index else []
    nifty = (
        {
            "close": index.closes[dates[-1]],
            "daily_return": _return(index, dates[-2], dates[-1]),
            "five_session_return": _return(
                index, dates[-(_SHORT_TREND_SESSIONS + 1)], dates[-1]
            )
            if len(dates) > _SHORT_TREND_SESSIONS
            else None,
            "twenty_session_return": _return(
                index, dates[-(_LONG_TREND_SESSIONS + 1)], dates[-1]
            )
            if len(dates) > _LONG_TREND_SESSIONS
            else None,
            "drawdown_from_20_session_high": index.closes[dates[-1]]
            / max(index.closes[d] for d in dates[-_LONG_TREND_SESSIONS:])
            - 1
            if len(dates) >= _LONG_TREND_SESSIONS
            else None,
            "history": [{"session": str(d), "close": index.closes[d]} for d in dates],
            "adjustment": index.adjustment,
        }
        if index
        else None
    )
    return panel(nifty, index, day)


def _exchange_panel(items: list[Observation], day: date) -> dict[str, Any]:
    sessions: dict[date, ExchangeBreadth] = {}
    for item in sorted(items, key=lambda item: utc_key(item.observed_at)):
        if isinstance(item, ExchangeBreadth):
            sessions[item.session] = item
    exchange = sessions[max(sessions)] if sessions else None
    exchange_data = (
        {
            "advances": exchange.advances,
            "declines": exchange.declines,
            "unchanged": exchange.unchanged,
            "total_stocks": exchange.total_stocks,
            "advance_share": exchange.advances / exchange.total_stocks,
            "history": [
                {
                    "session": str(session),
                    "advance_share": item.advances / item.total_stocks,
                }
                for session, item in sorted(sessions.items())
            ],
            "ratio": exchange.advances / exchange.declines
            if exchange.declines
            else None,
        }
        if exchange
        else None
    )
    return panel(exchange_data, exchange, day)


def _options_context(
    items: list[Observation], expiry: date | None, day: date
) -> dict[str, Any]:
    return {
        "requested_expiry": str(expiry) if expiry else None,
        "options": options_panel(
            [item for item in items if isinstance(item, Options)], expiry, day
        ),
    }


def _market_panels(items: list[Observation], day: date) -> dict[str, Any]:
    prices = _latest_prices(items)
    return {
        "nifty": _nifty_panel(prices.get("NIFTY"), day),
        "flows": _flows([item for item in items if isinstance(item, Flows)], day),
        "breadth": _breadth(
            [item for item in items if isinstance(item, Breadth)], prices, day
        ),
        "exchange_breadth": _exchange_panel(items, day),
        "rotation": _rotation(prices, day),
    }


def build_context(
    observations: list[Observation],
    cutoff: datetime,
    expiry: date | None = None,
    *,
    synthetic: bool = False,
    include_options: bool = True,
) -> dict[str, Any]:
    """Build a replayable brief from available observations with no future leakage."""
    as_of = utc_key(cutoff)
    day = cutoff.astimezone(IST).date()
    items = [
        item
        for item in observations
        if utc_key(item.observed_at) <= as_of
        and item.synthetic == synthetic
        and (include_options or not isinstance(item, Options))
    ]
    report = {
        "as_of": as_of,
        "synthetic": synthetic,
        **_market_panels(items, day),
        "inputs": [item.model_dump(mode="json") for item in items],
    }
    if include_options:
        report.update(_options_context(items, expiry, day))
    report["alerts"] = _alerts(report)
    return report
