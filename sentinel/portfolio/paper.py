"""Paper portfolios: simulated money, one JSON file per book, never the real journal.

A book (``deepseek``, ``luna``, ``haiku``...) starts with cash in USDT and the BTC price of
that moment, for the hold-BTC baseline. Code sets every fill: the exchange price at the
time of the trade and a fee of ``FEE`` on each side, so the model cannot pick its price.
Each ``status`` saves a value point; the report's worst drop is read from those points.

Floats, unlike the real journal: these are simulated amounts, rounded for display.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sentinel.config import get_settings
from sentinel.data import cmc, exchange

FEE = 0.001  # 0.1 % a side, a spot taker fee without discounts
TOP = 50  # buys only among the top coins by market cap
BOOK = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")


class PaperError(RuntimeError):
    """A paper trade or book the code refuses (no book, too little cash, not top 50)."""


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _path(book: str) -> Path:
    # The name becomes a file name, so only plain names pass.
    if not BOOK.fullmatch(book):
        raise PaperError(f"bad book name {book!r}: lowercase letters, digits and -")
    return get_settings().paper_dir / f"{book}.json"


def load(book: str) -> dict[str, Any]:
    path = _path(book)
    if not path.exists():
        raise PaperError(f"no paper book {book!r}; run: sentinel paper start --book {book}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PaperError(f"paper book {book!r} is not valid JSON: {exc}") from exc


# shortcut: no lock, so two writers of one book at the same moment keep only the later
# write; each book has one scheduled writer. Add a lock file if books get more writers.
def _save(state: dict[str, Any]) -> None:
    path = _path(state["book"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(path)  # atomic, so a crash never leaves half a book


def price(symbol: str) -> float:
    # shortcut: candles are cached for 5 minutes, so a fill can be up to 5 minutes old;
    # read uncached if trades start to cluster within minutes.
    return exchange.candles(symbol, "1h", 2).price


def start(book: str, usdt: float) -> dict[str, Any]:
    if _path(book).exists():
        raise PaperError(f"paper book {book!r} exists; start a new run under a new name")
    state = {
        "book": book,
        "start": {"ts": _now(), "usdt": usdt, "btc_price": price("BTC")},
        "cash": usdt,
        "positions": {},
        "trades": [],
        "marks": [],
    }
    _save(state)
    return state


def buy(book: str, symbol: str, usdt: float, note: str) -> dict[str, Any]:
    """Spend ``usdt`` of cash, fee included, on ``symbol`` at its exchange price."""
    state, symbol = load(book), symbol.upper()
    if usdt > state["cash"] + 1e-9:
        raise PaperError(f"cash is {state['cash']:.2f} USDT, cannot spend {usdt:.2f}")
    if symbol not in {c.symbol for c in cmc.listings(TOP)}:
        raise PaperError(f"{symbol} is not in the top {TOP} by market cap")
    fill, fee = price(symbol), usdt * FEE
    qty = (usdt - fee) / fill
    held = state["positions"].setdefault(symbol, {"qty": 0.0, "cost": 0.0})
    held["qty"] += qty
    held["cost"] += usdt
    state["cash"] -= usdt
    trade = {"ts": _now(), "side": "BUY", "symbol": symbol, "qty": qty, "price": fill}
    trade |= {"usdt": usdt, "fee": fee, "note": note}
    state["trades"].append(trade)
    _save(state)
    return trade


def sell(book: str, symbol: str, pct: float, note: str) -> dict[str, Any]:
    """Sell ``pct`` percent of the position at its exchange price; the fee comes off."""
    state, symbol = load(book), symbol.upper()
    held = state["positions"].get(symbol)
    if held is None:
        raise PaperError(f"no {symbol} in paper book {book!r}")
    share = pct / 100
    qty, cost = held["qty"] * share, held["cost"] * share
    fill = price(symbol)
    fee = qty * fill * FEE
    proceeds = qty * fill - fee
    pnl = proceeds - cost
    if pct >= 100:
        del state["positions"][symbol]
    else:
        held["qty"] -= qty
        held["cost"] -= cost
    state["cash"] += proceeds
    trade = {"ts": _now(), "side": "SELL", "symbol": symbol, "qty": qty, "price": fill}
    trade |= {"usdt": proceeds, "fee": fee, "pnl": pnl, "pnl_pct": pnl / cost * 100}
    trade["note"] = note
    state["trades"].append(trade)
    _save(state)
    return trade


def _btc_hold(state: dict[str, Any], btc_price: float) -> float:
    """What the starting cash would be worth, bought into BTC at the start (fee paid)."""
    start = state["start"]
    return start["usdt"] * (1 - FEE) / start["btc_price"] * btc_price


def status(book: str) -> dict[str, Any]:
    """Value at exchange prices now, saved as a value point for the worst drop. Each
    position carries its latest buy's note: the plan (stop, next step, exit) the next run
    must see."""
    state = load(book)
    notes = {t["symbol"]: t["note"] for t in state["trades"] if t["side"] == "BUY"}
    positions = []
    for symbol, held in state["positions"].items():
        now = price(symbol)
        value = held["qty"] * now
        pnl_pct = (value / held["cost"] - 1) * 100
        positions.append(
            {
                "symbol": symbol,
                **held,
                "price": now,
                "value": value,
                "pnl_pct": pnl_pct,
                "note": notes.get(symbol, ""),
            }
        )
    btc = price("BTC")
    value = state["cash"] + sum(p["value"] for p in positions)
    state["marks"].append({"ts": _now(), "value": value, "btc_price": btc})
    _save(state)
    return {
        "book": book,
        "since": state["start"]["ts"],
        "start_usdt": state["start"]["usdt"],
        "value": value,
        "cash": state["cash"],
        "btc_hold": _btc_hold(state, btc),
        "positions": sorted(positions, key=lambda p: -p["value"]),
    }


def _worst_drop(values: list[float]) -> float:
    """Largest fall from a high to a later low, in percent (0 or negative)."""
    high, worst = values[0], 0.0
    for value in values:
        high = max(high, value)
        worst = min(worst, (value / high - 1) * 100)
    return worst if worst <= -0.05 else 0.0  # fees alone would print as -0.0 %


def report(book: str, days: int) -> dict[str, Any]:
    """Every number of the weekly report; ``status`` first, so now is a value point too."""
    now = status(book)
    state = load(book)
    start = state["start"]
    cutoff = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # The value at the window's start: the last point before it, else the starting cash.
    before = [m["value"] for m in state["marks"] if m["ts"] <= cutoff]
    then = before[-1] if before else start["usdt"]
    trades = [t for t in state["trades"] if t["ts"] > cutoff]
    closed = [t for t in trades if t["side"] == "SELL"]
    points = [start["usdt"], *(m["value"] for m in state["marks"])]
    btc_points = [_btc_hold(state, start["btc_price"])]
    btc_points += [_btc_hold(state, m["btc_price"]) for m in state["marks"]]
    return {
        **now,
        "days": days,
        "change_pct": (now["value"] / then - 1) * 100,
        "total_pct": (now["value"] / start["usdt"] - 1) * 100,
        "btc_hold_pct": (now["btc_hold"] / start["usdt"] - 1) * 100,
        "worst_drop_pct": _worst_drop(points),
        "btc_worst_drop_pct": _worst_drop(btc_points),
        "points": len(state["marks"]),
        "buys": len(trades) - len(closed),
        "sells": len(closed),
        "fees": sum(t["fee"] for t in trades),
        "closed_pnl": sum(t["pnl"] for t in closed),
        "best": max(closed, key=lambda t: t["pnl"], default=None),
        "worst": min(closed, key=lambda t: t["pnl"], default=None),
        "trades": trades,
    }
