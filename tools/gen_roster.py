#!/usr/bin/env python3
"""
Generate the cloud cron roster from LIVE sources:
  - the scheduler (cron_read view=list)  -> supplied as JSON on stdin or --tasks FILE
  - the outputs repo (origin/main)       -> artifact presence + last-delivered date

Writes:
  <out>/ROSTER.md          human-readable roster
  <out>/roster.json        machine-readable roster

Usage:
  python3 gen_roster.py --tasks tasks.json --out /path --repo /path/to/clone
  python3 gen_roster.py --tasks tasks.json --out /path        # skips artifact columns
"""
import argparse, json, os, re, subprocess, sys, datetime, zoneinfo

ET = zoneinfo.ZoneInfo("America/New_York")

# routine key -> (output path template, output dir on the outputs repo, filename suffix)
#
# The artifact DIRECTORY is deliberately shared by several routines (earnings/ holds
# both -reminders.md and -reactions.md; macro-calendar/ holds both -midweek.md and
# -week-ahead.md; daily-screens/ holds seven different screens). Matching on the
# directory alone makes every routine in a shared directory report the NEWEST date
# any sibling produced. The third element is the filename suffix used to keep a
# routine to its OWN artifact.
ARTIFACTS = {
 "01-weekly-mcp-health-check": ("mcp-health/YYYY-Wnn.md", "mcp-health", ".md"),
 "02-asia-pre-market-reactions": ("asia-pre-market/{date}.md", "asia-pre-market", ".md"),
 "04-reversal-bullish-3:55": ("daily-screens/{date}/reversal-bullish-3_55.md", "daily-screens", ("reversal-bullish-3_55.md", "reversal-bullish-3:55.md")),
 "04b-reversal-bullish-settled": ("daily-screens/{date}/reversal-bullish-settled.md", "daily-screens", "reversal-bullish-settled.md"),
 "05-eod-international-daily": ("international-eod/{date}/", "international-eod", ".csv"),
 "06-stock-screener-pattern-study-backlog": ("daily-screens/{date}/weekly-ipo.md", "daily-screens", "weekly-ipo.md"),
 "07-stock-screener-focus-rvol-09:45": ("daily-screens/{date}/focus-rvol-snapshot.md", "daily-screens", "focus-rvol-snapshot.md"),
 "08-stock-screener-pre-market-gapper": ("daily-screens/{date}/pre-market-gapper.md", "daily-screens", "pre-market-gapper.md"),
 "09-stock-screener-daily-sweep-18:30": ("daily-screens/{date}/daily-sweep.md", "daily-screens", "daily-sweep.md"),
 "10-stock-screener-breadth-snapshot": ("daily-screens/{date}/breadth-snapshot.md", "daily-screens", "breadth-snapshot.md"),
 "12-cross-asset-correlation-snapshot": ("cross-asset/{date}.md", "cross-asset", ".md"),
 "13-macro-calendar-midweek": ("macro-calendar/{date}-midweek.md", "macro-calendar", "-midweek.md"),
 "14-macro-calendar-week-ahead": ("macro-calendar/{date}-week-ahead.md", "macro-calendar", "-week-ahead.md"),
 "15-earnings-reaction-scanner": ("earnings/{date}-reactions.md", "earnings", "-reactions.md"),
 "15b-earnings-reaction-settlement": ("earnings/{date}-reactions-settled.md", "earnings", "-reactions-settled.md"),
 "15c-earnings-reaction-bell": ("earnings/{date}-reactions-bell.md", "earnings", "-reactions-bell.md"),
 "16-unusual-options-flow-daily": ("options-flow/{date}.md", "options-flow", ".md"),
 "17-us-stocks-in-play": ("us-stocks-in-play/{date}.md", "us-stocks-in-play", ".md"),
 "17b-us-stocks-in-play-settlement": ("us-stocks-in-play/{date}-settled.md", "us-stocks-in-play", "-settled.md"),
 "19-earnings-reminder-daily": ("earnings/{date}-reminders.md", "earnings", "-reminders.md"),
 "20-eod-watchlist-csv-snapshot": ("us-eod/{date}.csv", "us-eod", ".csv"),
 "22-weekly-market-recap-preview": ("weekly/{date}-preview.md", "weekly", "-preview.md"),
 "23-agentic-post-market-brief": ("daily-briefs/{date}-post-market.md", "daily-briefs", "-post-market.md"),
 "25-ntrt-gap-brief-daily": ("ntrt/{date}.md", "ntrt", ".md"),
 "26-agentic-pre-market-brief": ("daily-briefs/{date}-pre-market.md", "daily-briefs", "-pre-market.md"),
 "26b-agentic-pre-market-brief-refresh-0920": ("daily-briefs/{date}-pre-market-refresh.md", "daily-briefs", "-pre-market-refresh.md"),
 # Added 2027-01-01: cron #93 writes the end-of-day digest. Its own directory, so the
 # suffix filter cannot pick up a sibling's file.
 "93-daily-desk-digest": ("daily-digest/{date}.md", "daily-digest", ".md"),
 # Added 2027-01-01: cron #94 writes the weekly cost board into cost/.
 "94-weekly-cost-board": ("cost/{week}.md", "cost", ".md"),
 # Added 2026-11-12: cron #92's two pre-open checkpoint slots were MISSING from this map,
 # so the roster generator skipped them AND `cloud-prompts/cron-prompts/README.md` rendered
 # their Output column as "—" — the index claimed they wrote nothing while the auditor's own
 # roster table (STEP 4 of cloud-prompts/_shared/auditor-procedure.md) and the ground truth
 # both knew they write preopen-feed/. The suffix tuples carry the SKIPPED marker too: a
 # checkpoint that declines to run still leaves a trace, and counting it as a delivery keeps
 # the staleness check from crying wolf on a routine that is behaving correctly.
 "92a-preopen-catalyst-capture-0830": ("preopen-feed/{date}-0830.md", "preopen-feed",
                                       ("-0830.md", "-0830.jsonl", "-0830.SKIPPED.md")),
 "92b-preopen-catalyst-capture-0950": ("preopen-feed/{date}-0950.md", "preopen-feed",
                                       ("-0950.md", "-0950.jsonl", "-0950.SKIPPED.md")),
 "90-delivery-auditor": ("_audit/status.json (audit/status branch)", "", "status.json"),
}
# Routines that legitimately produce NO artifact file, so no ARTIFACTS entry is possible.
# gen_index.py carries its own NO_ARTIFACT map for the same reason; the two must agree.
NO_ARTIFACT = {"91-schedule-drift-guard"}
# weekly routines get a longer staleness tolerance
# Mirrors cron #90's STEP 4b tolerances, which are the contract. A weekly routine fires every
# 7 days and the audit runs daily, so its age oscillates 0..6 and 7 can never false-positive;
# 9 delayed every weekly finding by 3 days, which is how #14's missed Sunday stayed invisible.
TOLERANCE = {"01-weekly-mcp-health-check":7, "13-macro-calendar-midweek":7,
              "14-macro-calendar-week-ahead":7, "22-weekly-market-recap-preview":7, "94-weekly-cost-board":7,
              "06-stock-screener-pattern-study-backlog":7}
