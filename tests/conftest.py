"""Isolate test state and classify service-level integration modules."""

from pathlib import Path

import pytest

INTEGRATION_MODULES = {
    "test_api.py",
    "test_demo.py",
    "test_ledger.py",
    "test_market_context.py",
    "test_nse_dashboard.py",
    "test_option_csv.py",
    "test_pipeline.py",
    "test_reports.py",
    "test_research_desk.py",
    "test_run_store.py",
}


@pytest.fixture(autouse=True)
def research_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each test temporary storage and clear inherited provider settings."""
    monkeypatch.setenv("QUANT_RESEARCH_DB", str(tmp_path / "runs.sqlite3"))
    monkeypatch.delenv("QUANT_ENABLE_ONLINE_DATA", raising=False)
    monkeypatch.delenv("NSE_DASHBOARD_CONFIG", raising=False)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark integration modules before pytest selects a test lane."""
    for item in items:
        if item.path.name in INTEGRATION_MODULES:
            item.add_marker(pytest.mark.integration)
