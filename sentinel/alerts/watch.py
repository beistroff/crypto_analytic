"""Watches: price levels the user wants to hear about, checked by code with no LLM.

``sentinel watch check`` runs every 15 minutes as an OpenClaw command automation, which
calls no model. On a hit it marks the watch (it then leaves GSI2) and prints a short alert,
which OpenClaw delivers to Telegram; a quiet run prints ``NO_REPLY`` and delivers nothing.
One alert per hit: if that delivery fails, the alert is lost and OpenClaw records the run
as failed.

Triggers:

- ``touch_below``: an hourly low, or the latest price, at or under the level.
- ``touch_above``: an hourly high, or the latest price, at or over the level.
- ``close_below`` / ``close_above``: a closed UTC candle (``1d`` by default, ``4h`` or
  ``1h``) closing under / over the level.

Only candles from after the watch was set count: hourly candles that open after it, and
close candles that close after it. Each run looks back about two days (48 hourly, 10
daily or 12 four-hour candles), which covers a few missed runs.

A watch with an ``until`` time counts only what happened by then. The first run after it
closes a watch that did not hit and prints one line with the price.
"""

from __future__ import annotations

import logging
import operator
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from ulid import ULID

from sentinel.data import SourceError, exchange
from sentinel.data.exchange import PERIOD, Timeframe
from sentinel.portfolio.service import plain
from sentinel.store.sim import Watch, WatchRepo

TRIGGERS = ("touch_below", "touch_above", "close_below", "close_above")
CLOSE_TIMEFRAMES: tuple[Timeframe, ...] = ("1d", "4h", "1h")
LOOKBACK: dict[Timeframe, int] = {"1h": 48, "1d": 10, "4h": 12}
NEAR = Decimal("0.01")  # a same-kind watch within 1 % repeats an existing one
SYMBOL = re.compile(r"[A-Z0-9]{1,15}")

log = logging.getLogger(__name__)


class WatchError(RuntimeError):
    """A watch that cannot be added or removed (bad trigger, unknown id)."""


@dataclass(frozen=True)
class Hit:
    at: datetime
    price: float


@dataclass
class CheckResult:
    checked: int = 0
    hits: list[Watch] = field(default_factory=list)
    ended: list[tuple[Watch, float]] = field(default_factory=list)  # with the price now
    missing: list[str] = field(default_factory=list)  # symbols with no candles this run


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp(moment: datetime) -> str:
    """``_iso`` with milliseconds: two watches for one coin in one second keep apart."""
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def _end_time(text: str) -> str:
    """``--until`` as stored; a time with no offset is UTC, and it must lie ahead."""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise WatchError(f"bad --until {text!r}, expected a time like 2026-12-19T04:00Z") from None
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    if moment <= _now():
        raise WatchError(f"--until {_iso(moment)} is not in the future")
    return _iso(moment)


def add(
    symbol: str,
    trigger: str,
    level: Decimal,
    timeframe: str | None = None,
    *,
    stop: Decimal | None = None,
    target: Decimal | None = None,
    note: str | None = None,
    until: str | None = None,
) -> tuple[Watch, float]:
    """Store a new watch; returns it with the coin's latest price.

    The price comes from the same candles ``check`` reads, so a ticker no exchange lists
    is refused here instead of never firing. A watch with the same coin, trigger and
    timeframe within 1 % of an active one is refused too: one candle would alert twice.
    """
    symbol = symbol.upper()
    if not SYMBOL.fullmatch(symbol):
        raise WatchError(f"bad symbol {symbol!r}")
    if trigger not in TRIGGERS:
        raise WatchError(f"bad trigger {trigger!r}, expected one of: {', '.join(TRIGGERS)}")
    if trigger.startswith("touch_"):
        if timeframe:
            raise WatchError("--tf is for close triggers only")
    else:
        timeframe = timeframe or "1d"
        if timeframe not in CLOSE_TIMEFRAMES:
            raise WatchError(f"bad timeframe {timeframe!r}, expected 1d, 4h or 1h")
    if until is not None:
        until = _end_time(until)
    for other in WatchRepo().pending():
        same = (other.symbol, other.trigger, other.timeframe) == (symbol, trigger, timeframe)
        if same and abs(other.level - level) <= other.level * NEAR:
            raise WatchError(
                f"{symbol} already has a {trigger} watch at {plain(other.level)} "
                f"({other.pred_id}): keep it, or remove it first"
            )
    price = exchange.candles(symbol, "1h", LOOKBACK["1h"]).price
    watch = Watch(
        pred_id=str(ULID()),
        symbol=symbol,
        created_at=_stamp(_now()),
        trigger=trigger,
        level=level,
        timeframe=timeframe,
        stop=stop,
        target=target,
        note=note,
        until=until,
    )
    if not WatchRepo().add(watch):
        raise WatchError(f"a watch for {symbol} was added at the same moment, add it again")
    return watch, price


