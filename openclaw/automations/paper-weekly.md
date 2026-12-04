Weekly report for the paper book `{book}` (simulated money). Run `sentinel` as `/home/ubuntu/sentinel/venv/bin/sentinel`, one command per call.

1. `sentinel paper report --book {book} --days 7 --format telegram`: the report's numbers. Send its lines first, exactly as printed.
2. `sentinel paper report --book {book} --days 7`: the same week as JSON, with every trade and its reason.
3. Under the numbers, 2 or 3 highlights in plain words: what worked, what did not, and how the book stands against both baselines. One week proves little; say so when the gap is small.
4. At most 2 lessons that this week's trades show, written into the `## {book}` section of `memory/test-lessons-learned.md` (add the section if it is missing):
   - one line each: `- lesson (seen N, since YYYY-MM-DD)`; a lesson seen again raises its N
   - at most 8 lines in the section; remove a lesson this week's trades contradicted
   - this section only: a paper lesson moves into `AGENTS.md` or `memory/lessons_learned.md` only with your human's yes
5. Last line: `Lessons: added ..., removed ...` or `Lessons: no change`, so the record shows when the book's rules changed.

The whole message is about 12 lines.
