"""Draw a paginated, self-contained PDF using the same report sections."""

from collections.abc import Sequence
from functools import lru_cache
from html import escape
from importlib import import_module
from importlib.resources import as_file, files
from pathlib import Path
from typing import Any

from reports.content import NOTICE, TITLE, Chart, Section

_WIDTH = 480
_HEIGHT = 136
_ACCENT = "#28678d"
_FONT = "ResearchSans"


@lru_cache(maxsize=1)
def _fonts() -> None:
    metrics = import_module("reportlab.pdfbase.pdfmetrics")
    ttfonts = import_module("reportlab.pdfbase.ttfonts")
    root = files("reportlab").joinpath("fonts")
    for suffix, source in (("", "Vera.ttf"), ("Bold", "VeraBd.ttf")):
        with as_file(root.joinpath(source)) as path:
            metrics.registerFont(ttfonts.TTFont(_FONT + suffix, str(path)))
    metrics.registerFontFamily(_FONT, normal=_FONT, bold=_FONT + "Bold")


def _bounds(values: Sequence[float]) -> tuple[float, float]:
    low, high = min(values), max(values)
    margin = (high - low) * 0.05 if high != low else max(abs(low) * 0.05, 0.01)
    return low - margin, high + margin


def _draw_paths(drawing: Any, chart: Chart, low: float, high: float) -> None:
    shapes = import_module("reportlab.graphics.shapes")
    colors = import_module("reportlab.lib.colors")
    for path in chart.paths[:24]:
        if len(path) > 1:
            coords = [
                (
                    34 + i * (_WIDTH - 46) / (len(path) - 1),
                    25 + (value - low) / (high - low) * (_HEIGHT - 46),
                )
                for i, value in enumerate(path)
            ]
            drawing.add(
                shapes.PolyLine(
                    coords,
                    strokeColor=colors.HexColor(_ACCENT),
                    strokeWidth=0.8 if len(chart.paths) > 1 else 1.4,
                )
            )


def _draw_axis_label(drawing: Any, chart: Chart, values: Sequence[float]) -> None:
    shapes = import_module("reportlab.graphics.shapes")
    colors = import_module("reportlab.lib.colors")
    label = f"{chart.y_axis}  |  observed range " + (
        f"{min(values):.1%} to {max(values):.1%}"
        if chart.percent
        else f"{min(values):.3g} to {max(values):.3g}"
    )
    drawing.add(
        shapes.String(
            34,
            8,
            label,
            fontSize=8,
            fontName=_FONT,
            fillColor=colors.HexColor("#254765"),
        )
    )


def _figure(chart: Chart) -> Any:
    shapes = import_module("reportlab.graphics.shapes")
    colors = import_module("reportlab.lib.colors")
    drawing = shapes.Drawing(_WIDTH, _HEIGHT)
    values = [value for path in chart.paths for value in path]
    if not values:
        drawing.add(
            shapes.String(
                0, _HEIGHT / 2, "No observations.", fontSize=9, fontName=_FONT
            )
        )
        return drawing
    drawing.add(
        shapes.Line(34, 24, _WIDTH - 12, 24, strokeColor=colors.HexColor("#a8bacb"))
    )
    low, high = _bounds(values)
    if chart.histogram:
        _histogram(drawing, values, low, high)
    else:
        _draw_paths(drawing, chart, low, high)
    _draw_axis_label(drawing, chart, values)
    return drawing


def _histogram(drawing: Any, values: Sequence[float], low: float, high: float) -> None:
    shapes = import_module("reportlab.graphics.shapes")
    colors = import_module("reportlab.lib.colors")
    counts = [0] * 16
    for value in values:
        index = min(15, int((value - low) / (high - low) * 16))
        counts[index] += 1
    width = (_WIDTH - 46) / len(counts)
    height = _HEIGHT - 46
    for index, count in enumerate(counts):
        drawing.add(
            shapes.Rect(
                34 + index * width,
                24,
                width - 1,
                height * count / max(counts),
                strokeColor=None,
                fillColor=colors.HexColor(_ACCENT),
            )
        )


def _footer(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFont(_FONT, 8)
    canvas.setFillColorRGB(0.2, 0.3, 0.4)
    canvas.drawString(58, 33, NOTICE)
    canvas.drawRightString(553, 33, str(doc.page))
    canvas.restoreState()


def _section_table(section: Section, body: Any, layout: Any, colors: Any) -> Any:
    cells = [
        [layout.Paragraph(escape(value), body) for value in row]
        for row in section.table
    ]
    table = layout.Table(
        cells,
        colWidths=[_WIDTH / len(cells[0])] * len(cells[0]),
        repeatRows=1,
        hAlign="LEFT",
    )
    table.setStyle(
        layout.TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e5eff8")),
                (
                    "LINEBELOW",
                    (0, 0),
                    (-1, -1),
                    0.25,
                    colors.HexColor("#c0cddb"),
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _story_sections(
    model: tuple[Section, ...], body: Any, heading: Any, layout: Any, colors: Any
) -> list[Any]:
    story: list[Any] = []
    for section in model:
        block = [layout.Paragraph(escape(section.title), heading)]
        for line in section.text:
            value = escape(line)
            if line.startswith(
                ("SYNTHETIC DATA", "MODELED OPTION PRICES", "OOS CONTAMINATED")
            ):
                value = f"<b>{value}</b>"
            block.append(layout.Paragraph(value, body))
        if section.table:
            block.append(_section_table(section, body, layout, colors))
        if section.chart:
            block.append(_figure(section.chart))
        story.append(layout.KeepTogether(block))
    return story


def write_pdf(path: Path, model: tuple[Section, ...]) -> None:
    """Write readable tables, vector charts and a footer on each page."""
    _fonts()
    layout = import_module("reportlab.platypus")
    colors = import_module("reportlab.lib.colors")
    style_api = import_module("reportlab.lib.styles")
    styles = style_api.getSampleStyleSheet()
    body = styles["BodyText"]
    body.fontName = _FONT
    body.spaceAfter = 6
    heading = styles["Heading2"]
    heading.fontName = _FONT + "Bold"
    heading.textColor = colors.HexColor("#133d5a")
    styles["Title"].fontName = _FONT + "Bold"
    story = [layout.Paragraph(TITLE, styles["Title"]), layout.Paragraph(NOTICE, body)]
    story.extend(_story_sections(model, body, heading, layout, colors))
    doc = layout.SimpleDocTemplate(
        str(path),
        leftMargin=58,
        rightMargin=58,
        topMargin=42,
        bottomMargin=52,
        title=TITLE,
    )
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
