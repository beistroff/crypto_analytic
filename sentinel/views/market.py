"""Market commands: overview, news, scan, brief, candles and the coin snapshot."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sentinel import config
from sentinel.alerts import news as alerts_news
from sentinel.data import SourceError, cmc, exchange, feargreed, news_rss, newsapi, stocks
from sentinel.signals import scan as signals_scan
from sentinel.signals import schema
from sentinel.signals import snapshot as signals_snapshot
from sentinel.signals.indicators import pct
from sentinel.signals.snapshot import rounded, sig
from sentinel.views.common import (
    TELEGRAM_MAX_LINES,
    View,
    _lines,
    _pct,
    _pct_or,
    _short,
    _side,
    _usd,
)

BRIEF_HEADLINES = 10
BRIEF_WORLD = 5  # world headlines in the brief
NO_NEWS = "no relevant headlines"

log = logging.getLogger(__name__)


def overview(symbols: list[str]) -> View:
    """Market context plus the latest quote for each symbol."""
    market, missing = _market_context()
    coins = cmc.quotes(symbols)
    unknown = [s.upper() for s in symbols if s.upper() not in coins]
    data: dict[str, Any] = {"market": market, "coins": [_coin(c) for c in coins.values()]}
    if missing:
        data["missing"] = missing
    if unknown:
        data["unknown_symbols"] = unknown
    lines = [_market_line(market)]
    lines += [f"{c.symbol} {_usd(c.price)} ({_pct(c.change_24h)} 24h)" for c in coins.values()]
    return View(data, _lines(lines))


def news(symbol: str, limit: int) -> View:
    """The coin's most read headlines of 14 days; the agent judges their sentiment."""
    items = newsapi.headlines(symbol, limit)
    label = f"{symbol.upper()} news, {newsapi.COIN_DAYS} days"
    return _headlines({"symbol": symbol.upper(), "days": newsapi.COIN_DAYS}, label, items)


def world_news(limit: int) -> View:
    """The most read world news of 3 days that moves markets beyond crypto."""
    items = newsapi.world(limit)
    label = f"World news, {newsapi.WORLD_DAYS} days"
    return _headlines({"days": newsapi.WORLD_DAYS}, label, items)


def _headlines(data: dict[str, Any], label: str, items: list[newsapi.Headline]) -> View:
    head = f"{label}, most read first (about 24 h delayed)"
    data = {
        **data,
        "delayed_24h": True,
        "headlines": [{"title": h.title, "source": h.source, "url": h.url} for h in items],
    }
    if not items:
        data["note"] = NO_NEWS
        return View(data, f"{head}: {NO_NEWS}")
    shown = items[: TELEGRAM_MAX_LINES - 1]
    more = f", {len(shown)} shown" if len(shown) < len(items) else ""
    lines = [f"{head}: {len(items)}{more}"]
    lines += [f"- {_short(h.title)} ({h.source})" for h in shown]
    return View(data, _lines(lines))


def scan(limit: int, wanted: list[str]) -> View:
    """One row of computed signals per top coin; the text names the stand-outs."""
    result = signals_scan.build(limit, wanted)
    rows, btc = result.rows, result.btc
    head = f"Top {limit} scan" + (f" + {', '.join(wanted)}" if wanted else "")
    head += f", {len(rows)} coins"
    if btc:
        head += (
            f": BTC {_usd(btc.price)} {btc.regime} "
            f"({_pct_or(btc.chg_24h)} 24h, {_pct_or(btc.chg_7d)} 7d)"
        )
    if result.missing:
        head += f"; no data: {', '.join(result.missing)}"
    if result.skipped:
        head += f"; skipped: {', '.join(result.skipped)}"
    ranked = sorted((r for r in rows if r.rs_7d is not None), key=lambda r: r.rs_7d, reverse=True)
    near_low = sorted(
        (r for r in rows if r.to_low_7d is not None), key=lambda r: r.to_low_7d, reverse=True
    )
    hot = [f"{r.sym} {r.rsi14:.0f}" for r in rows if r.rsi14 is not None and r.rsi14 > 70]
    cold = [f"{r.sym} {r.rsi14:.0f}" for r in rows if r.rsi14 is not None and r.rsi14 < 30]
    # The weakest come from the coins not already among the strongest.
    strongest, weakest = ranked[:3], ranked[3:][::-1][:3]
    lines = [
        head,
        "Strongest vs BTC 7d: " + ", ".join(f"{r.sym} {r.rs_7d:+.1f}" for r in strongest),
        "Weakest vs BTC 7d: " + (", ".join(f"{r.sym} {r.rs_7d:+.1f}" for r in weakest) or "none"),
        "Near 7d wick low: " + ", ".join(f"{r.sym} ({r.to_low_7d:+.1f}%)" for r in near_low[:3]),
        f"RSI over 70: {_some(hot)}; under 30: {_some(cold)}",
    ]
    return View(result.data(), _lines(lines))