# A routine whose CURRENT schedule has not reached its first fire yet is EXPECTED to be
# absent — it has never had a scheduled chance to run. Reporting it as stale is a false
# positive. Keep this in sync with the NOT_YET_FIRED list in cron #90's prompt.
NOT_YET_FIRED = {"22-weekly-market-recap-preview": "2026-11-01",
                 "14-macro-calendar-week-ahead": "2026-11-01",
                 "17-us-stocks-in-play-open": "2026-11-05",
                 # cron #15b's first fire is 2026-11-11 12:15 ET; before it has
                 # run, an absent settlement artifact is EXPECTED, not stale.
                 "15b-earnings-reaction-settlement": "2026-11-11",
                 # cron #93's first fire is 2027-01-01 23:20 ET.
                 "93-daily-desk-digest": "2027-01-01",
                 # cron #94's first fire is 2027-01-04 06:00 ET.
                 "94-weekly-cost-board": "2027-01-04"}

# A routine whose schedule fires MORE THAN ONCE A DAY publishes more than one artifact.
# #17 (us-stocks-in-play) fires at 09:50 ET (the `open` slot) and 15:50 ET (the `preclose`
# slot) and writes a DIFFERENT file for each. Each slot is checked SEPARATELY: if the open
# slot silently stopped while the preclose kept working, the routine must still read as
# stale — one "Last delivered" for the pair would hide exactly that failure.
# Keyed by routine -> {hour-of-day -> (row label, artifact path, FILENAME REGEX)}.
# The matcher is a regex, not a suffix, and it MUST be anchored: `us-stocks-in-play/` also
# holds `2026-10-29-pre-open.md` (a pre-open digest restored from repo history) and
# `2026-10-13-open.md` (a genuine earlier open-slot board). A suffix filter of "-open.md"
# matches BOTH, so it reports the pre-open file as the open slot's last delivery.
SLOTS = {
 "17-us-stocks-in-play": {
   "9":  ("17-us-stocks-in-play-open", "us-stocks-in-play/{date}-open.md",
          r"^\d{4}-\d{2}-\d{2}-open\.md$"),
   "15": ("17-us-stocks-in-play",      "us-stocks-in-play/{date}.md",
          r"^\d{4}-\d{2}-\d{2}\.md$"),
 },
}
DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
# A WEEK-based filename (mcp-health/2026-W44.md) carries no YYYY-MM-DD. Its ISO week ENDS on
# the Sunday the routine ran: Jan 4 of a year always falls in ISO week 1, so the Sunday of
# week w is Jan 4 + (w-1)*7 days.
WEEK_RE = re.compile(r"(\d{4})-W(\d{2})\.md$")

