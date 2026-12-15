"""Money commands: the trade journal, its summary and the paper books."""

from __future__ import annotations

import logging
from typing import Any

from sentinel.data import SourceError, exchange
from sentinel.portfolio import service
from sentinel.signals.snapshot import rounded, sig
from sentinel.views.common import (
    View,
    _lines,
    _num,
    _pct,
    _short,
    _signed_cents,
    _signed_usd,
    _usd,
)

log = logging.getLogger(__name__)


def trade_added(result: dict[str, Any]) -> View:
    """The journalled trade and the position it left."""
    position = result["position"]
    data: dict[str, Any] = {
        "trade_id": result["trade_id"],
        "symbol": result["symbol"],
        "side": result["side"],
        "qty": _num(result["qty"]),
        "price": _num(result["price"]),
        "fee": _num(result["fee"]),
        "position": {"qty": _num(position.qty), "avg_price": _num(position.avg_price)},
    }
    qty = service.plain(result["qty"])
    line = f"{result['side']} {qty} {result['symbol']} at {_usd(data['price'])}."
    if result["realised_pnl"] is not None:
        data["realised_pnl"] = _num(result["realised_pnl"])
        line += f" Realised {_signed_usd(data['realised_pnl'])}."
    if position.qty > 0:
        line += f" Now {service.plain(position.qty)} at avg {_usd(data['position']['avg_price'])}."
    else:
        line += " Position closed."
    return View(data, line)


def baseline_set(result: dict[str, Any]) -> View:
    data: dict[str, Any] = {
        "baseline_usdt": _num(result["baseline_usdt"]),
        "since": result["since"],
    }
    text = f"Starting cash set to {_usd(data['baseline_usdt'])}."
    if "replaced" in result:
        old = result["replaced"]
        data["replaced"] = {"baseline_usdt": _num(old["baseline_usdt"]), "since": old["since"]}
        text += f" Was {_usd(data['replaced']['baseline_usdt'])} since {old['since']}."
    return View(data, text)


def paper_started(state: dict[str, Any]) -> View:
    start = state["start"]
    text = (
        f"Paper book {state['book']} started with {_usd(start['usdt'])}, "
        f"BTC at {_usd(start['btc_price'])}."
    )
    return View({"book": state["book"], **start}, text)


def paper_traded(trade: dict[str, Any]) -> View:
    data = {
        k: round(v, 2) if k in ("usdt", "fee", "pnl", "pnl_pct") else v for k, v in trade.items()
    }
    data["qty"], data["price"] = sig(trade["qty"]), sig(trade["price"])
    text = f"Paper {trade['side']} {data['qty']} {trade['symbol']} at {_usd(trade['price'])}"
    if trade["side"] == "SELL":
        text += f": {_signed_cents(trade['pnl'])} ({_pct(trade['pnl_pct'])})"
    return View(data, text + f", fee ${trade['fee']:.2f}.")


def _paper_position(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": p["symbol"],
        "qty": sig(p["qty"]),
        "cost": round(p["cost"], 2),
        "price": sig(p["price"]),
        "value": round(p["value"], 2),
        "pnl_pct": round(p["pnl_pct"], 2),
        "note": p["note"],
    }


def _paper_numbers(state: dict[str, Any]) -> dict[str, Any]:
    """The plain fields (money rounded to cents), plus the open positions."""
    data = {
        k: round(v, 2) if isinstance(v, float) else v
        for k, v in state.items()
        if not isinstance(v, (list, dict)) and v is not None
    }
    return data | {"positions": [_paper_position(p) for p in state["positions"]]}


def _paper_open(positions: list[dict[str, Any]]) -> str:
    return ", ".join(f"{p['symbol']} {_usd(p['value'])} ({_pct(p['pnl_pct'])})" for p in positions)


def paper_status(state: dict[str, Any]) -> View:
    total = _pct((state["value"] / state["start_usdt"] - 1) * 100)
    lines = [
        f"Paper {state['book']}: {_usd(state['value'])} ({total} since {state['since'][:10]}), "
        f"BTC hold {_usd(state['btc_hold'])}",
        f"Open: {_paper_open(state['positions']) or 'none'}; cash {_usd(state['cash'])}",
    ]
    return View(_paper_numbers(state), "\n".join(lines))