def pending() -> list[Watch]:
    return WatchRepo().pending()


def remove(pred_id: str) -> Watch:
    """Stop an active watch by its id."""
    repo = WatchRepo()
    watch = next((w for w in repo.pending() if w.pred_id == pred_id.upper()), None)
    if watch is None:
        raise WatchError(f"no active watch {pred_id}")
    if watch.status != "active" or not repo.remove(watch, _iso(_now())):
        raise WatchError(f"watch {pred_id} is no longer active (hit or removed)")
    return watch


def find_hit(watch: Watch) -> Hit | None:
    """The first time the watch's level was reached between its start and its end."""
    since = datetime.fromisoformat(watch.created_at)
    end = datetime.fromisoformat(watch.until) if watch.until else datetime.max.replace(tzinfo=UTC)
    level = float(watch.level)
    if watch.trigger.startswith("touch_"):
        above = watch.trigger == "touch_above"
        reached = operator.ge if above else operator.le
        series = exchange.candles(watch.symbol, "1h", LOOKBACK["1h"])
        for candle in series.candles:
            # A candle running past the end may have got there after it, so it is left out.
            in_time = candle.ts >= since and min(candle.ts + PERIOD["1h"], series.fetched_at) <= end
            extreme = candle.high if above else candle.low
            if in_time and reached(extreme, level):
                return Hit(candle.ts, extreme)
        # Cached candles can predate the watch; their latest price then does not count.
        if since <= series.fetched_at <= end and reached(series.price, level):
            return Hit(series.fetched_at, series.price)
        return None
    timeframe = next((tf for tf in CLOSE_TIMEFRAMES if tf == watch.timeframe), "1d")
    period = PERIOD[timeframe]
    for candle in exchange.candles(watch.symbol, timeframe, LOOKBACK[timeframe]).candles:
        if not candle.closed or not since < candle.ts + period <= end:
            continue
        crossed = candle.close < level if watch.trigger == "close_below" else candle.close > level
        if crossed:
            return Hit(candle.ts + period, candle.close)
    return None


def check() -> CheckResult:
    """Look at every active watch once: mark the ones that hit, close the ones that ended."""
    repo = WatchRepo()
    result = CheckResult()
    now = _now()
    for watch in repo.pending():
        result.checked += 1
        try:
            hit = find_hit(watch)
            over = not hit and watch.until and datetime.fromisoformat(watch.until) <= now
            price = exchange.candles(watch.symbol, "1h", LOOKBACK["1h"]).price if over else None
        except SourceError as exc:
            log.warning("no candles", extra={"symbol": watch.symbol, "error": str(exc)})
            if watch.symbol not in result.missing:
                result.missing.append(watch.symbol)
            continue
        if hit:
            marked = repo.mark_hit(watch, _iso(hit.at), Decimal(str(hit.price)))
            if marked is not None:  # None: removed while this run was looking
                result.hits.append(marked)
        elif price is not None and repo.remove(watch, _iso(now), "expired"):
            result.ended.append((watch, price))
    return result


def describe(watch: Watch) -> str:
    """``close below 140 (1d)``: the trigger in words."""
    words = watch.trigger.replace("_", " ")
    timeframe = f" ({watch.timeframe})" if watch.timeframe else ""
    return f"{words} {plain(watch.level)}{timeframe}"


def alert(watch: Watch) -> str:
    """One line for the user: ``Watch hit: SOL close below 140 (1d): 138.2 at ...``."""
    parts = [
        f"Watch hit: {watch.symbol} {describe(watch)}: {plain(watch.hit_price)} at {watch.hit_at}."
    ]
    if watch.stop is not None:
        parts.append(f"Stop {plain(watch.stop)}.")
    if watch.target is not None:
        parts.append(f"Target {plain(watch.target)}.")
    if watch.note:
        parts.append(f"Note: {watch.note}.")
    return " ".join(parts)


def ended(watch: Watch, price: float) -> str:
    """One line for the user: ``Watch ended: SOL close below 140 (1d): idea ends now ...``."""
    return (
        f"Watch ended: {watch.symbol} {describe(watch)}: idea ends now ({watch.until}), "
        f"{watch.symbol} {plain(Decimal(str(price)))}."
    )
