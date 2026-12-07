"""Export a shared report to Markdown, self-contained HTML and PDF."""

from dataclasses import dataclass
from html import escape
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from reports.content import NOTICE, TITLE, Chart, Section, sections
from reports.integrity import development_trace, write_signal_audit
from reports.pdf import write_pdf
from research_engine.pipeline import Research

SYNTHETIC_REPORT_MARKER = ".synthetic"

_HTML_STYLE = """
:root{color-scheme:light;font-family:system-ui,sans-serif;color:#172436;background:#eef3f8}
body{margin:0}main{max-width:960px;margin:auto;padding:28px 28px 64px}
header{border-bottom:1px solid #cad6e3;padding-bottom:16px;margin-bottom:20px}
h1{font-size:clamp(2rem,5vw,3.5rem);line-height:1.05;letter-spacing:-.055em;margin:16px 0}
h2{font-size:1.24rem;color:#133d5a;margin:0 0 12px}
section{background:#fff;border:1px solid #dce5ee;padding:18px 22px;margin:13px 0;border-radius:10px}
p{margin:.55em 0;line-height:1.52;overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:8px;text-align:left;border-bottom:1px solid #e0e8f1}
th{color:#173e5a;background:#ecf3f9}.table-wrap{overflow-x:auto}
.banner{background:#fff2d3;padding:8px 12px;border-left:3px solid #ad7616;font-weight:600}
@media(max-width:540px){main{padding:14px}section{padding:12px}}
"""


@dataclass(frozen=True)
class ReportPaths:
    """Paths to the three complete research exports."""

    markdown: Path
    html: Path
    pdf: Path
    audit: Path


def _warning(value: str) -> bool:
    return value.startswith(
        ("SYNTHETIC DATA", "MODELED OPTION PRICES", "OOS CONTAMINATED")
    )


def _md_text(text: str) -> str:
    return escape(" ".join(text.split())).replace("|", r"\|")


def _markdown_table(table: tuple[tuple[str, ...], ...]) -> list[str]:
    parts: list[str] = []
    for index, row in enumerate(table):
        parts.append("| " + " | ".join(map(_md_text, row)) + " |")
        if index == 0:
            parts.append("| " + " | ".join(["---"] * len(row)) + " |")
    return parts


def _markdown(model: tuple[Section, ...]) -> str:
    parts = [
        "---",
        "type: Research Report",
        f"title: {TITLE}",
        "---",
        f"# {TITLE}",
        "",
        NOTICE,
    ]
    for section in model:
        parts.extend(("", f"## {section.title}", ""))
        parts.extend(
            f"> **{_md_text(text)}**" if _warning(text) else _md_text(text) + "\n"
            for text in section.text
        )
        if section.table:
            parts.extend(_markdown_table(section.table))
        if section.chart:
            parts.append("[Open the interactive chart](report.html)")
    return "\n".join(parts) + "\n"


def _plot_paths(figure: Any, chart: Chart) -> None:
    for index, path in enumerate(chart.paths):
        if chart.histogram:
            figure.add_histogram(x=path, marker_color="#28678d")
        else:
            figure.add_scatter(
                x=chart.x,
                y=path,
                mode="lines",
                showlegend=False,
                line={"width": 1 if len(chart.paths) > 1 else 2, "color": "#28678d"},
                opacity=0.17 if len(chart.paths) > 1 else 1,
                name=f"Path {index + 1}",
            )


def _plot(chart: Chart, bundle: bool) -> str:
    go = import_module("plotly.graph_objects")
    figure = go.Figure()
    _plot_paths(figure, chart)
    figure.update_layout(
        template="plotly_white",
        height=340,
        margin={"l": 52, "r": 24, "t": 20, "b": 44},
        yaxis_title="Count" if chart.histogram else chart.y_axis,
        xaxis_title=chart.y_axis if chart.histogram else None,
    )
    if chart.percent:
        (figure.update_xaxes if chart.histogram else figure.update_yaxes)(
            tickformat=".0%"
        )
    return str(
        figure.to_html(
            full_html=False, include_plotlyjs=bundle, config={"responsive": True}
        )
    )


def _html_table(table: tuple[tuple[str, ...], ...]) -> str:
    def row(values: tuple[str, ...], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{escape(v)}</{tag}>" for v in values) + "</tr>"

    return (
        '<div class="table-wrap"><table><thead>'
        + row(table[0], "th")
        + "</thead><tbody>"
        + "".join(row(values, "td") for values in table[1:])
        + "</tbody></table></div>"
    )


def _html_chart(chart: Chart, bundle: bool) -> tuple[str, bool]:
    if any(chart.paths):
        return _plot(chart, bundle), False
    return "<p>No observations.</p>", bundle


def _html(model: tuple[Section, ...]) -> str:
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>{TITLE}</title><style>{_HTML_STYLE}</style></head><body><main>",
        f"<header><h1>{TITLE}</h1><p>{NOTICE}</p></header>",
    ]
    bundle = True
    for section in model:
        parts.append(f"<section><h2>{escape(section.title)}</h2>")
        for line in section.text:
            css = ' class="banner"' if _warning(line) else ""
            parts.append(f"<p{css}>{escape(line)}</p>")
        if section.table:
            parts.append(_html_table(section.table))
        chart = section.chart
        if chart is not None:
            rendered, bundle = _html_chart(chart, bundle)
            parts.append(rendered)
        parts.append("</section>")
    parts.append("</main></body></html>")
    return "\n".join(parts)


def write_reports(result: Research, root: Path) -> ReportPaths:
    """Generate all formats before exposing the run's report directory."""
    root.mkdir(parents=True, exist_ok=True)
    destination = root / f"run-{result.run_id}"
    with TemporaryDirectory(dir=root) as tmp:
        source = Path(tmp) / "report"
        source.mkdir()
        trace = development_trace(result)
        model = sections(result, trace)
        (source / "report.md").write_text(_markdown(model), encoding="utf-8")
        (source / "report.html").write_text(_html(model), encoding="utf-8")
        write_pdf(source / "report.pdf", model)
        write_signal_audit(source / "report.csv", result, trace)
        if result.market.synthetic:
            (source / SYNTHETIC_REPORT_MARKER).touch()
        source.rename(destination)
    return ReportPaths(
        destination / "report.md",
        destination / "report.html",
        destination / "report.pdf",
        destination / "report.csv",
    )
