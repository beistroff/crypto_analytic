# crypto_analytic

Oleg, a crypto analyst agent that runs on OpenClaw and answers on Telegram, plus the finished model experiment behind it.

- `openclaw/workspace/` is Oleg's prompt, the product you edit: its rules are for Oleg, not for you. A merged change reaches Oleg only once it is copied to the instance (`docs/RELEASING.md`, step 4).
- The CLI (`pigeon`, alias `sentinel`) lives in [marketpigeon](https://github.com/beistroff/marketpigeon). Change and release it there, then move the pin in `pyproject.toml`. To see what the pinned version returns, read `.venv/Lib/site-packages/marketpigeon/`; a neighbouring clone may be older.
- A rule may name only fields and commands the pinned CLI has.
- `sentinel/` and `analysis/` here are the experiment and Naive Bayes: finished, kept as they are.
- `sentinel watch check` uses up real watches: leave it to the instance.
- This repo is public: balances, positions, names and keys stay out of files, commits and PRs.
