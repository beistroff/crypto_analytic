# sentinel

What is left of the first CLI here: the model experiment (finished on 19 Nov, kept as history) and Naive Bayes. The commands the agent runs, `sentinel snapshot`, `market`, `news`, `watch`, `trade`, `predict`, `paper` and the rest, now live in [marketpigeon](https://github.com/beistroff/marketpigeon), which this package installs.

## Install

Python 3.12 or newer and git. From the repository root:

```bash
python -m pip install -c constraints.txt -e ".[ec2]"
```

The version of marketpigeon is pinned in [`pyproject.toml`](../pyproject.toml). To move to a newer one, change the tag there and reinstall.

## Commands

| Command | What it does |
| --- | --- |
| `sentinel-experiment run [--slot 00\|08\|16]` | One run of [`experiment.yaml`](../experiment.yaml): a snapshot per coin, one call per model arm on that same snapshot |
| `sentinel-experiment nb build-dataset [--days 1095]` | Daily features and next-day returns of the experiment's coins, stored in S3 |
| `sentinel-experiment nb train [--dataset KEY]` | Trains the model and prints a walk-forward report |
| `sentinel-experiment nb check SYMBOL` | The model's chance that the coin closes higher the next day, with the features behind it. A weak second opinion, never a signal by itself |

They need AWS credentials, the DynamoDB table `sentinel-sim` and, for Naive Bayes, an S3 bucket (`OPENCLAW_S3_BUCKET`, default `openclaw-files`). A run also needs `SENTINEL_KEYS=/sentinel/` and a key for each model provider in `experiment.yaml`: `/sentinel/gemini_api_key`, `/sentinel/anthropic_api_key`, `/sentinel/deepseek_api_key` (the GPT arm runs through a logged-in `openclaw` binary instead).
