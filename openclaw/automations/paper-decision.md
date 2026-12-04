Paper decision for the book `{book}`. A paper book is simulated money: it tests whether you can grow it on your own, judged after at least 8 weeks against keeping the cash and against holding BTC, after fees. In this run "portfolio", "cash" and "positions" mean this paper book, and every trade goes through `sentinel paper`; your human's real journal (`sentinel trade`, `sentinel portfolio`) stays out of this run. Run `sentinel` as `/home/ubuntu/sentinel/venv/bin/sentinel`, one command per call.

1. `sentinel paper status --book {book}`: cash, positions and value against holding BTC. Run it first every time: it also saves today's value point for the weekly report.
2. Read the `## {book}` section of `memory/test-lessons-learned.md`: lessons from this book's own trades. The other sections belong to other books.
3. Read the market as for any analysis, BTC first: `sentinel market scan`, then `sentinel snapshot SYM` for each coin you hold or consider (at most 4 snapshots).
4. Decide for each position: keep, sell part, or sell all; then whether to buy. Doing nothing is a normal result. The book holds spot coins from the top 50 by market cap, sized as `AGENTS.md` says, in % of the book's cash. The next check is tomorrow's run, so a position you keep must be fine for a day on its own.
5. Trade with a one-line reason; the weekly report quotes it:
   - `sentinel paper buy SYM --book {book} --usdt N --note "reason"`
   - `sentinel paper sell SYM --book {book} --pct P --note "reason"` (`--pct 100` sells all)

   Code sets the price and the 0.1 % fee. A refused trade (too little cash, not in the top 50) stays refused for this run.
6. Reply in at most 3 lines: each trade with its reason, or `No trade: <reason>`.