def key_of(name):
    stem = name[:-3] if name.endswith(".md") else name
    return stem.replace("%3A", ":")

def git_files(repo):
    out = subprocess.run(["git","-C",repo,"ls-tree","-r","--name-only","origin/main"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        sys.stderr.write("git ls-tree failed: %s\n" % out.stderr.strip())
        return []
    return out.stdout.split("\n")

def last_delivered(files, routine, name_re=None):
    """Newest date among the files that belong to THIS routine.

    Filters on directory AND filename suffix, because several routines share a
    directory (earnings/, macro-calendar/, daily-screens/). Without the suffix
    filter, #19 reports #15's newest date and every sibling looks fresh.

    `name_re` narrows the match to ONE slot of a multi-fire routine — see SLOTS. It is
    matched against the BASENAME, so it must be anchored itself."""
    spec = ARTIFACTS.get(routine)
    if not spec: return None
    dirname, suffix = spec[1], spec[2]
    suffixes = (suffix,) if isinstance(suffix, str) else tuple(suffix)
    best = None
    for f in files:
        if not f.startswith(dirname + "/"): continue
        base = f.rsplit("/", 1)[-1]
        if name_re:
            if not re.match(name_re, base): continue
        elif not any(base.endswith(s) for s in suffixes): continue
        for d in DATE_RE.findall(f):
            if best is None or d > best: best = d
        m = WEEK_RE.search(f)
        if m:
            y, w = int(m.group(1)), int(m.group(2))
            d = (datetime.date(y, 1, 4) + datetime.timedelta(days=(w - 1) * 7)).isoformat()
            if best is None or d > best: best = d
    return best

def _not_yet(first_fire, as_of, hh, mm):
    """True while the routine has NOT yet had a scheduled chance to fire.

    A first fire in the future is the obvious case. A first fire that is TODAY
    at a slot time which has not arrived yet is the SAME case: the roster is
    regenerated in the morning, and a routine whose first fire is at 12:15 ET
    has not run yet - calling it stale is a false alarm on the very day it
    starts.
    """
    if not first_fire:
        return False
    if as_of < first_fire:
        return True
    if as_of > first_fire:
        return False
    try:
        now = datetime.datetime.now(ET)
        return (now.hour, now.minute) < (int(hh), int(mm))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True, help="JSON: list of cron_read tasks, or {name: {...}}")
    ap.add_argument("--out", required=True)
    ap.add_argument("--repo", help="clone of the outputs repo (for artifact presence)")
    ap.add_argument("--as-of", default=None, help="ET date (default today in ET)")
    args = ap.parse_args()

    raw = json.load(open(args.tasks))
    # Accept every shape a saved `cron_read view=list` payload comes in:
    # the raw response envelope, {"response": {"tasks": [...]}}, {"tasks": [...]},
    # or a bare task list. The raw envelope used to crash this generator with
    # "TypeError: 'bool' object is not a mapping" - and the raw envelope is
    # exactly what `cron_read` hands you, so the generator could not consume
    # the file it tells you to produce.
    if isinstance(raw, dict):
        if isinstance(raw.get("response"), dict):
            raw = raw["response"]
        if isinstance(raw.get("tasks"), list):
            raw = raw["tasks"]
    tasks = raw
    if isinstance(tasks, dict):
        tasks = [{"cron_name": k, **v} for k, v in tasks.items() if isinstance(v, dict)]

    files = git_files(args.repo) if args.repo and os.path.isdir(args.repo) else []
    as_of = args.as_of or datetime.datetime.now(ET).strftime("%Y-%m-%d")

    rows = []
    for t in tasks:
        name = t.get("cron_name","")
        if name.startswith("@self-reminder"): continue
        # A fleet routine is a task whose cron_name ends in `.md` - the same
        # definition the auditor's roster check and cron #91's drift guard use.
        # A one-off verification task (no `.md`) is not a routine, and listing it
        # here made the roster report a routine that does not exist.
        if not name.endswith(".md"): continue
        routine = key_of(name)
        sch = t.get("schedule","")
        parts = sch.split()
        dow = parts[4] if len(parts)==5 else "*"
        fires = {"*":"every day","1-5":"Mon-Fri","0":"Sun","1":"Mon","3":"Wed","6":"Sat"}.get(dow, dow)
        hh = parts[1] if len(parts)==5 else "?"
        spec = ARTIFACTS.get(routine)
        # A routine with no artifact dir on origin/main (e.g. the auditor, which
        # pushes to the audit/status branch) cannot be stale-tested against main.
        exempt = spec is None or not spec[1]
        slots = SLOTS.get(routine)
        hours = [h for h in (hh.split(",") if hh != "?" else []) if h]
        if slots and len(hours) > 1:
            # MULTI-FIRE ROUTINE: one roster row per fire, each with its own artifact.
            for h in hours:
                if h not in slots:
                    continue
                label, apath, asuffix = slots[h]
                sub_sch = f"{parts[0]} {h} * * {dow}" if len(parts) == 5 else sch
                sub_fires = {"*": "every day", "1-5": "Mon-Fri", "0": "Sun",
                             "1": "Mon", "3": "Wed", "6": "Sat"}.get(dow, dow)
                last = last_delivered(files, routine, asuffix) if files else None
                age = None
                if last:
                    age = (datetime.date.fromisoformat(as_of)
                           - datetime.date.fromisoformat(last)).days
                tol = TOLERANCE.get(label, TOLERANCE.get(routine, 5))
                first_fire = NOT_YET_FIRED.get(label)
                not_yet_fired = bool(first_fire) and _not_yet(first_fire, as_of, h, parts[0])
                if exempt or not_yet_fired:
                    stale = None
                else:
                    stale = (age is None) or (age > tol) if files else None
                rows.append({
                    "task_id": t.get("task_id"), "routine": label, "schedule": sub_sch,
                    "fire_et": f"{int(h):02d}:{parts[0].zfill(2)}",
                    "fires": sub_fires, "tz": t.get("timezone"), "project": t.get("project_id"),
                    "enabled": t.get("enabled"),
                    "session_mode": (t.get("session") or {}).get("mode"),
                    "artifact": apath,
                    "last_delivered": last, "age_days": age, "tolerance_days": tol,
                    "stale": stale, "not_yet_fired": not_yet_fired, "first_fire": first_fire,
                })
            continue
        last = last_delivered(files, routine) if files else None
        age = None
        if last:
            age = (datetime.date.fromisoformat(as_of) - datetime.date.fromisoformat(last)).days
        tol = TOLERANCE.get(routine, 5)
        first_fire = NOT_YET_FIRED.get(routine)
        not_yet_fired = bool(first_fire) and _not_yet(first_fire, as_of, hh, parts[0])
        if exempt or not_yet_fired:
            stale = None
        else:
            stale = (age is None) or (age > tol) if files else None
        rows.append({
            "task_id": t.get("task_id"), "routine": routine, "schedule": sch,
            "fire_et": f"{int(hh):02d}:{parts[0].zfill(2)}" if hh != "?" else "?",
            "fires": fires, "tz": t.get("timezone"), "project": t.get("project_id"),
            "enabled": t.get("enabled"),
            "session_mode": (t.get("session") or {}).get("mode"),
            "artifact": ARTIFACTS.get(routine, ("", ""))[0],
            "last_delivered": last, "age_days": age, "tolerance_days": tol,
            "stale": stale, "not_yet_fired": not_yet_fired, "first_fire": first_fire,
        })

    os.makedirs(args.out, exist_ok=True)
    json.dump({"as_of_et": as_of, "routines": rows},
              open(os.path.join(args.out,"roster.json"),"w"), indent=1)

    L = []
    L.append("# Cloud cron roster")
    L.append("")
    L.append(f"Generated by `tools/gen_roster.py` from the live scheduler and `origin/main`. "
             f"As of **{as_of} ET**.")
    L.append("")
    L.append("Regenerate with:")
    L.append("")
    L.append("```bash")
    L.append("cron_read view=list > tasks.json      # scheduler state")
    L.append("python3 tools/gen_roster.py --tasks tasks.json --repo ./outputs-clone --out .")
    L.append("```")
    L.append("")
    L.append("| Routine | Fire (ET) | Fires on | Project | Artifact | Last delivered | Age | Stale? |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda x: (x["fire_et"], x["routine"])):
        last = r["last_delivered"] or "—"
        age = f"{r['age_days']}d" if r["age_days"] is not None else "—"
        if r["stale"] is None: flag="?"
        elif r["stale"]: flag="**YES**"
        else: flag="no"
        L.append(f"| {r['routine']} | {r['fire_et']} | {r['fires']} | {r['project']} | "
                 f"`{r['artifact']}` | {last} | {age} | {flag} |")
    L.append("")
    stale = [r for r in rows if r["stale"]]
    L.append("## Health summary")
    L.append("")
    L.append(f"- **{len(rows)} routines** tracked; all owner `Mavis`, all `America/New_York`.")
    nyf = [r for r in rows if r.get("not_yet_fired")]
    if nyf:
        L.append(f"- **{len(nyf)} routine(s) have not fired yet under their current schedule** — "
                 "expected, NOT a finding:")
        for r in nyf:
            L.append(f"  - `{r['routine']}` — first fire {r['first_fire']}")
    if stale:
        L.append(f"- **{len(stale)} routine(s) have not delivered within tolerance** — this is the check "
                 f"that would have caught cron #22:")
        for r in stale:
            last = r["last_delivered"] or "NEVER"
            age = f", {r['age_days']}d old" if r["age_days"] is not None else ""
            L.append(f"  - `{r['routine']}` — last delivered {last}{age} "
                     f"(tolerance {r['tolerance_days']}d)")
    else:
        L.append("- **No routine is outside its delivery tolerance.**")
    L.append("")
    L.append("## Known repository hazards")
    L.append("")
    L.append("- `origin/HEAD` points at `master`. All routines push to `main`. A plain `git clone` "
             "lands on the wrong branch unless `main` is fetched explicitly.")
    L.append("- The outputs repo holds artifacts only. Audit state lives on the `audit/status` branch.")
    L.append("- `_regime.json` was written by both #10 (14:00 ET) and #09 (18:30 ET) — #10 now writes "
             "`_regime-intraday.json` instead.")
    L.append("")
    open(os.path.join(args.out,"ROSTER.md"),"w").write("\n".join(L)+"\n")
    print(f"wrote ROSTER.md + roster.json ({len(rows)} routines, {len(stale)} stale)")

if __name__ == "__main__":
    main()
