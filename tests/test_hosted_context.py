from asyncio import run
from datetime import date, datetime, timezone
from pathlib import Path
from threading import Event

import pytest

from research_engine.context_data import ContextStore, ExchangeBreadth
from research_engine.nse_data import fetch_breadth
from ui.app import create_app


def test_hosted_refresh_archives_only_the_matching_completed_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from research_engine import context_refresh

    now = datetime(2026, 12, 12, 9, tzinfo=timezone.utc)
    completed = date(2026, 12, 10)
    attempts: list[date] = []

    def breadth(session: date) -> ExchangeBreadth:
        attempts.append(session)
        return fetch_breadth(
            session,
            lambda _: {
                "date": str(completed),
                "advances": 4,
                "declines": 5,
                "unchanged": 1,
                "total_stocks": 10,
            },
            lambda: now,
        )

    store = ContextStore(tmp_path / "context.sqlite3")
    monkeypatch.setattr(context_refresh, "fetch_breadth", breadth)
    monkeypatch.setattr(context_refresh, "refresh_prices", lambda *_: None)
    context_refresh.refresh_live_context(store, now)
    assert attempts == [date(2026, 12, 11), completed]
    assert not store.as_of(datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    (observation,) = store.as_of(now)
    assert observation.session == completed and not observation.synthetic


@pytest.mark.parametrize("offline", [False, True])
def test_render_starts_background_refresh_only_in_live_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, offline: bool
) -> None:
    monkeypatch.setenv("RENDER", "true")
    called = Event()
    monkeypatch.setattr("ui.context.refresh_live_context", lambda *_: called.set())
    app = create_app(storage=tmp_path / "fresh.sqlite3", offline=offline)

    async def startup() -> None:
        async with app.router.lifespan_context(app):
            assert called.wait(0.2 if offline else 5) is not offline

    run(startup())
