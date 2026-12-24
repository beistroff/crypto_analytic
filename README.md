# crypto_analytic

A low-risk crypto analyst for spot trading that you chat with in a messenger (Telegram, Discord or any other that OpenClaw supports). Code fetches the market data and computes the signals, BTC first; the agent reads them and suggests; you place the trades yourself.

## Contents

- [Agent mindset](#agent-mindset)
- [How it works](#how-it-works)
- [Agent context and knowledge sharing](#agent-context-and-knowledge-sharing)
- [Repository](#repository)
- [Getting started](#getting-started)

## Agent mindset

The core philosophy of this agent is to operate with a **low-risk profile**. It is not designed for high-frequency trading or chasing speculative rallies. Instead, it focuses on:

- **Consistency**: Making small, regular trades.
- **Data-Driven Suggestions**: Providing analysis based on market data from CoinMarketCap and public exchange feeds, and on the latest news, to support user decisions.
- **Capital Preservation**: Prioritizing slow and steady growth over risky, high-reward strategies.

## How it works

The agent runs wherever OpenClaw runs: a cloud VM (AWS, Azure, GCP), your own server or a local PC. It never calls data APIs or holds their keys itself: it runs `sentinel` commands, which return a short summary for it to reason over.

The diagram shows the idea, with my own setup as the example:

```mermaid
flowchart LR
    User(("You")) <-->|"messenger<br/>(e.g. Telegram)"| Agent

    subgraph Host["Any machine (e.g. AWS EC2)"]
        Agent["OpenClaw agent"] -->|"runs"| Sentinel["sentinel CLI<br/>fetches data, computes signals"]
    end

    Sentinel -->|"reads keys"| Secrets[("Secret store<br/>e.g. SSM Parameter Store")]
    Sentinel -->|"market data, news"| Data["CoinMarketCap, OKX, Kraken,<br/>NewsAPI, RSS feeds"]
    Sentinel -->|"trades, watches, predictions"| Journal[("Journal database<br/>e.g. DynamoDB")]
    Host -->|"daily backup"| Backup[("Backup storage<br/>e.g. S3")]
    User -.->|"trades by hand"| Exchange["Crypto exchange"]
```

**What works today:** market data from public sources runs on any machine with no account. Keys can come from environment variables and the trade journal from a local file; watches, predictions and backups are built for AWS so far.

## Agent context and knowledge sharing

It is important to understand that this repository contains the core, shareable logic for the agent, but not its full operational context (e.g., memory, specific lessons learned from individual trades).

- **Separation of Concerns**: The agent's dynamic "mindset" and experience live on the machine it runs on and in its backups (in my setup, EC2 and S3), not in this Git repository. This keeps the codebase clean and focused on the agent's fundamental capabilities.
- **Collaborative Knowledge**: A key future goal is to enable knowledge sharing between different users' agents. For example, `lessons_learned.md` files from multiple users could be merged. By combining diverse experiences, the agent's understanding of the market becomes more robust and sophisticated over time.

## Repository

| Path | What is in it |
| --- | --- |
| [marketpigeon](https://github.com/beistroff/marketpigeon) (own repo) | The CLI the agent runs as `sentinel`: commands, keys it needs, settings |
| [`sentinel/`](sentinel/README.md) | The model experiment and Naive Bayes, on top of it |
| [`openclaw/`](openclaw/README.md) | The agent's workspace, and how I bootstrap and onboard it on my instance |
| [`terraform/`](terraform/README.md) | My AWS setup as an example: state bucket, DynamoDB, IAM, EC2 |
| `ops/` | Backup, share-sync and system report scripts |
| `experiment.yaml`, `analysis/` | The finished model comparison (`sentinel-experiment run`) and its statistics, kept as history |
| `docs/` | The implementation plan and the release steps |

## Getting started

Python 3.12 or newer:

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install
sentinel snapshot ETH                               # public data, no key
```

`make test` and `make lint` run the tests (no network) and ruff.

Keys belong in a secure secret store, never in the code: the macOS Keychain or Windows Credential Manager on a local machine, or Azure Key Vault, GCP Secret Manager or AWS SSM Parameter Store in the cloud. `sentinel` reads them from environment variables, or from SSM when `SENTINEL_KEYS` holds their path.

In my setup they are `SecureString` parameters under `/sentinel/`, so `SENTINEL_KEYS=/sentinel/` (the names are in [marketpigeon's AWS notes](https://github.com/beistroff/marketpigeon/blob/main/docs/aws.md)). Keep them out of your shell history:

```bash
read -s KEY   # paste the key, press Enter
aws ssm put-parameter --name /sentinel/cmc_api_key --type SecureString --value "$KEY" --overwrite
unset KEY
```

Then prepare a machine for the agent (I create mine with [`terraform/`](terraform/README.md)) and onboard it with the steps in [`openclaw/`](openclaw/README.md).
