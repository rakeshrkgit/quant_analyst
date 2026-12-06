"""Import a locally saved NSE NIFTY option-chain CSV."""

from collections.abc import Iterable, Iterator
from csv import reader
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from research_engine.context_data import IST, Options, Strike, utc_key


def _number(value: str) -> Decimal | None:
    text = value.strip().replace(",", "")
    if text in {"", "-", "—"}:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation as error:
        raise ValueError(f"Invalid option-chain value {value!r}") from error
    if not number.is_finite() or number < 0:
        raise ValueError(f"Expected a finite nonnegative value, got {value!r}")
    return number


def _columns(rows: Iterator[list[str]]) -> tuple[int, dict[str, int], dict[str, int]]:
    for raw in rows:
        header = [" ".join(cell.strip("\ufeff ").upper().split()) for cell in raw]
        if "STRIKE" in header or "STRIKE PRICE" in header:
            break
    else:
        raise ValueError("The CSV has no STRIKE column")
    index = header.index("STRIKE" if "STRIKE" in header else "STRIKE PRICE")
    try:
        calls = {name: header.index(name, 0, index) for name in ("OI", "IV", "LTP")}
        puts = {name: header.index(name, index + 1) for name in ("OI", "IV", "LTP")}
    except ValueError as error:
        raise ValueError(
            "Expected an OI, IV and LTP column on each side of STRIKE"
        ) from error
    return index, calls, puts


def _option_values(
    row: list[str], calls: dict[str, int], puts: dict[str, int]
) -> dict[str, Decimal | None]:
    try:
        values = {
            f"{side}_{label}": _number(row[columns[name]])
            for side, columns in (("call", calls), ("put", puts))
            for name, label in (("OI", "oi"), ("IV", "iv"), ("LTP", "price"))
        }
    except IndexError as error:
        raise ValueError("A strike row is missing option columns") from error
    return values


def _strikes(
    rows: Iterator[list[str]], index: int, calls: dict[str, int], puts: dict[str, int]
) -> list[Strike]:
    strikes = []
    for row in rows:
        if len(row) <= index or row[index].strip().upper() in {
            "",
            "-",
            "TOTAL",
            "TOTALS",
        }:
            continue
        values = _option_values(row, calls, puts)
        if values["call_oi"] is None or values["put_oi"] is None:
            continue
        strikes.append(Strike.model_validate({"strike": _number(row[index]), **values}))
    return strikes


def read_chain(
    lines: Iterable[str], expiry: date, observed_at: datetime, spot: float
) -> Options:
    """Read both sides of the strike column and retain the source timestamp."""
    utc_key(observed_at)
    rows = reader(lines)
    index, calls, puts = _columns(rows)
    return Options(
        kind="options",
        expiry=expiry,
        observed_at=observed_at,
        spot=spot,
        session=observed_at.astimezone(IST).date(),
        provider="NSE option-chain CSV",
        synthetic=False,
        strikes=_strikes(rows, index, calls, puts),
    )
