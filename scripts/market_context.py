"""Refresh, import or replay the NIFTY Market Context Monitor."""

import json
from argparse import ArgumentParser, Namespace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import sleep
from typing import Any

from reports.content import markdown_heading
from research_engine.context_data import (
    IST,
    ContextStore,
    Prices,
    parse_import,
    utc_key,
)
from research_engine.market_context import SECTORS, build_context
from research_engine.market_data import SYNTHETIC_BANNER, YahooProvider
from research_engine.nse_data import fetch_breadth
from research_engine.option_csv import read_chain
from research_engine.service import DEFAULT_OUTPUT, research_storage
from scripts.universe_study import UNIVERSE

PANELS = ("nifty", "options", "flows", "breadth", "exchange_breadth", "rotation")


def _refresh_symbol(
    provider: YahooProvider, store: ContextStore, symbol: str, end: date
) -> None:
    for attempt in range(2):
        try:
            market = provider.fetch_range(symbol, end - timedelta(days=135), end)
            row = Prices(
                kind="prices",
                symbol=symbol,
                provider=market.provider,
                synthetic=False,
                session=market.dates[-1],
                adjustment=market.adjustment,
                observed_at=datetime.now(timezone.utc),
                closes={
                    day: bar.close
                    for day, bar in zip(market.dates, market.bars, strict=True)
                },
            )
            store.insert([row])
            print(f"{symbol}: {row.session} captured at {row.observed_at.isoformat()}")
            break
        except (ValueError, OSError) as error:
            if attempt:
                print(f"{symbol}: refresh unavailable ({error})")
            else:
                sleep(1)


def _refresh(store: ContextStore, end: date) -> None:
    provider = YahooProvider()
    if end > datetime.now(IST).date():
        raise ValueError("The exclusive end date must be today or earlier in India")
    for symbol in ("NIFTY", *UNIVERSE, *SECTORS.values()):
        _refresh_symbol(provider, store, symbol, end)
        sleep(0.25)


def _rotation_lines(data: dict[str, Any]) -> list[str]:
    return [
        f"- {r['sector']} ({r['status']}): "
        + ", ".join(
            f"{label} {r[key]:+.2%}" if r[key] is not None else f"{label} unavailable"
            for key, label in (
                ("five_sessions", "five sessions"),
                ("completed_week", "completed week"),
            )
        )
        for r in data["sectors"]
    ]


def _options_lines(data: dict[str, Any]) -> list[str]:
    if "expiry" not in data:
        return []
    return [
        f"Expiry {data['expiry']}, PCR {data['pcr']}, changes {data['pcr_1']} / {data['pcr_5']} "
        f"over 1 / 5 comparable observations, percentile {data['pcr_percentile']}.",
        f"ATM IV {data['iv']['atm_pct']}%, put minus call skew {data['skew_pp']} pp. "
        f"Max pain {data['max_pain']}, near-spot OI share {data['near_spot_oi_fraction']}.",
        "See JSON for expiry term, per-strike OI and premium changes. OI is a positioning proxy.",
    ]


def _flow_lines(data: Any) -> list[str]:
    return [
        f"{r['source']['provider']} · {r['source']['session']} · {r['status']} · "
        f"{r['data']['segment']} ({r['data']['unit']}, {r['data']['publication']}): "
        f"FII {r['data']['fii']}, DII {r['data']['dii']}; 5 observations "
        f"{r['data']['fii_5']} / {r['data']['dii_5']}; streaks "
        f"{r['data']['fii_streak']} / {r['data']['dii_streak']}."
        for r in data
    ]


def _summary(panel: str, data: Any) -> list[str]:
    if not data:
        return []
    if panel == "nifty":
        return [
            f"Close {data['close']:.2f}, daily return {data['daily_return']:+.2%}.",
            data["adjustment"],
        ]
    if panel == "options":
        return _options_lines(data)
    if panel == "flows":
        return _flow_lines(data)
    if panel == "breadth":
        return [
            f"{data['universe']}: {data['up']} up / {data['down']} down / {data['unchanged']} unchanged; "
            f"coverage {data['covered']}/{data['members']}; advance/decline ratio {data['ratio']}."
        ]
    if panel == "exchange_breadth":
        return [
            f"NSE exchange-wide: {data['advances']} up / {data['declines']} down / "
            f"{data['unchanged']} unchanged across {data['total_stocks']} stocks. "
            f"Advance/decline ratio: {data['ratio']}."
        ]
    return _rotation_lines(data) if panel == "rotation" else []