def brief(limit: int) -> View:
    """The daily brief's facts in one call, for the agent to read and judge: BTC's snapshot,
    the top coins by 24 h change, the crypto feeds' newest headlines (major events first,
    flagged like the news alert's), the US stock indexes' move and the newest world
    headlines, and BTC's levels with their distance from the price."""
    snap = signals_snapshot.build("BTC", popular_news=False)
    data: dict[str, Any] = {
        "btc": snap.model_dump(
            mode="json",
            exclude={"schema_version", "coin_news", "news_delayed_24h", "levels", "setup"},
        ),
        "levels": _brief_levels(snap),
    }
    try:
        listed = cmc.listings(limit)
    except SourceError:
        listed = []
        data["btc"]["missing"].append("cmc")
    skip = signals_scan.STABLECOINS | signals_scan.WRAPPED
    coins = [c for c in listed if not (c.is_stablecoin or c.symbol in skip)]
    coins.sort(key=lambda c: c.change_24h, reverse=True)
    # v_mc: 24 h volume over market cap; high with a flat price is where money is moving.
    data["columns"] = ["sym", "name", "chg_24h", "chg_7d", "v_mc"]
    data["coins"] = [
        [c.symbol, c.name, rounded(c.change_24h), rounded(c.change_7d), round(c.vol_mc, 3)]
        for c in coins
    ]
    major: list[newsapi.Headline] = []
    try:
        feeds = news_rss.recent(datetime.fromisoformat(snap.as_of))
        items = [i.headline for i in feeds.items]  # newest first
        major = [h for h in items if alerts_news.EVENT.search(h.title)]
        shown = (major + [h for h in items if h not in major])[:BRIEF_HEADLINES]
        data["headlines"] = [
            {"title": h.title, "source": h.source, "major": h in major} for h in shown
        ]
    except SourceError:
        data["headlines"] = None
        data["btc"]["missing"].append("rss")
    try:
        data["stocks"] = stocks.moves()
    except SourceError:
        data["stocks"] = None
        data["btc"]["missing"].append("stocks")
    try:
        world = news_rss.recent(datetime.fromisoformat(snap.as_of), config.MACRO_FEEDS)
        data["world_headlines"] = [i.headline.title for i in world.items[:BRIEF_WORLD]]
    except SourceError:
        data["world_headlines"] = None
        data["btc"]["missing"].append("world_rss")
    btc = snap.btc
    up = [f"{c.symbol} {_pct(c.change_24h)}" for c in coins if c.change_24h > 0][:3]
    down = [f"{c.symbol} {_pct(c.change_24h)}" for c in coins[::-1] if c.change_24h < 0][:3]
    nothing = "none" if coins else "no data"
    lines = [
        f"BTC {_usd(btc.price)} {btc.regime} ({_pct_or(btc.chg_24h)} 24h, {_pct_or(btc.chg_7d)} 7d)"
        if btc
        else "BTC: no data",
        "Up: " + (", ".join(up) or nothing),
        "Down: " + (", ".join(down) or nothing),
        f"Major: {_short(major[0].title)} ({major[0].source})" if major else "Major: none",
        "Stocks: " + ", ".join(f"{k} {_pct(v)}" for k, v in data["stocks"].items())
        if data["stocks"]
        else "Stocks: no data",
    ]
    return View(data, _lines(lines))


