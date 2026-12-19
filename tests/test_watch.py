import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from click.testing import CliRunner

from sentinel import views
from sentinel.alerts import watch
from sentinel.cli import cli
from sentinel.data import SourceError, exchange
from sentinel.data.exchange import Candle, Candles
from sentinel.store.sim import Watch

D = Decimal
SET_AT = datetime(2026, 10, 20, 9, 30, tzinfo=UTC)
NOW = datetime(2026, 10, 20, 12, 20, tzinfo=UTC)


def _series(timeframe, lows, closes, end):
    """Candles oldest first; the last one opens at ``end`` and is still open at NOW."""
    period = exchange.PERIOD[timeframe]
    items = []
    for i, (low, close) in enumerate(zip(lows, closes, strict=True)):
        ts = end - period * (len(closes) - 1 - i)
        items.append(Candle(ts, close, close + 1, low, close, 1000.0, ts + period <= NOW))
    return Candles("SOL", "okx", "SOL-USDT", timeframe, items, NOW)


# Hourly: opens 07:00 to 12:00 on 20 Oct. Daily: 16 to 20 Oct, 20 Oct still open.
SERIES = {
    "1h": _series(
        "1h", [90, 99, 98, 97.5, 96, 99], [100] * 6, datetime(2026, 10, 20, 12, tzinfo=UTC)
    ),
    "1d": _series("1d", [80] * 5, [100, 90, 95, 105, 80], datetime(2026, 10, 20, tzinfo=UTC)),
}


def _candles(symbol, timeframe, limit=200):
    if symbol == "NOPE":
        raise SourceError("no candles for NOPE")
    return SERIES[timeframe]


@pytest.fixture
def clock(tables, monkeypatch):
    """Mocked tables, the fixture candles and the clock at SET_AT; move it with
    ``clock(NOW)``."""
    monkeypatch.setattr(exchange, "candles", _candles)

    def at(moment):
        monkeypatch.setattr(watch, "_now", lambda: moment)

    at(SET_AT)
    return at


def _watch(trigger, level, created_at, timeframe=None):
    return Watch("ID", "SOL", created_at, trigger, D(level), timeframe)


def test_triggers_on_a_fixture_series(monkeypatch):
    monkeypatch.setattr(exchange, "candles", _candles)
    # The 07:00 low of 90 is before the watch; 10:00 is the first candle after it.
    touch = watch.find_hit(_watch("touch_below", 97, "2026-10-20T09:30:00Z"))
    assert touch == watch.Hit(datetime(2026, 10, 20, 11, tzinfo=UTC), 96)
    assert watch.find_hit(_watch("touch_below", 95, "2026-10-20T09:30:00Z")) is None
    # The latest price (100) was fetched at NOW, before this watch: no hit yet.
    assert watch.find_hit(_watch("touch_below", 101, "2026-10-20T12:30:00Z")) is None
    # touch_above reads the highs (101).
    wick = watch.find_hit(_watch("touch_above", 101, "2026-10-20T09:30:00Z"))
    assert wick == watch.Hit(datetime(2026, 10, 20, 10, tzinfo=UTC), 101)
    assert watch.find_hit(_watch("touch_above", 102, "2026-10-20T09:30:00Z")) is None
    # The 17 Oct candle closes after the watch was set; the open 20 Oct candle never counts.
    below = watch.find_hit(_watch("close_below", 92, "2026-10-17T10:00:00Z", "1d"))
    assert below == watch.Hit(datetime(2026, 10, 18, tzinfo=UTC), 90)
    assert watch.find_hit(_watch("close_below", 92, "2026-10-18T01:00:00Z", "1d")) is None
    above = watch.find_hit(_watch("close_above", 100, "2026-10-18T01:00:00Z", "1d"))
    assert above == watch.Hit(datetime(2026, 10, 20, tzinfo=UTC), 105)
    # A 1h close: the 09:00 candle closes at 10:00, the first close after the watch.
    hourly = watch.find_hit(_watch("close_above", 99, "2026-10-20T09:30:00Z", "1h"))
    assert hourly == watch.Hit(datetime(2026, 10, 20, 10, tzinfo=UTC), 100)


def test_a_watch_with_no_candles_waits(clock):
    watch.WatchRepo().add(Watch("ID", "NOPE", "2026-10-20T09:30:00Z", "touch_below", D(1)))
    clock(NOW)
    result = watch.check()
    assert (result.checked, result.missing, result.hits) == (1, ["NOPE"], [])
    assert watch.pending()[0].status == "active"


