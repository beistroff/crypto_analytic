import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from sentinel.cli import cli
from sentinel.data import cmc, exchange


@pytest.fixture
def market(monkeypatch):
    prices = {"BTC": 100000.0, "SOL": 100.0}
    monkeypatch.setattr(exchange, "candles", lambda s, tf, limit: SimpleNamespace(price=prices[s]))
    top = [SimpleNamespace(symbol=s) for s in ("BTC", "SOL")]
    monkeypatch.setattr(cmc, "listings", lambda limit: top)
    return prices


def _run(*args):
    result = CliRunner().invoke(cli, ["paper", *args, "--book", "test"])
    return result.exit_code, json.loads(result.stdout)


def test_book_trades_at_market_price_with_fees_and_reports(market):
    assert _run("start")[1]["btc_price"] == 100000.0
    assert _run("start")[1]["error"].startswith("paper book 'test' exists")

    code, bought = _run("buy", "sol", "--usdt", "1000", "--note", "breakout")
    assert (code, bought["qty"], bought["fee"]) == (0, 9.99, 1.0)
    assert "cash is 1000.00" in _run("buy", "SOL", "--usdt", "1001", "--note", "x")[1]["error"]
    assert "not in the top 50" in _run("buy", "PEPE", "--usdt", "10", "--note", "x")[1]["error"]

    market.update(SOL=120.0, BTC=90000.0)
    code, sold = _run("sell", "SOL", "--pct", "50", "--note", "target")
    # 4.995 SOL for 599.40, less the 0.60 fee, against 500 of cost.
    assert (sold["usdt"], sold["pnl"], sold["pnl_pct"]) == (598.8, 98.8, 19.76)
    status = _run("status")[1]
    assert (status["value"], status["positions"][0]["note"]) == (2198.2, "breakout")

    market["SOL"] = 60.0
    report = _run("report")[1]
    assert (report["value"], report["btc_hold"], report["total_pct"]) == (1898.5, 1798.2, -5.07)
    assert (report["worst_drop_pct"], report["btc_worst_drop_pct"]) == (-13.63, -10.0)
    assert (report["buys"], report["sells"], report["fees"]) == (1, 1, 1.6)
    assert [t["note"] for t in report["trades"]] == ["breakout", "target"]
    text = CliRunner().invoke(cli, ["paper", "report", "--book", "test", "--format", "telegram"])
    assert "Best: SOL +$98.80 (+19.8%): target" in text.stdout
