#!/usr/bin/env python3
"""Put the FIRE TIME in every routine's conversation title.

New shape: `[<DD-MM>] <HH:MM> · <NN>-<routine name>` — the date stays first (the user's own
scan convention, and the auditor's "did this fire ever start?" signal still works, because
the platform's fallback title is still `[cron] <file>.md`), and the clock comes next, so the
conversation list sorts by the day instead of by routine number.

The time is written LITERALLY into each prompt, so the model never has to work it out and
never has to convert a cron expression. Two slots of one task (#17) carry their own times
and are patched by hand.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "cloud-prompts", "cron-prompts")

TIMES = {
    "01-weekly-mcp-health-check.md": "02:00",
    "02-asia-pre-market-reactions.md": "06:30",
    "04-reversal-bullish-3:55.md": "15:40",
    "04b-reversal-bullish-settled.md": "16:25",
    "05-eod-international-daily.md": "16:30",
    "06-stock-screener-pattern-study-backlog.md": "15:00",
    "07-stock-screener-focus-rvol-09:45.md": "09:45",
    "08-stock-screener-pre-market-gapper.md": "08:34",
    "09-stock-screener-daily-sweep-18:30.md": "18:30",
    "10-stock-screener-breadth-snapshot.md": "14:00",
    "12-cross-asset-correlation-snapshot.md": "10:00",
    "13-macro-calendar-midweek.md": "14:00",
    "14-macro-calendar-week-ahead.md": "15:00",
    "15-earnings-reaction-scanner.md": "08:00",
    "15b-earnings-reaction-settlement.md": "12:15",
    "15c-earnings-reaction-bell.md": "16:05",
    "16-unusual-options-flow-daily.md": "16:35",
    "17b-us-stocks-in-play-settlement.md": "17:10",
    "19-earnings-reminder-daily.md": "03:30",
    "20-eod-watchlist-csv-snapshot.md": "16:00",
    "22-weekly-market-recap-preview.md": "17:47",
    "23-agentic-post-market-brief.md": "22:30",
    "26-agentic-pre-market-brief.md": "08:30",
    "26b-agentic-pre-market-brief-refresh-0920.md": "09:20",
    "90-delivery-auditor.md": "07:00",
    "91-schedule-drift-guard.md": "04:05",
    "92-preopen-catalyst-capture.md": "08:30",
    "92a-preopen-catalyst-capture-0830.md": "08:30",
    "92b-preopen-catalyst-capture-0950.md": "09:50",
    "93-daily-desk-digest.md": "23:20",
}

NOTE = ("The time is THIS routine's scheduled fire time in ET ({t}); it is part of the title so "
        "the conversation list sorts by the clock, not by routine number.")


def patch(fname, t):
    path = os.path.join(ROOT, fname)
    src = open(path, encoding="utf-8").read()
    lines = src.splitlines(True)
    i0 = next((i for i, l in enumerate(lines) if l.startswith("2. Build the title:")), None)
    i1 = next((i for i, l in enumerate(lines) if l.startswith("3. Set it with one call")), None)
    if i0 is None or i1 is None:
        return None
    block = "".join(lines[i0:i1])
    if "[<DD-MM>] %s ·" % t in block:
        return "already"
    block = block.replace("[<DD-MM>] ", "[<DD-MM>] %s · " % t, 1)
    # the Example line(s) carry the same shape
    block = re.sub(r"\[(\d\d-\d\d)\] ", r"[\1] %s · " % t, block)
    # append the note at the end of the title block
    block = block.rstrip() + "\n   " + NOTE.format(t=t) + "\n\n"
    new = "".join(lines[:i0]) + block + "".join(lines[i1:])
    open(path, "w", encoding="utf-8").write(new)
    return "patched"


if __name__ == "__main__":
    for fname, t in sorted(TIMES.items()):
        print("%-52s %s" % (fname, patch(fname, t)))
