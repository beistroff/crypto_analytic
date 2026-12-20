import json
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from marketpigeon.data import SourceError
from marketpigeon.predict.validator import PredictionOut
from marketpigeon.store.sim import PredictionRepo
from marketpigeon.views import prediction

from sentinel import views
from sentinel.llm import LLMError, Usage, anthropic_, deepseek, gemini, openai_
from sentinel.nb.check import Check
from sentinel.predict import gate, runner

NOW = datetime(2026, 10, 17, 12, 20, tzinfo=UTC)  # the `trending` clock: the 08 slot

CALL = {
    "btc_context": "BTC risk_on, above both averages",
    "action": "BUY",
    "direction": "UP",
    "confidence": 0.6,
    "horizon_h": 24,
    "entry": 100.0,
    "target": 103,
    "stop": 98,
    "reasons": ["uptrend"],
}
EXPERIMENT = """
horizon_h: 24
coins: [XRP, SOL, NOPE]
arms:
  - {name: A, provider: gemini, model: flash-lite, prompt: freeform}
  - {name: B, provider: anthropic, model: claude-haiku-5-5, prompt: structured}
  - {name: C, provider: gemini, model: flash, prompt: structured, sample: 1, attempts: 1}
  - {name: D, provider: gemini, model: pro, prompt: structured, sample: 1}
"""


def test_run_calls_every_arm_once_per_slot(trending, tables, tmp_path, monkeypatch):
    path = tmp_path / "experiment.yaml"
    path.write_text(EXPERIMENT, encoding="utf-8")
    calls, attempts = [], {}

    def fake(model, system, user, schema, tries):
        calls.append((model, user))
        attempts[model] = tries
        if model == "claude-haiku-5-5" and "SOL" in user:
            raise KeyError("choices")  # a reply no client turned into an LLMError
        entry = 90.0 if model == "claude-haiku-5-5" else 100.0  # B's entry is off: invalid
        return schema(**{**CALL, "entry": entry}), Usage(model, 1000, 200, 900, 0.0002)

    monkeypatch.setattr(runner, "CALLERS", {"gemini": fake, "anthropic": fake})
    monkeypatch.setattr(runner, "_now", lambda: NOW)

    result = runner.run(path=path)
    # NOPE has no candles; C and D share this slot's random coin, SOL; B failed on SOL.
    assert (result.slot, result.stored, result.invalid) == (
        "08",
        {"A": 2, "B": 1, "C": 1, "D": 1},
        {"A": 0, "B": 1, "C": 0, "D": 0},
    )
    assert (result.failed, result.missing) == ({"B": ["SOL"]}, ["NOPE"])
    assert (attempts["flash"], attempts["pro"]) == (1, 3)  # C: no retry, D: the default
    assert "BTC first" in calls[1][1] and "BTC first" not in calls[0][1]  # A freeform, B structured
    assert views.experiment_ran(result).text == (
        "Run 2026-10-17 08: A 2, B 1 (1 invalid), C 1, D 1; $0.0010; B failed: SOL; "
        "no snapshot: NOPE"
    )

    preds = {(p.symbol, p.arm): p for p in PredictionRepo().logged(["2026-10-17"])}
    assert {("SOL", "C"), ("SOL", "D")} <= preds.keys()
    xrp = preds["XRP", "B"]
    assert (xrp.source, xrp.slot, xrp.model_version, xrp.tokens_out) == (
        "scheduled",
        "08",
        "claude-haiku-5-5",
        200,
    )
    assert xrp.snapshot["btc_regime"] == "risk_on" and xrp.snapshot_ref == "2026-10-17T12:20:00Z"
    shown = json.loads(json.dumps(prediction(xrp).data))  # what `predict show` prints
    assert (shown["tokens_in"], shown["cost_usd"], shown["latency_ms"]) == (1000, 0.0002, 900)
    snap = tables.get_item(
        TableName="sentinel-sim", Key={"PK": {"S": "SNAP#XRP"}, "SK": {"S": xrp.snapshot_ref}}
    )["Item"]
    payload = json.loads(snap["payload"]["S"])
    assert payload["coin_news"] is None and "news" not in payload["missing"]
    assert trending.news.seen == []  # no NewsAPI request

    calls.clear()
    again = runner.run(path=path)
    assert [model for model, _ in calls] == ["claude-haiku-5-5"]  # only B on SOL again
    assert again.skipped == 5 and again.failed == {"B": ["SOL"]}

    calls.clear()
    path.write_text(EXPERIMENT + "end_date: 2026-10-17\n", encoding="utf-8")
    ended = runner.run(path=path)
    assert calls == [] and views.experiment_ran(ended).text == (
        "Run 2026-10-17 08: experiment ended 2026-10-17"
    )


