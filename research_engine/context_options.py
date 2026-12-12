"""Compute option-chain diagnostics from comparable observations."""

from datetime import date
from typing import Any

from research_engine.context_data import Options, Strike, utc_key
from research_engine.context_panels import difference, history_by_session, panel, stamp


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


def _strike_changes(result: dict[str, Any], old: Strike | None) -> None:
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


def _strike_table(chain: Options, previous: Options | None) -> list[dict[str, Any]]:
    earlier = {row.strike: row for row in previous.strikes} if previous else {}
    output = []
    for row in sorted(chain.strikes, key=lambda item: item.strike):
        old = earlier.get(row.strike)
        result = row.model_dump()
        _strike_changes(result, old)
        output.append(result)
    return output


def _comparable_chains(available: list[Options], current: Options) -> list[Options]:
    strike_scope = {row.strike for row in current.strikes}
    return history_by_session(
        [
            item
            for item in available
            if item.provider == current.provider
            and item.session < current.session
            and {row.strike for row in item.strikes} == strike_scope
        ]
    )


def _near_spot_oi(current: Options, prior: Options | None) -> dict[str, float | None]:
    near = {
        strike
        for strike in (row.strike for row in current.strikes)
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
    return {
        "near_spot_oi_fraction": count / total if total else None,
        "near_spot_oi_change": count / prior_count - 1 if prior_count else None,
    }


def _iv_term(history: list[Options], current: Options) -> list[dict[str, Any]]:
    term = [
        item
        for item in history
        if item.session == current.session and item.provider == current.provider
    ]
    latest_term = {
        item.expiry: item
        for item in sorted(term, key=lambda row: utc_key(row.observed_at))
    }
    return [
        {"expiry": str(key), **stamp(item), **_iv(item)}
        for key, item in sorted(latest_term.items())
    ]


def _put_call_metrics(current: Options, peers: list[Options]) -> dict[str, Any]:
    previous_pcr = [_pcr(item) for item in peers]
    pcr = _pcr(current)
    values = [value for value in previous_pcr if value is not None]
    return {
        "pcr": pcr,
        "pcr_1": difference(pcr, previous_pcr[-1] if peers else None),
        "pcr_5": difference(
            pcr, previous_pcr[-_PCR_LOOKBACK] if len(peers) >= _PCR_LOOKBACK else None
        ),
        "pcr_percentile": (
            100 * sum(v <= pcr for v in values) / len(values)
            if pcr is not None and len(values) >= _PCR_LOOKBACK
            else None
        ),
        "pcr_history": [
            {"session": str(x.session), "pcr": _pcr(x)} for x in [*peers, current]
        ],
    }


def _metric_status(key: str, value: Any, stale: bool) -> str:
    if stale:
        return "stale"
    if value is not None:
        return "available"
    if key in {"pcr_1", "pcr_5", "pcr_percentile", "near_spot_oi_change"}:
        return "insufficient history"
    return "missing"


def _peak_oi_strikes(current: Options) -> dict[str, list[float]]:
    return {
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
    }


_PCR_LOOKBACK = 5


def _chain_diagnostics(
    history: list[Options], current: Options, choices: list[date], peers: list[Options]
) -> dict[str, Any]:
    prior = peers[-1] if peers else None
    iv = _iv(current)
    return {
        "expiry": str(current.expiry),
        "expiries": list(map(str, choices)),
        "spot": current.spot,
        "strike_scope": "all imported strikes; comparisons require identical strike sets",
        **_put_call_metrics(current, peers),
        "iv": iv,
        "iv_basis": "same strike nearest spot; ties favor the lower strike",
        "skew_pp": iv["skew_pp"],
        "prior_skew_pp": _iv(prior)["skew_pp"] if prior else None,
        "term": _iv_term(history, current),
        "max_pain": _max_pain(current),
        **_near_spot_oi(current, prior),
        **_peak_oi_strikes(current),
        "dealer_gamma": None,
        "strikes": _strike_table(current, prior),
    }


def _add_metric_status(raw: dict[str, Any], stale: bool) -> None:
    for key in (
        "pcr",
        "pcr_1",
        "pcr_5",
        "pcr_percentile",
        "skew_pp",
        "near_spot_oi_change",
    ):
        raw.setdefault("metric_status", {})[key] = _metric_status(key, raw[key], stale)


def options_panel(
    history: list[Options], expiry: date | None, day: date
) -> dict[str, Any]:
    """Build the options panel for one selected expiry and observation cutoff."""
    choices = sorted({item.expiry for item in history if item.expiry >= day})
    selected = expiry or (choices[0] if choices else None)
    available = [item for item in history if item.expiry == selected]
    current = max(
        available,
        key=lambda item: (item.session, utc_key(item.observed_at)),
        default=None,
    )
    if current is None:
        return panel({"expiries": list(map(str, choices))}, None, day)
    peers = _comparable_chains(available, current)
    raw = _chain_diagnostics(history, current, choices, peers)
    result = panel(raw, current, day, insufficient=len(peers) < _PCR_LOOKBACK)
    _add_metric_status(raw, result["status"] == "stale")
    return result
