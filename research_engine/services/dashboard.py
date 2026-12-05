"""Shared typed dashboard presentation and provider transforms."""

from collections.abc import Coroutine, Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field

from research_engine.mcp_client import NSEClient

Cell = str | float | int | bool | None
Row = dict[str, Cell]


class Widget(BaseModel):
    """One independently fetched table and optional chart."""

    rows: list[Row]
    as_of: str
    note: str = ""
    chart: Literal["breadth", "mood", "candles", "lines", "range"] | None = None
    failures: list[str] = Field(default_factory=list)


def table(
    records: Iterable[dict[str, Any]], fields: dict[str, str] | None = None
) -> list[Row]:
    """Project upstream rows to labeled scalar values."""
    return [
        {label: row.get(key) for key, label in fields.items()}
        if fields
        else {
            key: value
            for key, value in row.items()
            if value is None or isinstance(value, (str, int, float, bool))
        }
        for row in records
    ]


async def list_widget(
    client: NSEClient, tool: str, key: str, **arguments: Any
) -> Widget:
    """Preview a provider list without exposing the tool envelope."""
    item = await client.call(tool, **arguments)
    return Widget(
        rows=table(item.data.get(key, [])),
        as_of=item.data.get("date", item.retrieved_at),
    )


Widgets = dict[str, Coroutine[Any, Any, Widget]]