def _panel_lines(report: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for panel in PANELS:
        result = report[panel]
        lines.extend(
            (
                f"## {panel.replace('_', ' ').title()}",
                "",
                f"Status: {result['status']}.",
            )
        )
        if result["source"]:
            source = result["source"]
            lines.append(
                f"Source: {source['provider']}, session {source['session']}, observed {source['observed_at']}."
            )
        lines.extend((*_summary(panel, result["data"]), ""))

    return lines


def _alert_lines(report: dict[str, Any]) -> list[str]:
    lines = ["## Research alerts", ""]
    lines.extend(
        f"- {alert['severity'].title()} · {alert['metric']}: {alert['value']:.4g} "
        f"({alert['comparison']}). {alert['provider']}, {alert['session']}, "
        f"observed {alert['observed_at']}."
        for alert in report["alerts"]
    )
    if not report["alerts"]:
        lines.append("No alert met its evidence threshold.")
    return lines


_BRIEF_FOOTER = (
    "",
    "Unavailable comparisons are null in the JSON. OI and max pain are descriptive proxies. "
    "Dealer gamma is unavailable.",
    "",
    "[Replay inputs and full diagnostics](context.json)",
)


def write_context(report: dict[str, Any], output: Path) -> Path:
    """Write matching Markdown and replayable JSON artifacts."""
    output.mkdir(parents=True, exist_ok=True)
    lines = [
        *markdown_heading(
            '"NIFTY Market Context Monitor"',
            "NIFTY Market Context Monitor",
            kind="Research Brief",
        ),
        f"As of {report['as_of']}.",
        "",
    ]
    if report["synthetic"]:
        lines.extend((f"**{SYNTHETIC_BANNER}**", ""))
    lines.extend(_panel_lines(report))
    lines.extend(_alert_lines(report))
    lines.extend(_BRIEF_FOOTER)
    (output / "context.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    path = output / "brief.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _parser() -> ArgumentParser:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=research_storage())
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("import").add_argument("input", type=Path)
    chain = commands.add_parser(
        "import-option-csv", help="Archive a locally downloaded NIFTY option chain."
    )
    chain.add_argument("input", type=Path)
    chain.add_argument("--expiry", type=date.fromisoformat, required=True)
    chain.add_argument("--observed-at", type=datetime.fromisoformat, required=True)
    chain.add_argument("--spot", type=float, required=True)
    commands.add_parser("refresh-prices").add_argument(
        "--end-date", type=date.fromisoformat
    )
    commands.add_parser("refresh-nse").add_argument(
        "--session", type=date.fromisoformat, required=True
    )
    brief = commands.add_parser("brief")
    brief.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    brief.add_argument("--expiry", type=date.fromisoformat)
    brief.add_argument("--synthetic", action="store_true")
    replay = commands.add_parser("replay")
    replay.add_argument("input", type=Path)
    for command in (brief, replay):
        command.add_argument("--output", type=Path)

    return parser


def _import_option_csv(store: ContextStore, args: Namespace) -> None:
    with args.input.open(encoding="utf-8-sig", newline="") as file:
        snapshot_chain = read_chain(file, args.expiry, args.observed_at, args.spot)
    print(
        f"Imported {store.insert([snapshot_chain])} option snapshots "
        f"({len(snapshot_chain.strikes)} strikes)"
    )


def _archive_command(args: Namespace) -> dict[str, Any] | None:
    store = ContextStore(args.database)
    if args.command == "import":
        print(
            f"Imported {store.insert(parse_import(json.loads(args.input.read_text(encoding='utf-8'))))} records"
        )
        return None
    if args.command == "import-option-csv":
        _import_option_csv(store, args)
        return None
    if args.command == "refresh-prices":
        _refresh(store, args.end_date or datetime.now(IST).date())
        return None
    if args.command == "refresh-nse":
        observation = fetch_breadth(args.session)
        store.insert([observation])
        print(
            f"Archived NSE exchange breadth for {observation.session} at {observation.observed_at.isoformat()}"
        )
        return None
    utc_key(args.as_of)
    return build_context(
        store.as_of(args.as_of, synthetic=args.synthetic),
        args.as_of,
        args.expiry,
        synthetic=args.synthetic,
    )


def _replay(source: Path) -> dict[str, Any]:
    snapshot = json.loads(source.read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(snapshot["as_of"])
    expiry = snapshot["requested_expiry"]
    return build_context(
        parse_import(snapshot["inputs"]),
        cutoff,
        date.fromisoformat(expiry) if expiry else None,
        synthetic=snapshot["synthetic"],
    )


def main() -> None:
    """Run the explicit refresh, import, brief or offline replay command."""
    parser = _parser()
    args = parser.parse_args()
    report: dict[str, Any] | None
    try:
        if args.command == "replay":
            report = _replay(args.input)
        else:
            report = _archive_command(args)
            if report is None:
                return
        mode = "synthetic" if report["synthetic"] else "market"
        stamp = datetime.fromisoformat(report["as_of"]).strftime("%Y%m%dT%H%M%S%fZ")
        folder = f"{stamp}-{report['requested_expiry'] or 'auto'}-{mode}"
        print(
            write_context(
                report, args.output or DEFAULT_OUTPUT / "market-context" / folder
            )
        )
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