def test_a_hit_is_reported_once(clock):
    run = CliRunner()
    _, price = watch.add("sol", "touch_below", D(97), stop=D(90), note="retest")
    assert price == 100
    clock(NOW)
    first = run.invoke(cli, ["watch", "check", "--format", "telegram"]).output
    assert first.splitlines() == [
        "Watch hit: SOL touch below 97: 96 at 2026-10-20T11:00:00Z. Stop 90. Note: retest.",
        "Ask your AI agent for a fresh look before acting.",
    ]
    assert watch.pending() == []
    second = json.loads(run.invoke(cli, ["watch", "check"]).output)
    assert (second["checked"], second["hits"]) == (0, [])
    assert run.invoke(cli, ["watch", "check", "--format", "telegram"]).output == "NO_REPLY\n"


def test_a_watch_ends_at_its_until_time(clock):
    run = CliRunner()
    # 13:30+03:00 is 10:30 UTC: the 11:00 low of 96 comes after the idea has ended.
    added, _ = watch.add("SOL", "touch_below", D(97), until="2026-10-20T13:30+03:00")
    assert added.until == "2026-10-20T10:30:00Z"
    clock(NOW)
    assert run.invoke(cli, ["watch", "check", "--format", "telegram"]).output == (
        "Watch ended: SOL touch below 97: idea ends now (2026-10-20T10:30:00Z), SOL 100.\n"
    )
    assert watch.pending() == []
    # A hit before the end still counts after it, for both kinds of trigger.
    touch = _watch("touch_below", 97, "2026-10-20T09:30:00Z")
    close = _watch("close_below", 92, "2026-10-17T10:00:00Z", "1d")
    assert watch.find_hit(replace(touch, until="2026-10-20T12:00:00Z"))
    assert watch.find_hit(replace(close, until="2026-10-18T00:00:00Z"))
    assert watch.find_hit(replace(close, until="2026-10-17T23:00:00Z")) is None


@pytest.mark.parametrize("until", ["tonight", "2026-10-20T09:00Z"])
def test_a_bad_until_is_refused(clock, until):
    add = ["watch", "add", "SOL", "--trigger", "touch_below", "--level", "97", "--until", until]
    assert "--until" in json.loads(CliRunner().invoke(cli, add).output)["error"]
    assert watch.pending() == []


def test_two_watches_in_one_second_keep_apart(clock):
    first, _ = watch.add("SOL", "close_below", D(92))
    clock(SET_AT.replace(microsecond=5000))
    second, _ = watch.add("SOL", "close_below", D(85))
    assert (first.created_at, second.created_at) == (
        "2026-10-20T09:30:00.000Z",
        "2026-10-20T09:30:00.005Z",
    )
    assert len(watch.pending()) == 2
    # Within 1 % of the first one: a candle would alert twice.
    with pytest.raises(watch.WatchError, match="already has a close_below watch at 92 "):
        watch.add("SOL", "close_below", D("92.5"))
    with pytest.raises(watch.WatchError, match="same moment"):
        watch.add("SOL", "close_below", D(80))


def test_the_list_shows_every_watch():
    watches = [_watch("close_below", i + 1, f"2026-10-20T09:30:0{i}Z", "1d") for i in range(6)]
    assert len(views.watch_list(watches).text.splitlines()) == 7


def test_cli_adds_lists_and_removes(clock):
    run = CliRunner()
    add = ["watch", "add", "SOL", "--trigger", "close_below", "--level", "92", "--stop", "85"]
    added = json.loads(run.invoke(cli, add).output)
    assert (added["timeframe"], added["status"], added["price"]) == ("1d", "active", 100)

    listed = run.invoke(cli, ["watch", "list", "--format", "telegram"]).output
    assert listed.splitlines() == ["1 watch", "SOL close below 92 (1d), stop 85"]

    bad_tf = ["watch", "add", "SOL", "--trigger", "touch_below", "--level", "1", "--tf", "4h"]
    assert json.loads(run.invoke(cli, bad_tf).output) == {
        "error": "--tf is for close triggers only"
    }
    removed = run.invoke(cli, ["watch", "remove", added["id"]])
    assert json.loads(removed.output)["status"] == "removed"
    assert run.invoke(cli, ["watch", "list", "--format", "telegram"]).output == "No watches\n"
    assert run.invoke(cli, ["watch", "remove", added["id"]]).exit_code == 1