def _brief_levels(snap: schema.Snapshot) -> list[dict[str, Any]]:
    """BTC's range edges, averages and 4h trigger, lowest first, with the distance from the
    price in %, so the agent can name a level that is not already the price."""
    named: dict[str, float | None] = {}
    for span, edges in (("7d", snap.levels.d7), ("30d", snap.levels.d30)) if snap.levels else ():
        if edges:
            named |= {
                f"{span} wick low": edges.wick_low,
                f"{span} close low": edges.close_low,
                f"{span} close high": edges.close_high,
                f"{span} wick high": edges.wick_high,
            }
    if snap.technicals:
        tech = snap.technicals
        named |= {"SMA20": tech.sma20, "SMA50": tech.sma50, "SMA200": tech.sma200}
    if snap.setup:
        named["4h trigger"] = snap.setup.trigger
    if snap.price is None:
        return []
    # Levels at the same price ("7d wick low" and "30d wick low") share one entry.
    merged: dict[float, list[str]] = {}
    for name, value in named.items():
        if value is not None:
            merged.setdefault(sig(value), []).append(name)
    return [
        {"level": " / ".join(names), "price": price, "pct": rounded(pct(price, snap.price))}
        for price, names in sorted(merged.items())
    ]


TIMEFRAME_WORDS = {
    "1w": "weekly",
    "1d": "daily",
    "4h": "4-hour",
    "1h": "hourly",
    "15m": "15-minute",
}


def candles(symbol: str, timeframe: exchange.Timeframe, limit: int) -> View:
    """Raw candles for history the snapshot does not cover (a year or more: weekly)."""
    series = exchange.history(symbol, timeframe, limit)
    rows = series.candles
    when = "%d %b %Y" if timeframe in ("1w", "1d") else "%d %b %H:%M"
    high = max(rows, key=lambda c: c.high)
    low = min(rows, key=lambda c: c.low)
    data: dict[str, Any] = {
        "symbol": series.symbol,
        "exchange": series.exchange,
        "timeframe": timeframe,
        "columns": ["open_time", "open", "high", "low", "close"],
        "candles": [
            [c.ts.isoformat(), sig(c.open), sig(c.high), sig(c.low), sig(c.close)] for c in rows
        ],
        "last_open": not rows[-1].closed,
        "high": {"price": sig(high.high), "open_time": high.ts.isoformat()},
        "low": {"price": sig(low.low), "open_time": low.ts.isoformat()},
    }
    first = rows[0]
    change = (series.price - first.close) / first.close * 100
    lines = [
        f"{series.symbol} {TIMEFRAME_WORDS[timeframe]}, {len(rows)} candles from {first.ts:{when}}",
        f"Close {_usd(first.close)} then, now {_usd(series.price)} ({_pct(change)})",
        f"High {_usd(high.high)} ({high.ts:{when}}), low {_usd(low.low)} ({low.ts:{when}})",
    ]
    return View(data, _lines(lines))


def _some(items: list[str], shown: int = 5) -> str:
    if not items:
        return "none"
    more = f" (+{len(items) - shown} more)" if len(items) > shown else ""
    return ", ".join(items[:shown]) + more