def test_an_entry_the_scorer_cannot_grade_is_refused():
    for entry in (0, float("nan")):
        with pytest.raises(ValueError, match="entry"):
            PredictionOut(**{**CALL, "entry": entry})


def test_gate_fires_only_when_nb_contradicts_a_confident_call():
    buy = PredictionOut(**CALL)  # confidence 0.6
    sell = PredictionOut(
        **{**CALL, "action": "SELL", "direction": "DOWN", "target": 97, "stop": 102}
    )
    assert gate.triggered(buy, 0.45) and not gate.triggered(buy, 0.46)
    assert gate.triggered(sell, 0.55) and not gate.triggered(sell, 0.54)
    assert not gate.triggered(PredictionOut(**{**CALL, "confidence": 0.59}), 0.3)
    assert not gate.triggered(PredictionOut(**{**CALL, "action": "HOLD"}), 0.3)


GATED = """
horizon_h: 24
coins: [XRP, SOL]
arms:
  - {name: A, provider: gemini, model: flash-lite, prompt: structured}
  - {name: AG, provider: gemini, model: flash-lite, prompt: structured, gate: A}
"""


def test_gated_arm_rechecks_only_when_nb_disagrees(trending, tables, tmp_path, monkeypatch):
    path = tmp_path / "experiment.yaml"
    path.write_text(GATED, encoding="utf-8")
    users = []

    def fake(model, system, user, schema, tries):
        users.append(user)
        held = {"action": "HOLD", "direction": "FLAT", "target": None, "stop": None}
        answer = {**CALL, **(held if "second opinion" in user else {})}
        return schema(**answer), Usage(model, 1000, 200, 900, 0.0)

    p_up = {"XRP": 0.40}  # no model answer for SOL in the first run

    def nb(symbol):
        if symbol not in p_up:
            raise SourceError("no model yet")
        return Check(symbol, "2026-10-16", p_up[symbol], [("weekday", "sat", 1.1)], "models/nb/x")

    monkeypatch.setattr(runner, "CALLERS", {"gemini": fake})
    monkeypatch.setattr(runner, "_now", lambda: NOW)
    monkeypatch.setattr(runner.nb_check, "check", nb)

    result = runner.run(path=path)
    assert (result.stored, result.failed) == ({"A": 2, "AG": 1}, {"AG": ["SOL"]})
    assert len(users) == 3  # A on XRP, XRP's re-check, A on SOL
    assert "0.40" in users[1] and "weekday sat (x1.10)" in users[1]

    p_up["SOL"] = 0.50
    again = runner.run(path=path)  # SOL's A answer comes from the table: no new call
    assert (again.stored, len(users)) == ({"AG": 1}, 3)

    preds = {(p.symbol, p.arm): p for p in PredictionRepo().logged(["2026-10-17"])}
    xrp, sol = preds["XRP", "AG"], preds["SOL", "AG"]
    assert (xrp.action, xrp.gate_triggered, xrp.original_action, xrp.revised) == (
        "HOLD",
        True,
        "BUY",
        True,
    )
    assert xrp.nb_p_up == Decimal("0.4") and xrp.prompt_hash != preds["XRP", "A"].prompt_hash
    assert json.loads(json.dumps(prediction(xrp).data))["nb_p_up"] == 0.4
    assert (sol.action, sol.gate_triggered, sol.revised, sol.tokens_in) == ("BUY", False, False, 0)


