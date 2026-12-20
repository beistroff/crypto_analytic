"""The experiment and Naive Bayes results as JSON or a Telegram line."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from marketpigeon.views.common import View

from sentinel.nb.check import Check
from sentinel.nb.history import Built
from sentinel.nb.train import Trained

if TYPE_CHECKING:  # the runner imports every model SDK, which only `run` needs
    from sentinel.predict.runner import RunResult


def experiment_ran(result: RunResult) -> View:
    """One line, sent to Telegram after each run."""
    data = asdict(result)
    data["cost_usd"] = round(result.cost_usd, 4)
    if result.ended:
        return View(data, f"Run {result.date} {result.slot}: experiment ended {result.ended}")
    arms = ", ".join(
        f"{name} {n}" + (f" ({result.invalid[name]} invalid)" if result.invalid[name] else "")
        for name, n in result.stored.items()
    )
    line = f"Run {result.date} {result.slot}: {arms or 'no calls'}; ${result.cost_usd:.4f}"
    if result.skipped:
        line += f"; {result.skipped} done before"
    for name, coins in result.failed.items():
        line += f"; {name} failed: {', '.join(coins)}"
    if result.missing:
        line += f"; no snapshot: {', '.join(result.missing)}"
    return View(data, line)


def dataset_built(built: Built) -> View:
    rows = sum(built.rows.values())
    line = (
        f"Dataset {built.key}: {rows} rows, {built.first} to {built.last}, {len(built.rows)} coins"
    )
    if built.missing:
        line += f"; no candles: {', '.join(built.missing)}"
    return View(asdict(built), line)


def model_trained(trained: Trained) -> View:
    """The stored model and its walk-forward scores against the two baselines."""
    report = trained.report
    lines = [
        f"Model {trained.key}: {trained.train_rows} rows to {trained.trained_until}",
        f"Walk-forward: {report['folds']} months, {report['test_rows']} rows, "
        f"{report['test_up_pct']} % up",
    ]
    for name in ("nb", "logreg", "base"):
        s = report[name]
        lines.append(
            f"{name}: accuracy {s['accuracy']}, Brier {s['brier']}, log-loss {s['log_loss']}"
        )
    return View(asdict(trained), "\n".join(lines))


def nb_checked(check: Check) -> View:
    """NB's chance that the next day closes up, with the features behind it."""
    data = {**asdict(check), "p_up": round(check.p_up, 4)}
    data["top"] = [{"feature": f, "category": c, "ratio": round(r, 3)} for f, c, r in check.top]
    because = ", ".join(f"{f} {c} x{r:.2f}" for f, c, r in check.top)
    line = (
        f"{check.symbol}: P(up the day after {check.day}) {check.p_up:.2f} "
        f"(Naive Bayes, about 53 % right on direction); {because}"
    )
    return View(data, line)
