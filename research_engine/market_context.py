"""Deterministic positioning, volatility, flow, breadth and rotation diagnostics."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any, TypeVar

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
from scripts.universe_study import UNIVERSE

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
T = TypeVar("T", Options, Flows, Breadth)


def _history(items: Sequence[T]) -> list[T]:
    latest: dict[date, T] = {}
    for item in sorted(items, key=lambda obs: utc_key(obs.observed_at)):
        latest[item.session] = item
    return [latest[day] for day in sorted(latest)]


def _stamp(record: Observation) -> dict[str, str]:
    return {
        "provider": record.provider,
        "session": str(record.session),
        "observed_at": record.observed_at.isoformat(),
    }


def _panel(
    data: Any, record: Observation | None, day: date, *, insufficient: bool = False
) -> dict[str, Any]:
    if record is None:
        return {"status": "missing", "source": None, "data": data}
    status = (
        "stale"
        if (day - record.session).days > 7
        else ("insufficient history" if insufficient else "available")
    )
    return {"status": status, "source": _stamp(record), "data": data}


def _pcr(chain: Options) -> float | None:
    calls = sum(row.call_oi for row in chain.strikes)
    return sum(row.put_oi for row in chain.strikes) / calls if calls else None


def _iv(chain: Options) -> dict[str, float | None]:
    atm = min(chain.strikes, key=lambda row: (abs(row.strike - chain.spot), row.strike))
    call, put = atm.call_iv, atm.put_iv
    return {
        "strike": atm.strike,
        "call_pct": call,
        "put_pct": put,
        "atm_pct": (call + put) / 2 if call is not None and put is not None else None,
        "skew_pp": put - call if call is not None and put is not None else None,
    }


def _max_pain(chain: Options) -> list[float]:
    costs = {
        price.strike: sum(
            max(price.strike - row.strike, 0) * row.call_oi
            + max(row.strike - price.strike, 0) * row.put_oi
            for row in chain.strikes
        )
        for price in chain.strikes
    }
    minimum = min(costs.values())
    return sorted(price for price, cost in costs.items() if cost == minimum)


def _position(price_change: float | None, oi_change: int | None) -> str | None:
    if price_change is None or not price_change or not oi_change:
        return None
    if price_change > 0:
        return (
            "price up / long buildup proxy"
            if oi_change > 0
            else "price up / short covering proxy"
        )
    return (
        "price down / short buildup proxy"
        if oi_change > 0
        else "price down / long unwinding proxy"
    )


def _strike_table(chain: Options, previous: Options | None) -> list[dict[str, Any]]:
    earlier = {row.strike: row for row in previous.strikes} if previous else {}
    output = []
    for row in sorted(chain.strikes, key=lambda item: item.strike):
        old = earlier.get(row.strike)
        result = row.model_dump()
        for side in ("call", "put"):
            oi = result[side + "_oi"] - getattr(old, side + "_oi") if old else None
            premium = result[side + "_price"]
            old_premium = getattr(old, side + "_price") if old else None
            delta = (
                premium - old_premium
                if premium is not None and old_premium is not None
                else None
            )
            result.update(
                {
                    side + "_oi_change": oi,
                    side + "_premium_change": delta,
                    side + "_position": _position(delta, oi),
                }
            )
        output.append(result)
    return output


def _options(history: list[Options], expiry: date | None, day: date) -> dict[str, Any]:
    choices = sorted({item.expiry for item in history if item.expiry >= day})
    selected = expiry or (choices[0] if choices else None)
    available = [item for item in history if item.expiry == selected]
    current = max(
        available,
        key=lambda item: (item.session, utc_key(item.observed_at)),
        default=None,
    )
    if current is None:
        return _panel({"expiries": list(map(str, choices))}, None, day)
    strike_scope = {row.strike for row in current.strikes}
    peers = _history(
        [
            item
            for item in available
            if item.provider == current.provider
            and item.session < current.session
            and {row.strike for row in item.strikes} == strike_scope
        ]
    )
    prior = peers[-1] if peers else None
    previous_pcr = [_pcr(item) for item in peers]
    pcr = _pcr(current)
    values = [value for value in previous_pcr if value is not None]
    near = {
        strike
        for strike in strike_scope
        if 0.98 * current.spot <= strike <= 1.02 * current.spot
    }
    count = sum(
        row.call_oi + row.put_oi for row in current.strikes if row.strike in near
    )
    prior_count = (
        sum(row.call_oi + row.put_oi for row in prior.strikes if row.strike in near)
        if prior
        else 0
    )
    total = sum(row.call_oi + row.put_oi for row in current.strikes)
    term = [
        item
        for item in history
        if item.session == current.session and item.provider == current.provider
    ]
    latest_term = {
        item.expiry: item
        for item in sorted(term, key=lambda row: utc_key(row.observed_at))
    }
    raw: dict[str, Any] = {
        "expiry": str(current.expiry),
        "expiries": list(map(str, choices)),
        "spot": current.spot,
        "strike_scope": "all imported strikes; comparisons require identical strike sets",
        "pcr": pcr,
        "pcr_1": _difference(pcr, previous_pcr[-1] if peers else None),
        "pcr_5": _difference(pcr, previous_pcr[-5] if len(peers) >= 5 else None),
        "pcr_percentile": (
            100 * sum(v <= pcr for v in values) / len(values)
            if pcr is not None and len(values) >= 5
            else None
        ),
        "pcr_history": [
            {"session": str(x.session), "pcr": _pcr(x)} for x in [*peers, current]
        ],
        "iv": _iv(current),
        "iv_basis": "same strike nearest spot; ties favor the lower strike",
        "skew_pp": _iv(current)["skew_pp"],
        "prior_skew_pp": _iv(prior)["skew_pp"] if prior else None,
        "term": [
            {"expiry": str(key), **_stamp(item), **_iv(item)}
            for key, item in sorted(latest_term.items())
        ],
        "max_pain": _max_pain(current),
        "near_spot_oi_fraction": count / total if total else None,
        "near_spot_oi_change": count / prior_count - 1 if prior_count else None,
        "max_call_oi_strikes": [
            row.strike
            for row in current.strikes
            if row.call_oi and row.call_oi == max(x.call_oi for x in current.strikes)
        ],
        "max_put_oi_strikes": [
            row.strike
            for row in current.strikes
            if row.put_oi and row.put_oi == max(x.put_oi for x in current.strikes)
        ],
        "dealer_gamma": None,
        "strikes": _strike_table(current, prior),
    }
    result = _panel(raw, current, day, insufficient=len(peers) < 5)
    for key in (
        "pcr",
        "pcr_1",
        "pcr_5",
        "pcr_percentile",
        "skew_pp",
        "near_spot_oi_change",
    ):
        raw.setdefault("metric_status", {})[key] = (
            "stale"
            if result["status"] == "stale"
            else "available"
            if raw[key] is not None
            else "insufficient history"
            if key in {"pcr_1", "pcr_5", "pcr_percentile", "near_spot_oi_change"}
            else "missing"
        )
    return result


def _difference(a: float | None, b: float | None) -> float | None:
    return a - b if a is not None and b is not None else None


def _flows(items: list[Flows], day: date) -> dict[str, Any]:
    if not items:
        return _panel([], None, day)
    latest = max(items, key=lambda item: (item.session, utc_key(item.observed_at)))
    groups = []
    for provider, segment, unit in sorted(
        {(item.provider, item.segment, item.unit) for item in items}
    ):
        history = _history(
            [
                item
                for item in items
                if (item.provider, item.segment, item.unit) == (provider, segment, unit)
            ]
        )
        current = history[-1]
        data = current.model_dump(mode="json")
        for field in ("fii", "dii"):
            values = [getattr(item, field) for item in history]
            signs = tuple((value > 0) - (value < 0) for value in values)
            length = 0
            for sign in reversed(signs):
                if sign != signs[-1] or sign == 0:
                    break
                length += 1
            data[field + "_5"] = sum(values[-5:]) if len(values) >= 5 else None
            data[field + "_streak"] = length * signs[-1]
        groups.append(_panel(data, current, day, insufficient=len(history) < 5))
    return _panel(groups, latest, day)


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


def _breadth(
    items: list[Breadth], prices: dict[str, Prices], day: date
) -> dict[str, Any]:
    if items:
        universe = (
            "NIFTY 100"
            if any(item.universe == "NIFTY 100" for item in items)
            else "Research basket"
        )
        latest = max(
            (item for item in items if item.universe == universe),
            key=lambda item: (item.session, utc_key(item.observed_at)),
        )
        history = _history(
            [
                item
                for item in items
                if item.universe == universe and item.provider == latest.provider
            ]
        )
        entries = [
            {"session": str(item.session), **_movement(item.members)}
            for item in history
        ]
        return _panel(
            {"universe": universe, **entries[-1], "history": entries},
            latest,
            day,
            insufficient=len(entries) < 2
            or entries[-1]["covered"] < entries[-1]["members"],
        )
    index = prices.get("NIFTY")
    if not index:
        return _panel(None, None, day)
    dates = sorted(index.closes)
    history_rows = []
    for first, last in zip(dates, dates[1:]):
        members = {
            symbol: _return(prices.get(symbol), first, last) for symbol in UNIVERSE
        }
        history_rows.append({"session": str(last), **_movement(members)})
    current = history_rows[-1]
    if not current["covered"]:
        return _panel({"universe": "Ten-stock research basket", **current}, None, day)
    latest_price = max(
        (
            series
            for symbol, series in prices.items()
            if symbol in UNIVERSE and _return(series, dates[-2], dates[-1]) is not None
        ),
        key=lambda row: utc_key(row.observed_at),
    )
    result = _panel(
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


def _rotation(prices: dict[str, Prices], day: date) -> dict[str, Any]:
    index = prices.get("NIFTY")
    if index is None:
        return _panel([], None, day)
    dates = sorted(index.closes)
    monday = (
        day
        - timedelta(days=day.weekday())
        + timedelta(days=7 if day.weekday() >= 5 else 0)
    )
    completed = [d for d in dates if d < monday]
    week_end = completed[-1] if completed else None
    prior_week = [
        d
        for d in completed
        if week_end
        and (week_end - timedelta(days=week_end.weekday()) - d).days in range(1, 8)
    ]
    periods = {
        "five_sessions": (dates[-6], dates[-1]) if len(dates) >= 6 else None,
        "completed_week": (prior_week[-1], week_end)
        if prior_week and week_end
        else None,
    }
    rows = []
    for name, symbol in SECTORS.items():
        series = prices.get(symbol)
        row: dict[str, Any] = {
            "sector": name,
            "symbol": symbol,
            "source": _stamp(series) if series else None,
        }
        for key, pair in periods.items():
            row[key] = (
                _difference(_return(series, *pair), _return(index, *pair))
                if pair
                else None
            )
        row["status"] = (
            "missing"
            if series is None
            else (
                "stale"
                if (day - series.session).days > 7
                else "insufficient history"
                if any(row[key] is None for key in periods)
                else "available"
            )
        )
        rows.append(row)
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
    return _panel(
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


def _alerts(report: dict[str, Any]) -> list[dict[str, Any]]:
    alerts = []
    options = report["options"]
    if options["status"] not in {"missing", "stale"}:
        data = options["data"]
        change = _difference(data["skew_pp"], data["prior_skew_pp"])
        if change is not None and change >= 3:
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
        if oi is not None and oi <= -0.15:
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "Near-spot OI change",
                    "value": oi,
                    "comparison": "at most -15% on identical strikes",
                    **options["source"],
                }
            )
    for group in report["flows"]["data"]:
        if group["status"] != "stale" and group["data"]["fii_streak"] <= -5:
            alerts.append(
                {
                    "severity": "watch",
                    "metric": "FII selling streak",
                    "value": group["data"]["fii_streak"],
                    "comparison": "at least five consecutive reported sessions",
                    **group["source"],
                }
            )
    breadth, price = report["breadth"], report["nifty"]
    if (
        breadth["status"] == "available"
        and price["status"] == "available"
        and len(breadth["data"]["history"]) >= 2
    ):
        history = breadth["data"]["history"]
        latest, prior = history[-1], history[-2]
        change = _difference(latest["advance_share"], prior["advance_share"])
        if (
            change is not None
            and change <= -0.15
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


def build_context(
    observations: list[Observation],
    cutoff: datetime,
    expiry: date | None = None,
    *,
    synthetic: bool = False,
) -> dict[str, Any]:
    """Build a replayable brief from available observations with no future leakage."""
    as_of = utc_key(cutoff)
    day = cutoff.astimezone(IST).date()
    items = [
        item
        for item in observations
        if utc_key(item.observed_at) <= as_of and item.synthetic == synthetic
    ]
    prices: dict[str, Prices] = {}
    for item in sorted(items, key=lambda obs: (obs.session, utc_key(obs.observed_at))):
        if isinstance(item, Prices):
            prices[item.symbol] = item
    index = prices.get("NIFTY")
    dates = sorted(index.closes) if index else []
    nifty = (
        {
            "close": index.closes[dates[-1]],
            "daily_return": _return(index, dates[-2], dates[-1]),
            "history": [{"session": str(d), "close": index.closes[d]} for d in dates],
            "adjustment": index.adjustment,
        }
        if index
        else None
    )
    exchange = max(
        (item for item in items if isinstance(item, ExchangeBreadth)),
        key=lambda item: (item.session, utc_key(item.observed_at)),
        default=None,
    )
    exchange_data = (
        {
            "advances": exchange.advances,
            "declines": exchange.declines,
            "unchanged": exchange.unchanged,
            "total_stocks": exchange.total_stocks,
            "ratio": exchange.advances / exchange.declines
            if exchange.declines
            else None,
        }
        if exchange
        else None
    )
    report = {
        "as_of": as_of,
        "synthetic": synthetic,
        "requested_expiry": str(expiry) if expiry else None,
        "nifty": _panel(nifty, index, day),
        "options": _options(
            [item for item in items if isinstance(item, Options)], expiry, day
        ),
        "flows": _flows([item for item in items if isinstance(item, Flows)], day),
        "breadth": _breadth(
            [item for item in items if isinstance(item, Breadth)], prices, day
        ),
        "exchange_breadth": _panel(exchange_data, exchange, day),
        "rotation": _rotation(prices, day),
        "inputs": [item.model_dump(mode="json") for item in items],
    }
    report["alerts"] = _alerts(report)
    return report