def _paper_trade_line(label: str, trade: dict[str, Any] | None) -> str:
    if trade is None:
        return f"{label}: none closed"
    reason = f": {_short(trade['note'], 60)}" if trade.get("note") else ""
    pnl = f"{_signed_cents(trade['pnl'])} ({_pct(trade['pnl_pct'])})"
    return f"{label}: {trade['symbol']} {pnl}{reason}"


def paper_report(report: dict[str, Any]) -> View:
    """The weekly report's numbers in 8 lines, not the usual 5: the weekly automation
    sends them unchanged under the agent's highlights. The JSON lists every trade."""
    r = report
    data = _paper_numbers(r) | {"trades": [paper_traded(t).data for t in r["trades"]]}
    lines = [
        f"Paper {r['book']}, last {r['days']} days; book started {r['since'][:10]}",
        f"Value {_usd(r['value'])}: {_pct(r['change_pct'])} in {r['days']} days, "
        f"{_pct(r['total_pct'])} since start",
        f"Baselines since start: cash {_usd(r['start_usdt'])} (+0.0%), "
        f"BTC hold {_usd(r['btc_hold'])} ({_pct(r['btc_hold_pct'])})",
        f"Worst drop: {r['worst_drop_pct']:.1f}%, BTC hold {r['btc_worst_drop_pct']:.1f}% "
        f"(value points: {r['points']})",
        f"Trades: buys {r['buys']}, sells {r['sells']}, closed {_signed_cents(r['closed_pnl'])}, "
        f"fees ${r['fees']:.2f}",
        _paper_trade_line("Best", r["best"]),
        f"Open: {_paper_open(r['positions']) or 'none'}; cash {_usd(r['cash'])}",
    ]
    if r["sells"] > 1:  # with one closed trade, best and worst are the same
        lines.insert(-1, _paper_trade_line("Worst", r["worst"]))
    return View(data, "\n".join(lines))


def portfolio_summary() -> View:
    """Cash and open positions first, so "nothing is deployed" is never in doubt. Each
    position gets its live exchange price and open result; a price that cannot be read is
    null, and the rest of the summary still shows."""
    state = service.summary()
    cash = None if state.cash_usdt is None else _num(state.cash_usdt)
    positions = []
    for p in state.open_positions:
        price, cost = _live_price(p.symbol), _num(p.cost_basis)
        value = None if price is None else _num(p.qty) * price
        positions.append(
            {
                "symbol": p.symbol,
                "qty": _num(p.qty),
                "avg_price": _num(p.avg_price),
                "cost_basis": cost,
                "price": price,
                "pnl_usdt": None if value is None else round(value - cost, 2),
                "pnl_pct": None if value is None else rounded((value / cost - 1) * 100),
            }
        )
    known = [p["pnl_usdt"] for p in positions if p["pnl_usdt"] is not None]
    data: dict[str, Any] = {
        "cash_usdt": cash,
        "invested_usdt": _num(state.invested_usdt),
        "open_positions": positions,
        "unrealised_usdt": round(sum(known), 2) if known else None,
        "realised_pnl": _num(state.realised_pnl),
        "baseline_usdt": None if state.baseline_usdt is None else _num(state.baseline_usdt),
        "since": state.since,
    }
    lines = ["Cash: " + ("not known, no starting cash set" if cash is None else _usd(cash))]
    if state.open_positions:
        count = len(state.open_positions)
        unrealised = data["unrealised_usdt"]
        lines.append(
            f"Deployed: {_usd(data['invested_usdt'])} in {count} "
            f"position{'s' if count > 1 else ''}, realised {_signed_usd(data['realised_pnl'])}"
            + (f", open {_signed_usd(unrealised)}" if unrealised is not None else "")
        )
        rows = []
        for p, row in zip(state.open_positions, positions, strict=True):
            line = f"{p.symbol} {service.plain(p.qty)} at avg {_usd(_num(p.avg_price))}"
            if row["price"] is not None:
                line += f", now {_usd(row['price'])} ({_pct(row['pnl_pct'])})"
            rows.append(line)
        if len(rows) > 3:
            rows = [*rows[:2], f"+{len(rows) - 2} more"]
        lines += rows
    else:
        lines.append(f"Nothing deployed, realised {_signed_usd(data['realised_pnl'])}")
    return View(data, _lines(lines))


def _live_price(symbol: str) -> float | None:
    """The coin's latest exchange price (hourly candles, cached), or None if unreadable."""
    try:
        return exchange.candles(symbol, "1h", 2).price
    except SourceError as exc:
        log.warning("no live price", extra={"symbol": symbol, "error": type(exc).__name__})
        return None
