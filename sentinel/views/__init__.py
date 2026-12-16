"""Command results in the two output forms: compact JSON for the agent, 5 lines or fewer
for Telegram.

Code does the fetching and arithmetic; the agent only reads the result. Market-wide
context comes first (the agent weighs BTC and the market before a coin), and a source
that fails is reported in ``missing`` instead of failing the whole command.

One module per command group (``market``, ``alerts``, ``predict``, ``portfolio``);
``common`` holds ``View`` and the shared formats. Callers use ``views.<name>``.
"""

from sentinel.views.alerts import (
    news_alerted,
    watch_added,
    watch_checked,
    watch_list,
    watch_removed,
)
from sentinel.views.common import View
from sentinel.views.market import brief, candles, news, overview, scan, snapshot, world_news
from sentinel.views.portfolio import (
    baseline_set,
    paper_report,
    paper_started,
    paper_status,
    paper_traded,
    portfolio_summary,
    trade_added,
)
from sentinel.views.predict import (
    dataset_built,
    experiment_ran,
    model_trained,
    nb_checked,
    prediction,
    prediction_logged,
    prediction_scored,
    predictions_exported,
)

__all__ = [
    "View",
    "baseline_set",
    "brief",
    "candles",
    "dataset_built",
    "experiment_ran",
    "model_trained",
    "nb_checked",
    "news",
    "news_alerted",
    "overview",
    "paper_report",
    "paper_started",
    "paper_status",
    "paper_traded",
    "portfolio_summary",
    "prediction",
    "prediction_logged",
    "prediction_scored",
    "predictions_exported",
    "scan",
    "snapshot",
    "trade_added",
    "watch_added",
    "watch_checked",
    "watch_list",
    "watch_removed",
    "world_news",
]