def test_clients_return_the_answer_with_tokens_and_cost(monkeypatch):
    monkeypatch.setattr(anthropic_.aws, "get_secret", lambda name: "test")
    monkeypatch.setattr(gemini.aws, "get_secret", lambda name: "test")
    claude = SimpleNamespace(
        parsed_output=PredictionOut(**CALL),
        stop_reason="end_turn",
        model="claude-haiku-5-5",
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=200,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=2000,
        ),
    )
    sent = {}

    def parse(**params):
        sent.update(params)
        return claude

    fake_messages = SimpleNamespace(parse=parse)
    monkeypatch.setattr(
        anthropic_.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=fake_messages)
    )
    out, usage = anthropic_.call("claude-haiku-5-5", "system", "user", PredictionOut)
    assert out.action == "BUY" and sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    # (1000 + 2000 cached at a tenth) x $0.10 + 200 x $0.50, per million tokens
    assert (usage.tokens_in, usage.tokens_out, round(usage.cost_usd, 8)) == (3000, 200, 0.00022)
    claude.parsed_output, claude.stop_reason = None, "refusal"
    with pytest.raises(LLMError, match="refusal"):
        anthropic_.call("claude-haiku-5-5", "system", "user", PredictionOut)

    def broke(**_):
        reply = httpx.Response(400, request=httpx.Request("POST", "https://api.anthropic.com"))
        body = {"error": {"type": "invalid_request_error", "message": "Credit balance too low"}}
        raise anthropic_.anthropic.APIStatusError("Error code: 400", response=reply, body=body)

    fake_messages.parse = broke
    with pytest.raises(LLMError, match="anthropic 400: Credit balance too low"):
        anthropic_.call("claude-haiku-5-5", "system", "user", PredictionOut)

    answer = SimpleNamespace(
        text=json.dumps(CALL),
        model_version="gemini-3.5-flash-lite-001",
        usage_metadata=SimpleNamespace(
            prompt_token_count=900, candidates_token_count=150, thoughts_token_count=50
        ),
    )
    models = SimpleNamespace(generate_content=lambda **_: answer)
    monkeypatch.setattr(gemini.genai, "Client", lambda **_: SimpleNamespace(models=models))
    out, usage = gemini.call("gemini-3.5-flash-lite", "system", "user", PredictionOut)
    assert out.entry == 100.0
    assert usage == Usage("gemini-3.5-flash-lite-001", 900, 200, usage.latency_ms, 0.0)
    answer.text = '{"action": "BUY"}'
    with pytest.raises(LLMError, match="not in the schema"):
        gemini.call("gemini-3.5-flash-lite", "system", "user", PredictionOut)

    def quota(**_):
        error = {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}
        raise gemini.errors.ClientError(429, {"error": error})

    models.generate_content = quota
    with pytest.raises(LLMError, match="gemini 429 RESOURCE_EXHAUSTED: Quota exceeded"):
        gemini.call("gemini-3.5-flash-lite", "system", "user", PredictionOut)

    def lost(**_):
        raise httpx.ConnectError("connection reset")  # after the SDK's own retries

    models.generate_content = lost
    with pytest.raises(LLMError, match="ConnectError"):
        gemini.call("gemini-3.5-flash-lite", "system", "user", PredictionOut)


def test_deepseek_answers_in_the_schema_and_retries_an_overload(monkeypatch):
    monkeypatch.setattr(deepseek.aws, "get_secret", lambda name: "test")
    monkeypatch.setattr(deepseek, "RETRY_DELAY_S", 0)
    monkeypatch.setattr(deepseek, "PEAK_HOURS", ())  # off-peak prices
    answer = {
        "model": "deepseek-v4.1-flash-1017",
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(CALL)}}],
        "usage": {"prompt_tokens": 3000, "completion_tokens": 200, "prompt_cache_hit_tokens": 2000},
    }
    replies = [(503, {"error": {"message": "Server busy"}}), (200, answer)]
    replies.append((402, {"error": {"message": "Insufficient Balance"}}))
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs["json"])
        status, body = replies.pop(0)
        return SimpleNamespace(status_code=status, json=lambda: body, text="")

    monkeypatch.setattr(deepseek.net, "session", lambda source: SimpleNamespace(post=post))
    out, usage = deepseek.call("deepseek-flash", "system", "user", PredictionOut)
    assert out.action == "BUY" and len(sent) == 2  # the 503 was retried
    assert sent[0]["thinking"] == {"type": "disabled"}
    assert "JSON schema" in sent[0]["messages"][0]["content"]
    # (1000 + 2000 cached at a fiftieth) x $0.15 + 200 x $0.60, per million tokens
    assert (usage.tokens_in, usage.tokens_out, round(usage.cost_usd, 8)) == (3000, 200, 0.000276)
    with pytest.raises(LLMError, match="deepseek 402: Insufficient Balance"):
        deepseek.call("deepseek-flash", "system", "user", PredictionOut, attempts=1)


def test_gpt_reads_the_answer_from_openclaw(monkeypatch):
    envelope = {"ok": True, "model": "gpt-6-luna", "outputs": [{"text": json.dumps(CALL)}]}
    stdout = "13:51:14 [model-fetch] response status=200\n" + json.dumps(envelope)
    runs = []

    def run(command, **_):
        runs.append(command)
        return SimpleNamespace(stdout=stdout, stderr="", returncode=0)

    monkeypatch.setattr(openai_.subprocess, "run", run)
    out, usage = openai_.call("gpt-6-luna", "system", "user", PredictionOut)
    assert out.action == "BUY" and usage == Usage("gpt-6-luna", 0, 0, usage.latency_ms, 0.0)
    command = runs[0]
    assert command[-3:] == ["--thinking", "off", "--json"] and "openai/gpt-6-luna" in command
    assert "JSON schema" in command[command.index("--prompt") + 1]
    stdout = json.dumps({"ok": False, "error": {"message": "usage limit reached"}})
    with pytest.raises(LLMError, match="openai: usage limit reached"):
        openai_.call("gpt-6-luna", "system", "user", PredictionOut)
