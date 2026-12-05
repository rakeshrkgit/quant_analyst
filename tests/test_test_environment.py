from os import environ
from pathlib import Path

from research_engine.service import research_storage


def test_default_storage_and_provider_environment_are_isolated(tmp_path: Path) -> None:
    """A test receives private workspace storage and opts into providers explicitly."""
    assert research_storage().parent == tmp_path
    assert "QUANT_ENABLE_ONLINE_DATA" not in environ
    assert "NSE_DASHBOARD_CONFIG" not in environ
