"""``View`` and the number and text formats every command group shares."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sentinel.portfolio import service

TELEGRAM_MAX_LINES = 5
NO_REPLY = "NO_REPLY"  # OpenClaw's silent token: an automation run that prints it sends nothing


@dataclass(frozen=True)
class View:
    data: dict[str, Any]
    text: str


def _usd(value: float | None) -> str:
    if value is None:
        return "?"
    if value >= 1000:
        return f"${value:,.0f}"
    if value >= 1:
        return f"${value:,.2f}"
    return f"${service.plain(Decimal(f'{value:.4g}'))}"  # .4g alone gives 1.234e-05


def _num(value: Decimal) -> float:
    # The journal already rounds to 10 decimals, so a float keeps every digit that matters.
    return float(value)


def _signed_usd(value: float) -> str:
    return ("-" if value < 0 else "+") + _usd(abs(value))


def _signed_cents(value: float) -> str:
    """Paper money: always cents, unlike ``_signed_usd``, whose small values are prices."""
    value = round(value, 2) or 0.0
    return ("-" if value < 0 else "+") + f"${abs(value):,.2f}"


def _pct(value: float) -> str:
    return f"{round(value, 1) or 0.0:+.1f}%"  # or 0.0: a tiny loss shows +0.0%, not -0.0%


def _pct_or(value: float | None) -> str:
    return "?" if value is None else _pct(value)


def _side(above: bool | None) -> str:
    return "?" if above is None else ("above" if above else "below")


def _short(text: str, width: int = 90) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _lines(lines: list[str]) -> str:
    return "\n".join(lines[:TELEGRAM_MAX_LINES])
