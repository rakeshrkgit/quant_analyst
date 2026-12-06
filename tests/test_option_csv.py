from datetime import date, datetime
from pathlib import Path

import pytest

from research_engine.context_data import ContextStore
from research_engine.market_context import build_context
from research_engine.option_csv import read_chain
from scripts import market_context


def test_reads_duplicate_nse_headers_by_strike_side() -> None:
    source = [
        ",OI,CHNG IN OI,VOLUME,IV,LTP,STRIKE,LTP,IV,VOLUME,CHNG IN OI,OI,\n",
        ',"1,200",20,44,12.5,150.25,"25,600",140.25,-,31,-20,"1,100",\n',
    ]
    chain = read_chain(
        source,
        date(2026, 12, 1),
        datetime.fromisoformat("2026-11-27T15:30:00+05:30"),
        25607.20,
    )
    row = chain.strikes[0]
    assert (row.strike, row.call_oi, row.put_oi) == (25600, 1200, 1100)
    assert row.call_iv == 12.5 and row.put_iv is None
    assert row.call_price == 150.25 and row.put_price == 140.25
    assert not chain.synthetic and chain.session == date(2026, 11, 27)


def test_import_command_populates_options_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "options.csv"
    source.write_text(
        "OI,IV,LTP,STRIKE,LTP,IV,OI\n1200,12.5,150,25600,140,14.0,1100\n",
        encoding="utf-8",
    )
    database = tmp_path / "archive.sqlite3"
    stamp = "2026-11-27T15:30:00+05:30"
    monkeypatch.setattr(
        "sys.argv",
        [
            "market_context",
            "--database",
            str(database),
            "import-option-csv",
            str(source),
            "--expiry",
            "2026-12-01",
            "--observed-at",
            stamp,
            "--spot",
            "25607.2",
        ],
    )
    market_context.main()
    cutoff = datetime.fromisoformat(stamp)
    report = build_context(ContextStore(database).as_of(cutoff), cutoff)
    assert report["options"]["data"]["expiry"] == "2026-12-01"
    assert report["options"]["data"]["pcr"] == pytest.approx(1100 / 1200)


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        (["preamble", "OI,IV,LTP"], "no STRIKE column"),
        (["OI,IV,LTP,STRIKE,LTP,OI"], "IV and LTP column on each side"),
        (["OI,IV,LTP,STRIKE,LTP,IV,OI", "1200,12,150,25600"], "missing option columns"),
        (
            ["OI,IV,LTP,STRIKE,LTP,IV,OI", "oops,12,150,25600,140,14,1100"],
            "Invalid option-chain value",
        ),
        (
            ["OI,IV,LTP,STRIKE,LTP,IV,OI", "1200,NaN,150,25600,140,14,1100"],
            "finite nonnegative value",
        ),
        (
            ["OI,IV,LTP,STRIKE,LTP,IV,OI", "-1,12,150,25600,140,14,1100"],
            "finite nonnegative value",
        ),
    ],
)
def test_chain_import_rejects_malformed_source(rows: list[str], error: str) -> None:
    """Reject ambiguous column layouts and invalid numeric values."""
    with pytest.raises(ValueError, match=error):
        read_chain(
            rows,
            date(2026, 12, 1),
            datetime.fromisoformat("2026-11-27T10:00:00+00:00"),
            25600,
        )


def test_chain_import_skips_incomplete_strikes_and_footer() -> None:
    """Accept alternate strike headings and omit rows missing open interest."""
    chain = read_chain(
        [
            "NIFTY chain",
            "\ufeffOI,IV,LTP, strike price ,LTP,IV,OI",
            "",
            "1200,12,150,25600,140,14,1100",
            "—,13,140,25650,145,14,1000",
            "1200,13,135,25700,155,14,-",
            ",,,TOTALS,,,",
        ],
        date(2026, 12, 1),
        datetime.fromisoformat("2026-11-27T10:00:00+00:00"),
        25600,
    )
    assert [row.strike for row in chain.strikes] == [25600]