def snapshot(symbol: str) -> View:
    """The coin in the signal hierarchy: BTC, market, macro, news, flow, technicals."""
    snap = signals_snapshot.build(symbol)
    data = snap.model_dump(mode="json")
    tech, btc, vs = snap.technicals, snap.btc, snap.vs_btc
    head = f"{snap.symbol} {_usd(snap.price)}"
    if tech:
        rsi = "?" if tech.rsi14 is None else tech.rsi14
        head += f" ({_pct_or(tech.chg_24h)} 24h, {_pct_or(tech.chg_7d)} 7d), RSI {rsi}"
    if vs and vs.rs_7d is not None:
        head += f", vs BTC 7d {vs.rs_7d:+.1f} pts"
    lines = [head]
    if btc:
        mood = snap.market.fear_greed if snap.market else None
        gate = f"{_side(btc.above_sma50)} SMA50, {_side(btc.above_sma200)} SMA200"
        if snap.symbol == "BTC":  # the head line already has its price and change
            gate = f"BTC {btc.regime}: {gate}"
        else:
            gate = f"BTC {_usd(btc.price)} {btc.regime}: {_pct_or(btc.chg_24h)} 24h, {gate}"
        lines.append(gate + (f"; F&G {mood}" if mood is not None else ""))
    week = snap.levels.d7 if snap.levels else None
    if week:
        lines.append(
            f"7d range: wicks {_usd(week.wick_low)} ({week.wick_low_date:%d %b}) to "
            f"{_usd(week.wick_high)} ({week.wick_high_date:%d %b}); "
            f"closes {_usd(week.close_low)} to {_usd(week.close_high)}"
        )
    if snap.setup:
        s = snap.setup
        setup = (
            f"4h setup: trigger close above {_usd(s.trigger)}; stop {_usd(s.stop)} "
            f"(-{s.stop_pct}%, {s.stop_atr} ATR{', in noise' if s.stop_in_noise else ''})"
        )
        if s.pullback_low is not None:
            setup += f"; pullback {_usd(s.pullback_low)} to {_usd(s.pullback_high)}"
        if s.room_pct is not None:
            setup += f"; room to 30d high {_pct_or(s.room_pct)}"
        lines.append(setup)
    extra = []
    if snap.flow:
        f = snap.flow
        extra.append(
            f"funding {f.funding_pct:+.4f}%/{f.funding_interval_h:g}h, "
            f"OI {_pct_or(f.oi_chg_7d)} 7d, L/S {f.long_short}"
        )
    if snap.macro:
        extra.append(f"FOMC {snap.macro.next_fomc:%d %b} (in {snap.macro.days_to_fomc} d)")
    if extra:
        lines.append("; ".join(extra))
    if snap.missing:
        lines.append("Missing: " + ", ".join(snap.missing))
    return View(data, _lines(lines))


def _market_context() -> tuple[dict[str, Any], list[str]]:
    missing: list[str] = []
    market: dict[str, Any] = {
        "fear_greed": None,
        "btc_dominance": None,
        "total_mcap_chg_24h": None,
        "stablecoin_share": None,
    }
    try:
        mood = feargreed.latest()
        market["fear_greed"] = mood.value
    except SourceError as exc:
        _skip("feargreed", exc, missing)
    try:
        metrics = cmc.global_metrics()
        market["btc_dominance"] = rounded(metrics.btc_dominance, 1)
        market["total_mcap_chg_24h"] = rounded(metrics.total_mcap_chg_24h, 2)
        market["stablecoin_share"] = rounded(metrics.stablecoin_share, 1)
    except SourceError as exc:
        _skip("cmc_global", exc, missing)
    return market, missing


def _skip(source: str, exc: Exception, missing: list[str]) -> None:
    log.warning("source unavailable", extra={"source": source, "error": type(exc).__name__})
    missing.append(source)


def _coin(coin: cmc.Coin) -> dict[str, Any]:
    return {
        "symbol": coin.symbol,
        "price": sig(coin.price),
        "chg_1h": rounded(coin.change_1h, 2),
        "chg_24h": rounded(coin.change_24h, 2),
        "vol_mc": round(coin.vol_mc, 3),
    }


def _market_line(market: dict[str, Any]) -> str:
    parts = []
    if market["fear_greed"] is not None:
        parts.append(f"F&G {market['fear_greed']}")
    if market["btc_dominance"] is not None:
        parts.append(f"BTC dom {market['btc_dominance']}%")
    if market["total_mcap_chg_24h"] is not None:
        parts.append(f"mcap {_pct(market['total_mcap_chg_24h'])} 24h")
    if market["stablecoin_share"] is not None:
        parts.append(f"stables {market['stablecoin_share']}%")
    return "Market: " + (", ".join(parts) if parts else "no data")
