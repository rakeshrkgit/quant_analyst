"""Capture completed market observations for the context archive."""

from datetime import date, datetime, timedelta, timezone
from logging import getLogger
from time import sleep

from research_engine.context_data import IST, ContextStore, Prices
from research_engine.market_context import SECTORS
from research_engine.market_data import YahooProvider
from research_engine.nse_data import fetch_breadth
from scripts.universe_study import UNIVERSE

_BREADTH_LOOKBACK_DAYS = 7
_LOG = getLogger(__name__)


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


def refresh_prices(store: ContextStore, end: date) -> None:
    """Archive real adjusted closes through the exclusive end date."""
    provider = YahooProvider()
    if end > datetime.now(IST).date():
        raise ValueError("The exclusive end date must be today or earlier in India")
    for symbol in ("NIFTY", *UNIVERSE, *SECTORS.values()):
        _refresh_symbol(provider, store, symbol, end)
        sleep(0.25)


def refresh_live_context(store: ContextStore, now: datetime) -> None:
    """Collect independent real feeds using the last completed market sessions."""
    today = now.astimezone(IST).date()
    for offset in range(1, _BREADTH_LOOKBACK_DAYS + 1):
        try:
            observation = fetch_breadth(today - timedelta(days=offset))
        except (OSError, ValueError) as error:
            _LOG.info(
                "NSE breadth refresh rejected a session (%s)", type(error).__name__
            )
            continue
        store.insert([observation])
        break
    else:
        _LOG.warning("No completed NSE breadth session was available")
    refresh_prices(store, today)
