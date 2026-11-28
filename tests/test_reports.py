from datetime import date
from pathlib import Path

from reports.export import write_reports
from research_engine.market_data import SYNTHETIC_BANNER, synthetic_market
from research_engine.pipeline import run_research


def test_reports_share_provenance_validation_and_uncertainty(tmp_path: Path) -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 320, 42)
    idea = "Buy NIFTY puts when EMA50 < EMA200; exit when EMA50 > EMA200"
    result = run_research(idea, market, tmp_path / "results.sqlite3")
    paths = write_reports(result, tmp_path / "reports")
    markdown = paths.markdown.read_text(encoding="utf-8")
    html = paths.html.read_text(encoding="utf-8")
    for output in (markdown, html):
        assert "Research output only. Not investment advice." in output
        assert SYNTHETIC_BANNER in output
        assert "MODELED OPTION PRICES - not historical quotes" in output
        assert "Data Sources" in output and "Limitations" in output
        assert "Walk-Forward Results" in output and "Out-of-Sample Results" in output
        assert "Bootstrap Results" in output and "95%" in output
        assert "NIFTY" in output
        assert "insufficient evidence" in output
        assert "not like-for-like" in output
    assert "Plotly.newPlot" in html
    assert "ema50 &lt; ema200" in html
    assert paths.pdf.read_bytes().startswith(b"%PDF-")
    assert paths.markdown.parent == paths.html.parent == paths.pdf.parent
