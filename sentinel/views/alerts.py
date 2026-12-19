"""Alert commands: price watches and the news alert."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from sentinel.alerts import news as alerts_news
from sentinel.alerts import watch as alerts_watch
from sentinel.portfolio import service
from sentinel.signals.snapshot import sig
from sentinel.store.sim import Watch
from sentinel.views.common import NO_REPLY, View, _num, _short, _usd


def _watch(watch: Watch) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": watch.pred_id,
        "symbol": watch.symbol,
        "trigger": watch.trigger,
        "level": _num(watch.level),
        "timeframe": watch.timeframe,
        "stop": None if watch.stop is None else _num(watch.stop),
        "target": None if watch.target is None else _num(watch.target),
        "note": watch.note,
        "status": watch.status,
        "created_at": watch.created_at,
        "until": watch.until,
    }
    if watch.hit_at:
        data["hit_at"] = watch.hit_at
        data["hit_price"] = None if watch.hit_price is None else _num(watch.hit_price)
    return data


def _watch_line(watch: Watch) -> str:
    line = f"{watch.symbol} {alerts_watch.describe(watch)}"
    if watch.stop is not None:
        line += f", stop {service.plain(watch.stop)}"
    if watch.target is not None:
        line += f", target {service.plain(watch.target)}"
    if watch.until:
        line += f", until {watch.until}"
    return line


def watch_added(watch: Watch, price: float) -> View:
    data = {**_watch(watch), "price": sig(price)}
    return View(data, f"Watching {_watch_line(watch)}. Now {_usd(price)}.")


def watch_list(watches: list[Watch]) -> View:
    data = {"watches": [_watch(w) for w in watches]}
    if not watches:
        return View(data, "No watches")
    count = len(watches)
    lines = [f"{count} watch{'es' if count > 1 else ''}", *(_watch_line(w) for w in watches)]
    return View(data, "\n".join(lines))


def watch_removed(watch: Watch) -> View:
    return View({**_watch(watch), "status": "removed"}, f"Stopped watching {_watch_line(watch)}.")


def watch_checked(result: alerts_watch.CheckResult) -> View:
    """The text is what OpenClaw delivers: one line per hit or ended watch, or ``NO_REPLY``
    (its silent token), so a quiet run sends nothing."""
    data = {
        "checked": result.checked,
        "hits": [_watch(w) for w in result.hits],
        "ended": [{**_watch(w), "status": "expired", "price": sig(p)} for w, p in result.ended],
        "missing": result.missing,
    }
    lines = [alerts_watch.alert(w) for w in result.hits]
    if lines:
        lines.append("Ask your AI agent for a fresh look before acting.")
    lines += [alerts_watch.ended(w, p) for w, p in result.ended]
    return View(data, "\n".join(lines) or NO_REPLY)


def news_alerted(result: alerts_news.AlertResult) -> View:
    """Like ``watch_checked``: a line per alerted headline, or ``NO_REPLY``."""
    data = asdict(result)
    if not result.headlines:
        return View(data, NO_REPLY)
    lines = [f"⚠️ {_short(h.title, 140)} ({h.source})" for h in result.headlines]
    if result.more:
        lines.append(f"+{result.more} more on this")
    return View(data, "\n".join([*lines, "Ask your AI agent what it means for your coins."]))
