"""``sentinel-experiment`` command line: the model comparison and Naive Bayes.

Kept apart from ``sentinel`` because the runner imports every model SDK, which costs
seconds on each start; the commands the agent runs never need them.
"""

from __future__ import annotations

import click

from sentinel import __version__, log, views
from sentinel.cli import FORMAT, _emit, _source_errors
from sentinel.nb import check, history, train
from sentinel.predict import runner


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="sentinel-experiment")
def cli() -> None:
    """The model comparison and Naive Bayes (frozen since the experiment ended)."""
    log.setup()


@cli.command("run")
@click.option(
    "--slot",
    type=click.Choice(runner.SLOTS),
    help="UTC hour of the run (default: the current slot), e.g. --slot 08.",
)
@FORMAT
@_source_errors
def experiment_run(slot: str | None, fmt: str) -> None:
    """One run: a snapshot per coin, a call per arm (an OpenClaw automation ran this at
    00:05, 08:05 and 16:05 UTC and sent this line to Telegram)."""
    _emit(views.experiment_ran(runner.run(slot)), fmt)


@cli.group()
def nb() -> None:
    """Naive Bayes: a second opinion from market history, never the source of truth."""


@nb.command("build-dataset")
@click.option(
    "--days",
    type=click.IntRange(400, 1500),
    default=1095,
    help="How many days of history, 400 to 1500, e.g. --days 730.",
)
@FORMAT
@_source_errors
def nb_build_dataset(days: int, fmt: str) -> None:
    """Daily features and next-day returns of the experiment coins, stored in S3."""
    _emit(views.dataset_built(history.build(days, runner.load().coins)), fmt)


@nb.command("train")
@click.option(
    "--dataset",
    "key",
    help="S3 key of a dataset (default: the newest), e.g. --dataset datasets/nb/2026-11-01.csv.gz.",
)
@FORMAT
@_source_errors
def nb_train(key: str | None, fmt: str) -> None:
    """Walk-forward report, then the model on every day of the dataset, stored in S3."""
    _emit(views.model_trained(train.train(key)), fmt)


@nb.command("check")
@click.argument("symbol")
@FORMAT
@_source_errors
def nb_check(symbol: str, fmt: str) -> None:
    """P(next day up) for a coin from the stored model, and the features behind it."""
    _emit(views.nb_checked(check.check(symbol)), fmt)
