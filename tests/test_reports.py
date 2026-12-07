from dataclasses import replace
from datetime import date
from pathlib import Path

from dsl.risk import Execution, Risk
from reports.content import sections
from reports.export import SYNTHETIC_REPORT_MARKER, write_reports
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
        assert "Parameter Sensitivity" in output and "0.9x" in output
        assert "Backtest Integrity" in output and "Point-in-time" in output
        assert "Historical expected shortfall" in output
        assert "Signal Audit" in output and "Conflicting rule flags" in output
        assert "NIFTY" in output
        assert "insufficient evidence" in output
        assert "not like-for-like" in output
    assert "Plotly.newPlot" in html
    assert "ema50 &lt; ema200" in html
    assert paths.pdf.read_bytes().startswith(b"%PDF-")
    assert paths.markdown.parent == paths.html.parent == paths.pdf.parent
    assert paths.markdown.with_name(SYNTHETIC_REPORT_MARKER).is_file()
    rows = paths.markdown.with_suffix(".csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].split(",")[-2:] == ["ema200", "ema50"]
    assert len(rows) == 1 + result.development_end
    assert rows[-1].startswith(str(market.dates[result.development_end - 1]))


def test_same_close_report_counts_loss_on_first_session(tmp_path: Path) -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 30, 42)
    result = run_research(
        "EMA9 > EMA25",
        market,
        tmp_path / "runs.sqlite3",
        risk_settings=Risk(execution=Execution(entry_fill="same_bar_close")),
    )
    result = replace(
        result, development=replace(result.development, equity=(0.75,) * 21)
    )
    report = {section.title: section for section in sections(result)}
    chart = report["Drawdown Analysis"].chart
    assert chart is not None and chart.paths[0][0] == 0.25
    assert "12.50%" in report["Historical Tail Risk"].text[0]
