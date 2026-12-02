# crypto_analytic

A low-risk crypto analyst for spot trading that you chat with on Telegram. Code fetches the market data and computes the signals, BTC first; the agent reads them and suggests; you place the trades yourself.

## Contents

- [How it works](#how-it-works)
- [Repository](#repository)
- [Getting started](#getting-started)

## How it works

The agent (OpenClaw on an EC2 instance) never calls data APIs or holds their keys itself: it runs `sentinel` commands, which return a short summary for it to reason over.

```mermaid
flowchart LR
    User(("You")) <-->|"Telegram"| Agent

    subgraph EC2["AWS EC2 (Terraform)"]
        Agent["OpenClaw agent"] -->|"runs"| Sentinel["sentinel CLI<br/>fetches data, computes signals"]
    end

    Sentinel -->|"reads keys"| SSM[("SSM Parameter Store")]
    Sentinel -->|"market data, news"| Data["CoinMarketCap, OKX, Kraken,<br/>NewsAPI, RSS feeds"]
    Sentinel -->|"journals"| DDB[("DynamoDB<br/>trades, watches, predictions")]
    EC2 -->|"daily backup"| S3[("S3")]
    User -.->|"trades by hand"| Exchange["Crypto exchange"]
```

The agent's memory lives on the instance and in the S3 backups, not in this repository.

## Repository

| Path | What is in it |
| --- | --- |
| [`sentinel/`](sentinel/README.md) | The CLI: commands, keys it needs, settings |
| [`openclaw/`](openclaw/README.md) | The agent's workspace, the instance bootstrap and the onboarding steps |
| [`terraform/`](terraform/README.md) | The AWS setup: state bucket, DynamoDB, IAM, EC2 |
| `ops/` | Backup, share-sync and system report scripts |
| `experiment.yaml`, `analysis/` | The model comparison and its statistics |
| `docs/` | The implementation plan and the release steps |
| `legacy/` | The old standalone scripts |

## Getting started

Python 3.12 or newer:

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install
sentinel snapshot ETH                               # public data, no key
```

`make test` and `make lint` run the tests (no network) and ruff.

The keys go into SSM Parameter Store as `SecureString` under `/sentinel/` (the names are in the [sentinel README](sentinel/README.md#what-it-needs)). Keep them out of your shell history:

```bash
read -s KEY   # paste the key, press Enter
aws ssm put-parameter --name /sentinel/cmc_api_key --type SecureString --value "$KEY" --overwrite
unset KEY
```

Then create the infrastructure with [`terraform/`](terraform/README.md) and onboard the agent with [`openclaw/`](openclaw/README.md).
