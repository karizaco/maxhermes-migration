#!/usr/bin/env python3
"""
Compare the LIVE scheduler's cron expressions against the ground truth and report drift.

WHY THIS EXISTS
---------------
Saving a scheduled task in the agent.minimax.io WEB GUI silently corrupts the
day-of-week field of a weekday routine. Measured 2026-10-31: a routine whose live
schedule was `30 8 * * 1-5` (Mon-Fri) came back as `30 8 * * 1` (Mondays only)
after a GUI save that changed NOTHING about the schedule -- only the model effort.
The day-of-week dropdown in the web UI holds a single day and cannot express a range,
so it collapses `1-5` to `1`. The corruption is silent: `next_run` does not change
(it was already the next Monday), and the GUI still shows a plausible schedule.

THE TRAP
--------
`next_run` cannot detect this. A Monday-only routine and a Mon-Fri routine that
was just saved have the SAME next_run (the coming Monday). The difference only
becomes visible on Tuesday, when the Monday-only routine silently does not fire.

THE GROUND TRUTH
----------------
`tools/schedule-ground-truth.json` (next to this script) is the ground truth -- NOT the
live scheduler and NOT the GUI. It was reconstructed from `migration-state.json` (the
2026-09-25 snapshot of the source `mavis cron list`, i.e. the ORIGINAL local Windows
crons of record) plus the intentional post-migration changes recorded in
`cloud-prompts/cron-prompts/README.md` and the `## SCHEDULE` block of each routine's
prompt.

Every weekday routine in `migration-state.json` is `1-5`. Only genuinely weekly
routines carry a single day. That is the invariant the ground truth encodes.

CONVERSATION HYGIENE (second job, added 2026-11-02)
---------------------------------------------------
Every routine in this fleet must run in `session.mode: "new"` -- a FRESH conversation
per fire. A routine bound to a fixed conversation piles every run into one thread,
which breaks the "fresh session, ephemeral artifact" contract the artifact routines
depend on, and it makes the sidebar unreadable.

Two checks:

  L1 (static, free): every routine's live `session.mode` must equal the ground truth
     (`new`). A GUI save can flip this the same way it collapses a day-of-week field.

  L2 (runtime, exact): the run history. `cron_read {"view":"runs"}` returns the recent
     runs of a task, each with its own `session_id`. If two runs of the SAME task
     share one `session_id`, that routine did NOT create a new conversation -- the
     conversation was reused. This is the exact proof; the conversation LIST is not,
     because the platform prunes old conversations (measured 2026-11-02: only 86
     conversations survived for hundreds of fires, so counting conversations proves
     nothing).

USAGE
-----
  python3 schedule-drift.py --tasks tasks.json                    # schedule + session mode
  python3 schedule-drift.py --tasks tasks.json --run-chunks GLOB  # + reuse proof (from tool-result chunks)
  python3 schedule-drift.py --tasks tasks.json --runs-file runs.txt # + reuse proof (from a run table)
  python3 schedule-drift.py --tasks tasks.json --repair           # report + fix via API
  python3 schedule-drift.py --tasks tasks.json --json              # machine-readable

`tasks.json` is the raw JSON of `cron_read {"view":"list","limit":100}`, saved
verbatim to a file. Never re-type it -- dump it to disk and hash it.
`--run-chunks` points at the directory holding the persisted tool-result chunks of
the per-task `cron_read view=runs` calls (default: the sandbox tool-result dir).
The script scans every chunk, picks up the ones that carry a "runs" array and groups
them by task_id.

EXIT CODES
----------
  0  no drift, no conversation findings
  1  findings (schedule drift and/or conversation reuse) -- read the prefixes
  2  usage / input error

  Prefixes in the human-readable output:
     DRIFT        schedule/timezone drift -- repairable with cron_update
     SESSION-MODE live session mode != ground truth -- REPORT, never auto-repair
     CONV-REUSE   two runs of one routine share a session_id -- REUSE CONFIRMED
     ROSTER       the live roster and the ground truth disagree -- REPORT
     SPEC-DRIFT   the spec the routine would fetch != the repo's spec -- REPORT
     SPEC-UNREACHABLE  the spec could not be fetched at all -- REPORT
     SPEC-SECTION-MISSING  the spec lost the section it is supposed to produce

RECENCY, PER ROUTINE (not a flat date filter)
----------------------------------------------
A reused conversation is only a LIVE finding when the reuse involves a run inside the
routine's OWN recent window. The window is measured in FIRES of that routine, derived
from its schedule, never in flat days:

  daily   (`5 4 * * *`)        1 fire/day    -> window  3 fires (~3 days)
  weekday (`30 6 * * 1-5`)     5 fires/week -> window  7 fires (~10 days)
  weekly  (`0 2 * * 0`)       1 fire/week  -> window  3 fires (~21 days)

A flat "within N days" cutoff would drop one of a weekly routine's two fires and mask a
genuinely live binding, and would fire on a routine whose own cadence is slower. The
age of the OLDER run decides the LABEL only (LIVE vs HISTORICAL) -- it never decides
whether the finding exists. Historical reuse is kept as evidence and reported.

ROSTER COMPLETENESS (added 2026-11-06)
---------------------------------------
The ground truth used to hold 25 routines while the live scheduler ran 26. A task whose
name is not in the ground truth is appended to `unknown` and skipped, so it was never
schedule-checked, never prompt-drift-checked and never conversation-checked -- and every
count in the report ("25 routines match the ground truth") was true while silently
omitting a routine that fires every weekday. The number of live routines and the number
of ground-truth entries are now compared explicitly and printed as
`roster: <n> live / <m> expected`.

SKILL-SPEC DRIFT (added 2026-11-06)
-----------------------------------
Every routine fetches its PROCEDURE from this repo at RUN time, so a deployed prompt can
be byte-identical to the repo while the behaviour comes from a spec that differs from the
repo -- the exact failure that shipped cron #15's hardcoded UTC-4 offset and cron #09's
LIMIT caps. A prompt hash cannot see that. For every routine the spec URL its DEPLOYED
prompt names is fetched and compared, byte for byte, with the repo's file; and the spec
must still contain the section the routine is supposed to produce.
"""
import argparse, base64, glob, json, os, re, subprocess, sys, urllib.parse
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------------------
# GROUND TRUTH is loaded from tools/schedule-ground-truth.json, never from the
# live scheduler. Regenerating it from the live state would make this check
# agree with the corruption, which is the one thing it must never do.
# ---------------------------------------------------------------------------
GROUND_TRUTH_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "schedule-ground-truth.json")
EXPECTED_TZ = "America/New_York"
SESSION_MODE_DEFAULT = "new"

# ---------------------------------------------------------------------------
# WHERE A PERSISTED TOOL RESULT LIVES
# ---------------------------------------------------------------------------
# The sandbox has used TWO layouts for the persisted result of a tool call:
#
#   legacy (pre-2026-11-24):  <session_id>/<call_id>/chunks/000000.txt
#   current (2026-11-24+):    <session_id>/<call_id>.txt
#
# The layout changed on 2026-11-24 and NOTHING in the fleet noticed: the old
# tree was never deleted, so a glob that only knows the legacy shape still
# MATCHES -- and it matches the newest file of the OLD tree, which is a
# MONTH-OLD snapshot. Measured 2026-12-03: cron #91's recipe picked the
# 2026-11-23 chunk and reported four PHANTOM PROMPT-DRIFTs for routines whose
# deployed prompts were byte-identical to the repo.
#
# So the finder must consider BOTH shapes, and it must be able to say WHICH
# file it used.
TOOL_RESULT_GLOBS = (
    "/workspace/.mavis/tool-results/*/*.txt",              # current layout
    "/workspace/.mavis/tool-results/*/*/chunks/*.txt",      # legacy layout
)

# The same two layouts hold the persisted `cron_read view=runs` results.
DEFAULT_RUN_CHUNKS = TOOL_RESULT_GLOBS

# A persisted `cron_read view=list` result is FRESH when the scheduler it
# describes is still going to fire: the newest `next_run` it carries must be in
# the future. A snapshot whose newest next_run is in the PAST was taken before
# those fires happened -- it is a historical record, not the live fleet.
#
# This is a SEMANTIC test, not a file-timestamp test: a snapshot can be copied
# around and its mtime rewritten, but the next_run it records cannot be faked
# into the future by a stale file.
STALE_SNAPSHOT_MARGIN_MS = 60 * 1000


def _et_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(EXPECTED_TZ)
    except Exception:                                   # noqa: BLE001
        return timezone(timedelta(hours=-5), "EST")


def load_ground_truth(path=GROUND_TRUTH_PATH):
    """Load {cron_name: {schedule, timezone, session_mode}} from the ground truth."""
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    default_mode = (doc.get("session_mode_invariant") or {}).get("mode",
                                                                SESSION_MODE_DEFAULT)
    out = {}
    for name, v in doc.get("routines", {}).items():
        out[name] = {
            "schedule": v["schedule"],
            "timezone": v.get("timezone", EXPECTED_TZ),
            "session_mode": v.get("session_mode", default_mode),
        }
    return out


def load_guarded_externals(path=GROUND_TRUTH_PATH):
    """Load the SECOND class of guarded routine: {cron_name: entry}.

    Not every guarded routine is a fleet `.md` routine. Some live cron tasks have
    no prompt copy in this repo at all - their prompt lives in the outputs repo, or
    only in the scheduler - and their names do not carry the `.md` suffix. They are
    guarded all the same (schedule, roster, session mode, conversation), so they get
    their own map instead of being forced into the `.md` roster, whose four copies
    are all keyed by that suffix.

    Entry fields beyond the fleet's three:
      session_id          -- the conversation a fixed-conversation routine is
                             deliberately bound to
      fixed_conversation  -- True when reusing that one conversation is the DESIGN
      expires             -- ET date after which the routine is expected to be GONE
                             (it deletes itself); after that, its absence is not a
                             MISSING finding
    """
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for name, v in (doc.get("guarded_externals") or {}).items():
        if name.startswith("_") or not isinstance(v, dict) or "schedule" not in v:
            continue
        out[name] = {
            "schedule": v["schedule"],
            "timezone": v.get("timezone", EXPECTED_TZ),
            "session_mode": v.get("session_mode", SESSION_MODE_DEFAULT),
            "session_id": v.get("session_id", ""),
            "fixed_conversation": bool(v.get("fixed_conversation")),
            "expires": v.get("expires", ""),
        }
    return out


def runs_for_task_in_chunks(task_id, globs=TOOL_RESULT_GLOBS):
    """One task's runs, from the persisted cron_read view=runs chunks.

    The chunk tree is ~1.5 GB, so it is NOT parsed wholesale to answer one
    question: the files that mention this task id are found by a byte search
    first, and only those are parsed.
    """
    patterns = (globs,) if isinstance(globs, str) else tuple(globs)
    needle = str(task_id).encode()
    paths = []
    for pat in patterns:
        for path in glob.glob(pat):
            if path in paths:
                continue
            try:
                with open(path, "rb") as fh:
                    if needle in fh.read():
                        paths.append(path)
            except OSError:
                continue
    runs = []
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
        except OSError:
            continue
        try:
            doc = json.loads(raw)
        except ValueError:
            i = raw.find('{"ok"')
            if i < 0:
                continue
            try:
                doc = json.loads(raw[i:])
            except ValueError:
                continue
        if not isinstance(doc, dict):
            continue
        resp = doc.get("response")
        if not isinstance(resp, dict):
            resp = doc
        got = resp.get("runs")
        if isinstance(got, list):
            runs.extend(r for r in got if isinstance(r, dict))
    return runs


def fetch_task_runs(task_id, timeout=45):
    """Fetch one task's run history through the MCP bridge.

    Returns (runs, error). The bridge is asked in BOTH the forms this fleet has
    used -- the `tool_name=/arguments=` form the cron prompts use and the
    `--tool/--args` form the repair path uses -- and the first parseable answer
    wins. If neither works the error is RETURNED, never guessed: a check that
    could not run is reported as NOT CHECKED, never as clean.
    """
    import subprocess
    args = json.dumps({"view": "runs", "task_id": str(task_id)})
    attempts = (
        ["mcp_invoke", "--tool", "cron_read", "--args", args],
        ["mcp_invoke", "tool_name=cron_read", "arguments=" + args],
    )
    last = "the MCP bridge returned no usable answer"
    for cmd in attempts:
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except Exception as exc:                         # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            continue
        raw = (res.stdout or "") + (res.stderr or "")
        try:
            doc = json.loads(raw)
        except ValueError:
            last = "the MCP bridge did not return JSON"
            continue
        if not isinstance(doc, dict):
            last = "the MCP bridge returned a non-object"
            continue
        resp = doc.get("response")
        if not isinstance(resp, dict):
            resp = doc
        runs = resp.get("runs")
        if isinstance(runs, list):
            return runs, None
        last = "the MCP bridge returned no runs array"
    return None, last


def sanitize_fetched_runs(runs, now_ms=None, floor_ms=None):
    """Keep only the fetched runs that could really have happened.

    The bridge is authoritative about WHAT it returns, but a malformed row must
    not become a finding: a run without a session id or with an impossible
    timestamp is dropped, exactly as the hand-written table drops them.
    """
    if now_ms is None:
        now_ms = int(datetime.now(_et_tz()).timestamp() * 1000)
    if floor_ms is None:
        floor_ms = int(datetime(2020, 1, 1, tzinfo=_et_tz()).timestamp() * 1000)
    out = []
    for r in runs or []:
        if not isinstance(r, dict):
            continue
        sid = r.get("session_id")
        ts = r.get("scheduled_at_ms")
        if not isinstance(sid, (int, str)) or not isinstance(ts, (int, str)):
            continue
        try:
            sid = int(sid)
            ts = int(ts)
        except (TypeError, ValueError):
            continue
        if ts < floor_ms or ts > now_ms + 36 * 3600 * 1000:
            continue
        r = dict(r)
        r["session_id"] = sid
        r["scheduled_at_ms"] = ts
        out.append(r)
    return out


def merge_runs(runs_by_task, fetched):
    """Merge fetched runs into a run table, dropping exact duplicates.

    The same run can arrive twice (once in the agent's hand-written table and
    once from the bridge), and a doubled run would look like two fires.
    """
    def _key(run):
        # The same run can arrive as a string id (hand-written table) or an int
        # (the bridge), so the dedup key is normalised before it is compared.
        try:
            return (int(run.get("session_id")), int(run.get("scheduled_at_ms")))
        except (TypeError, ValueError):
            return (run.get("session_id"), run.get("scheduled_at_ms"))

    added = 0
    for tid, runs in (fetched or {}).items():
        have = runs_by_task.setdefault(str(tid), [])
        seen = {_key(r) for r in have}
        for r in runs:
            if not isinstance(r, dict):
                continue
            key = _key(r)
            if key in seen:
                continue
            seen.add(key)
            have.append(r)
            added += 1
    return added


def expired_externals(EXTERNALS, now):
    """The externals whose `expires` date has passed (ET), by name.

    A temporary routine that deletes itself must stop being EXPECTED once it is
    gone, or its own successful self-deletion becomes a permanent MISSING finding.
    """
    out = set()
    for name, v in (EXTERNALS or {}).items():
        exp = v.get("expires")
        if not exp:
            continue
        try:
            last = datetime.strptime(str(exp), "%Y-%m-%d").date()
        except ValueError:
            continue
        if now.date() > last:
            out.add(name)
    return out


def load_spec_contracts(path=GROUND_TRUTH_PATH):
    """Load {cron_name: {spec_path, bundle, marker}} from the ground-truth file.

    The contracts live in the SAME file as the ground truth on purpose: cron #91
    already fetches that one file at run time, so the contracts need no second fetch
    and no prompt change to take effect.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return (doc.get("spec_contracts") or {}).get("routines") or {}


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start < 0 or end <= start:
            raise ValueError("cannot parse JSON")
        return json.loads(raw[start:end])


def find_tool_results(globs=TOOL_RESULT_GLOBS, want='"tasks"'):
    """Every persisted tool result on disk, newest first.

    Considers BOTH the current and the legacy layout (see TOOL_RESULT_GLOBS).
    `want` is a substring that identifies the payload we care about; a file
    that does not contain it is some other tool's output.
    """
    found = []
    for pattern in globs:
        for path in glob.glob(pattern):
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    head = fh.read(4096)
            except OSError:
                continue
            if want and want not in head:
                continue
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            found.append((mtime, path))
    found.sort(reverse=True)
    return [path for _, path in found]


def snapshot_is_stale(tasks, now_ms):
    """Is this `cron_read view=list` payload a HISTORICAL snapshot?

    The scheduler always looks forward: every enabled task it reports carries a
    `next_run` in the future. A payload whose newest `next_run` is already in
    the PAST was captured before those fires happened, so it describes the
    fleet as it WAS -- and comparing it against the ground truth produces
    findings about a fleet that no longer exists.

    Measured 2026-12-03: the 2026-11-23 snapshot carried a newest next_run of
    2026-11-29 (past), while the live one carried 2026-12-09 (future).

    Returns (is_stale, detail).
    """
    newest = 0
    for t in tasks:
        if not isinstance(t, dict):
            continue
        try:
            nr = int(t.get("next_run") or 0)
        except (TypeError, ValueError):
            continue
        if nr > newest:
            newest = nr
    if newest == 0:
        # No next_run at all: the payload does not carry the signal, so it is
        # NOT declared stale on this evidence alone.
        return False, "the payload carries no next_run, so its freshness is unknown"
    if newest + STALE_SNAPSHOT_MARGIN_MS <= now_ms:
        when = datetime.fromtimestamp(newest / 1000.0, _et_tz())
        return True, (f"its newest next_run ({when.isoformat()}) is in the past, so it "
                      f"is a historical snapshot, not the live fleet")
    return False, f"its newest next_run is in the future, so it is the live fleet"


def resolve_tasks_source(explicit=None, now_ms=None, globs=TOOL_RESULT_GLOBS):
    """Pick the file that holds the LIVE `cron_read view=list` payload.

    Prefers the explicitly-given file (the caller usually knows it), but if
    that file turns out to be a HISTORICAL snapshot, the newest fresh one on
    disk is used instead and the substitution is REPORTED.

    Returns (path, tasks, note).
    """
    if now_ms is None:
        now_ms = int(datetime.now(_et_tz()).timestamp() * 1000)

    candidates = []
    if explicit and os.path.exists(explicit):
        candidates.append(explicit)
    for path in find_tool_results(globs):
        if path not in candidates:
            candidates.append(path)

    if not candidates:
        raise FileNotFoundError("no persisted cron_read view=list result found on disk")

    first_error = None
    for path in candidates:
        try:
            tasks = load_tasks(path)
        except Exception as exc:                       # noqa: BLE001
            first_error = first_error or f"{path}: {type(exc).__name__}: {exc}"
            continue
        stale, detail = snapshot_is_stale(tasks, now_ms)
        if not stale:
            note = f"tasks source: {path} ({detail})"
            if path != explicit:
                note += " -- substituted because the requested file was a historical snapshot"
            return path, tasks, note
        if first_error is None:
            first_error = f"{path}: {detail}"

    raise ValueError(
        "every persisted cron_read view=list result is a HISTORICAL snapshot "
        f"(none describes the live fleet): {first_error}")


def load_tasks(path):
    """Parse the saved `cron_read view=list` JSON.

    Accepts either the raw response envelope or a bare list of tasks, and also
    tolerates the tool-result artifact shape where the JSON is embedded in a
    larger document.
    """
    doc = _read_json(path)
    if isinstance(doc, dict):
        if "response" in doc and isinstance(doc["response"], dict):
            doc = doc["response"]
        if isinstance(doc, dict) and "tasks" in doc:
            return doc["tasks"]
    if isinstance(doc, list):
        return doc
    raise ValueError("no task list found in the JSON")


def scan_run_chunks(pattern):
    """Collect every `cron_read view=runs` result from the persisted chunks.

    A chunk is a tool-result artifact file. It counts as a run record when it
    parses as JSON and carries a "runs" array under "response".

    `pattern` may be ONE glob or a SEQUENCE of them: the sandbox changed the
    layout of a persisted tool result on 2026-11-24, so both shapes have to be
    scanned or the run history is silently empty.
    """
    patterns = (pattern,) if isinstance(pattern, str) else tuple(pattern)
    runs_by_task, files = {}, 0
    seen = set()
    paths = []
    for pat in patterns:
        for path in glob.glob(pat):
            if path not in seen:
                seen.add(path)
                paths.append(path)
    for path in sorted(paths):
        try:
            doc = _read_json(path)
        except Exception:                               # noqa: BLE001
            continue
        if not isinstance(doc, dict):
            continue
        resp = doc.get("response")
        if not isinstance(resp, dict):
            continue
        runs = resp.get("runs")
        if not isinstance(runs, list):
            continue
        files += 1
        for run in runs:
            if not isinstance(run, dict):
                continue
            tid = run.get("task_id")
            if tid is None:
                continue
            runs_by_task.setdefault(str(tid), []).append(run)
    return runs_by_task, files


def parse_runs_file(path, now_ms=None):
    """Parse the agent-written run table: one run per line.

    Format (all three values copied verbatim from `cron_read view=runs`):
        <task_id> <session_id> <scheduled_at_ms>

    A line whose session_id or timestamp is not a plausible integer, or whose
    timestamp is IMPOSSIBLE (in the future, or before the platform existed), is
    REJECTED with a warning -- a mis-transcribed digit must never turn into a false
    "reuse" finding.

    WHAT IS *NOT* DONE HERE
    -----------------------
    An old run is NOT rejected. Age never decides whether a reuse finding exists; it
    only decides the LABEL (LIVE vs HISTORICAL), and that decision is made per routine
    in `classify_reuse`, from the routine's own schedule. A flat "within N days"
    filter here would drop one of a weekly routine's two fires and mask a genuinely
    live binding.
    """
    runs_by_task, rejected = {}, 0
    now_ms = now_ms if now_ms is not None else int(datetime.now(_et_tz()).timestamp() * 1000)
    # An IMPOSSIBLE timestamp is a transcription error, not an old run. The floor is
    # the platform's own epoch, not a recency window.
    floor_ms = int(datetime(2020, 1, 1, tzinfo=_et_tz()).timestamp() * 1000)
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 3:
                rejected += 1
                continue
            task_id, session_id, sched = parts
            if not (task_id.isdigit() and session_id.isdigit() and sched.isdigit()):
                rejected += 1
                continue
            ts = int(sched)
            if ts < floor_ms or ts > now_ms + 36 * 3600 * 1000:
                rejected += 1
                continue
            runs_by_task.setdefault(task_id, []).append({
                "task_id": task_id,
                "session_id": session_id,
                "scheduled_at_ms": ts,
                "run_id": None,
            })
    return runs_by_task, rejected


# ---------------------------------------------------------------------------
# THE RECENCY WINDOW -- derived from each routine's OWN schedule, measured in
# FIRES of that routine. Never a flat "within N days" filter.
# ---------------------------------------------------------------------------

def _expand_cron_field(field, lo, hi):
    """Expand one cron field ("*", "1-5", "9,15", "*/15") into a set of ints."""
    vals = set()
    for part in (field or "").split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            part, _, st = part.partition("/")
            part = part.strip()
            try:
                step = int(st)
            except ValueError:
                continue
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a_s, _, b_s = part.partition("-")
            try:
                a, b = int(a_s), int(b_s)
            except ValueError:
                continue
        else:
            try:
                a = b = int(part)
            except ValueError:
                continue
        if step > 1:
            vals.update(range(a, b + 1, step))
        else:
            vals.update(range(a, b + 1))
    return vals


def parse_cron(schedule):
    """Parse a five-field cron expression into the fields this checker needs."""
    parts = (schedule or "").strip().split()
    if len(parts) != 5:
        return None
    minute, hour, dom, month, dow = parts
    # cron dow 7 IS Sunday, the same day as dow 0. Mapping 7 -> 0 and dropping the
    # duplicate is what makes `*` come out as exactly [0,1,2,3,4,5,6]: with the
    # duplicate 0 the list was 8 long, `dow_star` was never True, and a DOM-pinned
    # schedule (`30 10 14,15 12 *`) matched EVERY day of the month instead of the
    # 14th and the 15th - measured 2026-12-13: 10 fires counted where the truth was 2.
    dows = {0 if d == 7 else d for d in _expand_cron_field(dow, 0, 7)}
    spec = {
        "minutes": sorted(_expand_cron_field(minute, 0, 59)),
        "hours": sorted(_expand_cron_field(hour, 0, 23)),
        "doms": sorted(_expand_cron_field(dom, 1, 31)),
        "months": sorted(_expand_cron_field(month, 1, 12)),
        "dows": sorted(dows),
        "raw": schedule.strip(),
    }
    if not spec["minutes"] or not spec["hours"]:
        return None
    return spec


def _day_matches(spec, dt):
    """Standard cron day rule: dom and dow are OR-ed when both are restricted."""
    if dt.month not in spec["months"]:
        return False
    dow = (dt.weekday() + 1) % 7              # python Mon=0 -> cron Sun=0
    dom_star = spec["doms"] == list(range(1, 32))
    dow_star = spec["dows"] == list(range(0, 7))
    dom_ok = dt.day in spec["doms"]
    dow_ok = dow in spec["dows"]
    if dom_star and dow_star:
        return True
    if dom_star:
        return dow_ok
    if dow_star:
        return dom_ok
    return dom_ok or dow_ok


def cron_fires_between(spec, t0_ms, t1_ms, tz=None):
    """Count the fire instants of `spec` in the half-open interval (t0_ms, t1_ms]."""
    if not spec or t1_ms <= t0_ms:
        return 0
    tz = tz or _et_tz()
    start = datetime.fromtimestamp(t0_ms / 1000, tz)
    end = datetime.fromtimestamp(t1_ms / 1000, tz)
    day = start.date() - timedelta(days=1)
    last = end.date() + timedelta(days=1)
    if (last - day).days > 800:                # a routine idle for years
        day = last - timedelta(days=800)
    n = 0
    while day <= last:
        if _day_matches(spec, datetime(day.year, day.month, day.day, tzinfo=tz)):
            for h in spec["hours"]:
                for mi in spec["minutes"]:
                    fire = datetime(day.year, day.month, day.day, h, mi, tzinfo=tz)
                    ms = int(fire.timestamp() * 1000)
                    if t0_ms < ms <= t1_ms:
                        n += 1
        day += timedelta(days=1)
    return n


def routine_window(spec):
    """Return (cycle_days, window_fires) for a routine's own schedule.

    The window is measured in FIRES of that routine. A weekly routine gets a LONGER
    window than a daily one, so that its two fires are never compared against a
    cutoff that would drop one of them.
    """
    dows = spec["dows"]
    per_day = len(spec["hours"]) * len(spec["minutes"])
    dom_star = spec["doms"] == list(range(1, 32))
    month_star = spec["months"] == list(range(1, 13))
    if not dom_star:
        # A day-of-month-pinned routine (`30 10 14,15 12 *`) fires on NAMED DAYS,
        # not on a weekday pattern: its cycle is a month (a year when the month is
        # pinned too) and its fires per cycle are the named days it fires on. No
        # fleet routine uses this shape, so this branch cannot move their windows.
        cycle_days = 365 if not month_star else 31
        fires = per_day * len(spec["doms"]) * (len(spec["months"]) if not month_star else 1)
    elif len(dows) >= 7:                       # every day
        cycle_days, fires = 1, per_day
    elif len(dows) == 1:                       # one day a week
        cycle_days, fires = 7, per_day
    else:                                      # a set of weekdays
        cycle_days, fires = 7, per_day * len(dows)
    return cycle_days, fires + 2               # + two fires of slack


def classify_reuse(spec, group_runs, now_ms, tz=None):
    """Classify one reused-conversation group as LIVE or HISTORICAL.

    The finding EXISTS whenever a session was used by more than one run. Its age only
    decides the label: LIVE when the reuse involves a run inside the routine's own
    recent window, HISTORICAL when every run of the group is older than that.
    """
    if not spec:
        return {"classification": "HISTORICAL", "window_fires": None, "fires_since": None,
                "cycle_days": None, "reason": "no ground-truth schedule for this routine"}
    cycle_days, window = routine_window(spec)
    ages = []
    for r in group_runs:
        ts = r.get("scheduled_at_ms")
        if ts:
            ages.append(cron_fires_between(spec, ts, now_ms, tz))
    if not ages:
        return {"classification": "HISTORICAL", "window_fires": window, "fires_since": None,
                "cycle_days": cycle_days, "reason": "no timestamps in the run table"}
    since = min(ages)                          # the fewest fires since ANY run of the group
    return {"classification": "LIVE" if since + 1 <= window else "HISTORICAL",
            "window_fires": window, "fires_since": since, "cycle_days": cycle_days,
            "reason": None}


# ---------------------------------------------------------------------------
# ROSTER COMPLETENESS -- the check that would have caught a live routine that
# was missing from the ground truth (and therefore never checked at all).
# ---------------------------------------------------------------------------

def check_roster(tasks, EXPECTED):
    """Compare the LIVE roster with the ground truth, by count and by name.

    The roster has TWO classes of guarded routine: the fleet's `.md` routines and
    the GUARDED EXTERNALS -- live cron tasks with no `.md` prompt copy in this repo.
    Both are counted, because a guarded external that is live but unrostered is
    exactly as unchecked as a `.md` routine that is live but unrostered.
    """
    live = set()
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        if name.startswith("@"):
            continue                             # self-reminders are not fleet routines
        if not name.endswith(".md") and name not in EXPECTED:
            continue                             # a one-off task is not a fleet routine
        live.add(name)
    expected = set(EXPECTED)
    return {
        "live": len(live),
        "expected": len(expected),
        "match": live == expected,
        "in_live_not_expected": sorted(live - expected),
        "in_expected_not_live": sorted(expected - live),
    }


# ---------------------------------------------------------------------------
# SKILL-SPEC DRIFT -- the check a prompt hash can never do.
# ---------------------------------------------------------------------------

REPO_SLUG = "karizaco/maxhermes-migration"


def extract_repo_paths(prompt):
    """Every repo-relative file a prompt names for a run-time fetch."""
    paths = []
    pats = [
        r"contents/([A-Za-z0-9_\-./]+)\?ref=main",
        r"raw\.githubusercontent\.com/karizaco/maxhermes-migration/main/([A-Za-z0-9_\-./]+)",
        r"cdn\.jsdelivr\.net/gh/karizaco/maxhermes-migration@main/([A-Za-z0-9_\-./]+)",
    ]
    for pat in pats:
        for m in re.finditer(pat, prompt or ""):
            p = m.group(1).strip().strip("\"'`,;")
            if p and p not in paths:
                paths.append(p)
    return paths


def pick_primary_spec(paths, repo_dir=None):
    """The procedure spec a routine fetches at run time, from the paths it names."""
    def exists(p):
        return bool(repo_dir) and os.path.isfile(os.path.join(repo_dir, p))

    known = [p for p in paths if exists(p)]
    for p in known:                                     # 1. the skill spec
        if p.startswith("cloud-prompts/skills/") and p.endswith("/SKILL.md"):
            return p
    for p in known:                                     # 2. a shared procedure document
        if (p.startswith("cloud-prompts/_shared/") and p.endswith(".md")
                and not p.endswith("PROMPT-BLOCKS.md")):
            return p
    for p in known:                                     # 3. a tool the prompt runs
        if p.startswith("tools/"):
            return p
    for p in known:                                     # 4. any shared file
        if p.startswith("cloud-prompts/_shared/"):
            return p
    return None


def spec_urls(path):
    """The ladder a routine uses to fetch a run-time file, most authoritative first."""
    return [
        f"https://api.github.com/repos/{REPO_SLUG}/contents/{path}?ref=main",
        f"https://raw.githubusercontent.com/{REPO_SLUG}/main/{path}",
        f"https://cdn.jsdelivr.net/gh/{REPO_SLUG}@main/{path}",
    ]


def fetch_spec_bytes(path, timeout=30):
    """Fetch a run-time spec the way a routine would. Returns (bytes, url, error)."""
    import urllib.request
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {"User-Agent": "schedule-drift-guard"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    last_err = None
    for url in spec_urls(path):
        try:
            req = urllib.request.Request(url, headers=headers)
            if "api.github.com" in url:
                req.add_header("Accept", "application/vnd.github.raw")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            if body and b'"message"' not in body[:200]:
                return body, url, None
            last_err = f"{url} -> not a file (API error body)"
        except Exception as exc:                        # noqa: BLE001
            last_err = f"{url} -> {type(exc).__name__}: {exc}"
    return None, None, last_err or "no source reachable"


def find_repo_dir(explicit=None):
    """Locate the repo clone the spec comparison needs."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for cand in (explicit, "/workspace/guard/mig", "/workspace/mig", here,
                 "/workspace/repo"):
        if cand and os.path.isdir(os.path.join(cand, "cloud-prompts")):
            return cand
    return None


def repo_tip_sha(timeout=30):
    """The sha of main's TIP, read from the API (which is not CDN-cached).

    Returns None when the API cannot be read -- the caller then treats the
    comparison as UNVERIFIED rather than as a finding.
    """
    import urllib.request
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {"User-Agent": "schedule-drift-guard",
               "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{REPO_SLUG}/commits/main"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
        return json.loads(body.decode("utf-8", "replace")).get("sha") or None
    except Exception:                                 # noqa: BLE001
        return None


def repo_head_sha(repo_dir):
    """The sha the local checkout is sitting on."""
    return repo_rev_sha(repo_dir, "HEAD")


def repo_rev_sha(repo_dir, rev="HEAD"):
    """The sha a revision resolves to, or None."""
    try:
        r = subprocess.run(["git", "-C", repo_dir, "rev-parse", rev],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:                                 # noqa: BLE001
        return None


def repo_tracked_changes(repo_dir):
    """Does the copy carry TRACKED changes that a hard reset would destroy?

    Untracked files are ignored on purpose: `git reset --hard` does not delete
    them, so they are not a reason to refuse a refresh. Tracked edits and staged
    changes ARE destroyed by it, so they are.
    """
    try:
        r = subprocess.run(["git", "-C", repo_dir, "status", "--porcelain",
                            "--untracked-files=no"],
                           capture_output=True, text=True, timeout=60)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:                                 # noqa: BLE001
        return False


def ensure_repo_at_tip(repo_dir, tip_sha=None, timeout=30):
    """Make sure the repo copy IS main's tip before it is used as the reference.

    WHY THIS EXISTS: a repo copy that lags main turns EVERY spec comparison into
    a false drift. Measured 2026-11-15: a clone taken one minute after a push
    still landed on the PREVIOUS commit, and the guard reported 10 phantom
    SPEC-DRIFT lines across six routines whose specs had not moved -- the live
    fetch was right and the CLONE was behind. The check was silent because the
    two sides of the comparison were expected to differ.

    So the reference copy must be pinned to main's tip, and when it cannot be
    (offline, no permission to fetch) the spec check must NOT run at all: an
    unchecked comparison is honest, a wrong one is not.

    Returns (ok, detail).
    """
    if not repo_dir or not os.path.isdir(os.path.join(repo_dir, ".git")):
        return False, "the repo copy is not a git checkout"
    tip = tip_sha if tip_sha is not None else repo_tip_sha(timeout=timeout)
    head = repo_head_sha(repo_dir)
    if not tip:
        return True, ("main's tip sha could not be read -- the spec comparison "
                      "runs UNVERIFIED against the local copy")
    if head == tip:
        return True, f"the repo copy is at main's tip {tip[:12]}"
    # behind: try to bring the copy to the tip.
    #
    # A refresh must be SAFE, and there are two ways to get that wrong:
    #   1. `git reset --hard` DESTROYS tracked local changes. The copy this
    #      guard reads can be a live checkout (its search path includes one), so
    #      a copy with local work is never reset -- it is left alone and the
    #      comparison is refused instead. An unchecked comparison beats a wrong
    #      one; a destroyed working tree beats neither.
    #   2. The reset used to go to whatever FETCH_HEAD named. A fetch that
    #      returns a commit OTHER than the tip (main moved between the tip read
    #      and the fetch) therefore moved the copy onto a commit nobody asked
    #      for, and the comparison was then made against it. The copy now lands
    #      ON the tip or on nothing.
    #
    # (A FAILED fetch truncates FETCH_HEAD, so the old unconditional reset
    # failed harmlessly in that case -- the hazard was the commit it COULD
    # land on, not the one it could not.)
    if repo_tracked_changes(repo_dir):
        return False, (f"the repo copy is at {head[:12] if head else 'unknown'} but main's "
                       f"tip is {tip[:12]} and the copy has LOCAL CHANGES, so it was NOT "
                       f"refreshed -- every spec comparison against it would be a false drift")
    fetched = False
    try:
        r = subprocess.run(["git", "-C", repo_dir, "fetch", "-q", "--depth", "1",
                            "origin", "main"], capture_output=True, text=True, timeout=180)
        fetched = r.returncode == 0
    except Exception:                                 # noqa: BLE001
        fetched = False
    if fetched and repo_rev_sha(repo_dir, "FETCH_HEAD") == tip:
        try:
            subprocess.run(["git", "-C", repo_dir, "reset", "-q", "--hard", "FETCH_HEAD"],
                           capture_output=True, text=True, timeout=60)
        except Exception:                             # noqa: BLE001
            pass
    head = repo_head_sha(repo_dir)
    if head == tip:
        return True, (f"the repo copy was behind main and has been fast-forwarded "
                      f"to {tip[:12]}")
    return False, (f"the repo copy is at {head[:12] if head else 'unknown'} but main's tip "
                   f"is {tip[:12]} -- the repo copy is STALE, so every spec comparison "
                   f"against it would be a false drift")


def clone_repo(dest="/workspace/guard/mig"):
    """Clone the repo if it is not on disk. The spec check needs a repo-side copy
    that came over a DIFFERENT transport than the live fetch, or the comparison
    would compare the contents API with itself.

    The token is NEVER put in the remote URL: `git clone` persists the URL into
    `.git/config`, so an embedded token would leave the secret on disk. Use the
    Basic extraheader instead (Bearer is rejected by git-over-HTTPS).
    """
    if os.path.isdir(os.path.join(dest, "cloud-prompts")):
        return dest
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
    except OSError:
        pass
    cmd = ["git", "clone", "-q", "--depth", "1",
           f"https://github.com/{REPO_SLUG}.git", dest]
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        cmd = ["git", "-c", f"http.extraheader=Authorization: Basic {b64}"] + cmd
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if r.returncode == 0 and os.path.isdir(os.path.join(dest, "cloud-prompts")):
            return dest
    except Exception:                                 # noqa: BLE001
        pass
    return None


def bundle_contains(repo_dir, bundle, marker):
    """Is the marker still present somewhere in the routine's spec bundle?"""
    if not repo_dir or not bundle or not marker:
        return None                                   # unknown -- not a finding
    root = os.path.join(repo_dir, bundle)
    if not os.path.isdir(root):
        return False
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            fp = os.path.join(dirpath, fn)
            try:
                with open(fp, encoding="utf-8", errors="replace") as fh:
                    if marker in fh.read():
                        return True
            except OSError:
                continue
    return False


def check_spec_drift(tasks, EXPECTED, contracts, repo_dir=None, timeout=30,
                     fetcher=None):
    """Compare the spec every routine would fetch with the repo's copy.

    For each routine: the DEPLOYED prompt names the spec URL -- that is the file the
    routine will fetch at run time. Fetch it, hash it, and compare with the repo's
    file. Then confirm the spec still contains the section the routine is supposed
    to produce.
    """
    import hashlib
    fetcher = fetcher or fetch_spec_bytes
    findings, checked = [], []
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        if name.startswith("@") or not name.endswith(".md"):
            continue
        prompt = t.get("prompt") or ""
        paths = extract_repo_paths(prompt)
        spec_path = pick_primary_spec(paths, repo_dir)
        contract = contracts.get(name) or {}
        if not spec_path:
            findings.append({"kind": "SPEC-UNREACHABLE", "cron_name": name,
                             "task_id": t.get("task_id"),
                             "reason": "the deployed prompt names no run-time spec"})
            continue
        repo_file = os.path.join(repo_dir, spec_path) if repo_dir else None
        if repo_dir and not os.path.isfile(repo_file):
            findings.append({"kind": "SPEC-UNREACHABLE", "cron_name": name,
                             "task_id": t.get("task_id"), "path": spec_path,
                             "reason": f"{spec_path} is not in the repo"})
            continue
        body, url, err = fetcher(spec_path, timeout)
        if body is None:
            findings.append({"kind": "SPEC-UNREACHABLE", "cron_name": name,
                             "task_id": t.get("task_id"), "path": spec_path,
                             "reason": err})
            continue
        live_hash = hashlib.sha256(body).hexdigest()
        repo_hash = hashlib.sha256(open(repo_file, "rb").read()).hexdigest() if repo_file else None
        entry = {"kind": "SPEC-DRIFT" if repo_hash != live_hash else "SPEC-OK",
                 "cron_name": name, "task_id": t.get("task_id"), "path": spec_path,
                 "repo_hash": repo_hash, "live_hash": live_hash, "url": url}
        checked.append(entry)
        if repo_hash != live_hash:
            findings.append(entry)
        # the prompt must still point at the spec the contract expects
        want = contract.get("spec_path")
        if want and want != spec_path:
            findings.append({"kind": "SPEC-PATH-MISMATCH", "cron_name": name,
                             "task_id": t.get("task_id"), "path": spec_path,
                             "reason": f"prompt names {spec_path}, contract expects {want}"})
        # the spec must still CONTAIN the section it is supposed to produce
        marker = contract.get("marker")
        if marker:
            found = bundle_contains(repo_dir, contract.get("bundle"), marker)
            if found is False:
                findings.append({"kind": "SPEC-SECTION-MISSING", "cron_name": name,
                                 "task_id": t.get("task_id"), "path": spec_path,
                                 "reason": f"{marker!r} is gone from "
                                           f"{contract.get('bundle')}"})
    return findings, checked


def check_prompt_drift(tasks, repo_dir):
    """Compare every DEPLOYED prompt with the repo's file for it.

    The cron prompt runs this comparison inline, against whatever the repo clone
    happened to hold. A clone that lags main makes a REAL drift disappear -- a
    false "0 drift" -- which is the most expensive answer this routine can give,
    because the whole point of the check is that a stale prompt still fires on
    time and still produces plausible output.

    Here the repo copy has already been pinned to main's tip (see
    ensure_repo_at_tip), so this comparison is against the truth. It lives in the
    detector because the detector is fetched at RUN time: a change to the
    procedure lands on the next fire with no cron_update and no byte-drift risk.

    Returns (findings, checked).
    """
    import hashlib
    findings, checked = [], 0
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        if not name.endswith(".md"):
            continue
        path = os.path.join(repo_dir, "cloud-prompts", "cron-prompts", name)
        if not os.path.exists(path):
            path = os.path.join(repo_dir, "cloud-prompts", name)
        if not os.path.exists(path):
            continue
        checked += 1
        try:
            with open(path, "rb") as fh:
                local = fh.read()
        except OSError:
            continue
        deployed = (t.get("prompt") or "").encode()
        if hashlib.sha256(local).hexdigest() != hashlib.sha256(deployed).hexdigest():
            findings.append({"kind": "PROMPT-DRIFT", "cron_name": name,
                             "task_id": t.get("task_id"),
                             "repo_bytes": len(local), "deployed_bytes": len(deployed)})
    return findings, checked


def check_disabled(tasks, EXPECTED):
    """Routines the ground truth expects to fire that the scheduler has switched OFF.

    Measured 2026-12-24: cron #17 (`50 9,15 * * 1-5`) flipped to `enabled: false`,
    `next_run: 0` between its 09:50 fire and 17:10 ET with no cron_update anywhere - the
    run's own reply said the task had "fired 50 times" and been "auto-paused". Its
    schedule and timezone were untouched, so the schedule check above saw nothing, and
    the pre-close board, the settlement and the next open board simply stopped. A paused
    routine is the one failure this guard could not see.

    THE CAUSE (measured 2026-12-27): the platform gives every task a RUN BUDGET -
    `run_count` is the budget, not a counter - and pauses the task when its recorded runs
    reach it. Re-enabling a task the platform paused adds 50 (#17: 75 -> 125). Re-enabling,
    re-scheduling or pausing-and-resuming a task that has NOT hit its budget adds nothing
    (archive-flip-monitor: 50 -> 50, three ways). So a budget cannot be topped up early;
    the fix is to re-enable a paused routine promptly, which #91's STEP 3b does. This
    function only DETECTS; the prompt re-enables. A ground-truth entry with
    `"enabled": false` is a deliberate pause and is never a finding.
    """
    out = []
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        entry = EXPECTED.get(name)
        if entry is None or entry.get("enabled") is False:
            continue
        en = t.get("enabled")
        off = en is False or (isinstance(en, str) and en.strip().lower() == "false")
        if off:
            out.append({"task_id": t.get("task_id"), "cron_name": name,
                        "next_run": t.get("next_run"),
                        "run_count": t.get("run_count")})
    return out


def check_session_modes(tasks, EXPECTED):
    """L1: live session.mode (and session BINDING) vs the ground truth.

    A guarded external may be deliberately bound to ONE conversation. The ground
    truth records WHICH conversation it is bound to, so a RE-POINTED binding is
    caught even though the mode itself is unchanged. A deliberate binding is not a
    finding; a CHANGED one is.
    """
    findings, bindings = [], []
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        if name not in EXPECTED:
            continue
        want = EXPECTED[name].get("session_mode", SESSION_MODE_DEFAULT)
        sess = t.get("session") or {}
        live_mode = sess.get("mode") or ""
        live_sid = sess.get("session_id") or ""
        if live_mode != want:
            findings.append({
                "task_id": t.get("task_id"),
                "cron_name": name,
                "live_session_mode": live_mode,
                "expected_session_mode": want,
                "live_session_id": live_sid,
            })
            continue
        want_sid = EXPECTED[name].get("session_id") or ""
        if want_sid and live_sid != want_sid:
            # The MODE is still what the ground truth records, but the routine is
            # bound to a DIFFERENT conversation than the one of record. That is a
            # real change and it is REPORTED, never repaired.
            bindings.append({
                "task_id": t.get("task_id"),
                "cron_name": name,
                "live_session_mode": live_mode,
                "expected_session_mode": want,
                "live_session_id": live_sid,
                "expected_session_id": want_sid,
            })
    return findings, bindings


def check_conversation_reuse(tasks, runs_by_task, EXPECTED=None, now_ms=None, tz=None):
    """L2: two runs of one task sharing a session_id == the conversation was reused.

    Every reuse is reported. Whether it is LIVE or HISTORICAL is decided per routine,
    from that routine's own schedule (see `classify_reuse`) -- never by a flat date
    filter, and never by the age of the older run alone.

    A routine deliberately bound to ONE conversation is the exception, and the
    ground truth says so: its runs sharing a session_id is the DESIGN, not a fault.
    What is checked for such a routine is that the conversation it reused is the
    one the ground truth records -- a binding that moved is a real finding.
    """
    EXPECTED = EXPECTED or {}
    if now_ms is None:
        now_ms = int(datetime.now(tz or _et_tz()).timestamp() * 1000)
    findings, checked, fixed_checked = [], [], []
    for t in tasks:
        name = urllib.parse.unquote(t.get("cron_name", ""))
        entry = EXPECTED.get(name) or {}
        is_external = bool(entry.get("external"))
        if not name.endswith(".md") and not is_external:
            continue
        tid = str(t.get("task_id"))
        runs = sorted(runs_by_task.get(tid, []),
                      key=lambda r: r.get("scheduled_at_ms") or 0)
        if not runs:
            if entry.get("fixed_conversation"):
                fixed_checked.append({
                    "cron_name": name,
                    "task_id": t.get("task_id"),
                    "runs": 0,
                    "distinct_conversations": 0,
                    "expected_session_id": entry.get("session_id") or "",
                })
            continue            # no run history in this cycle is not a finding
        sids = [r.get("session_id") for r in runs]
        distinct = sorted({str(s) for s in sids if s})
        # The window comes from the GROUND TRUTH's schedule. The live schedule is the
        # thing that gets corrupted (the GUI collapses `1-5` to `1`), so deriving a
        # window from it would silently narrow the window of every weekday routine.
        schedule = entry.get("schedule") or ""
        spec = parse_cron(schedule)
        if entry.get("fixed_conversation"):
            want_sid = entry.get("session_id") or ""
            fixed_checked.append({
                "cron_name": name,
                "task_id": t.get("task_id"),
                "runs": len(runs),
                "distinct_conversations": len(distinct),
                "expected_session_id": want_sid,
            })
            for sid in distinct:
                if want_sid and str(sid) == str(want_sid):
                    continue        # the recorded conversation itself: by design
                same = [r for r in runs if str(r.get("session_id")) == str(sid)]
                if same:
                    cls = classify_reuse(spec, same, now_ms, tz)
                    findings.append({
                        "kind": "CONV-BINDING",
                        "task_id": t.get("task_id"),
                        "cron_name": name,
                        "session_id": sid,
                        "expected_session_id": want_sid,
                        "runs": len(runs),
                        "distinct_conversations": len(distinct),
                        "schedule": schedule,
                        "classification": cls["classification"],
                        "window_fires": cls["window_fires"],
                        "fires_since": cls["fires_since"],
                        "cycle_days": cls["cycle_days"],
                        "reason": cls["reason"],
                        "reused_in_runs": [
                            {"scheduled_at_ms": r.get("scheduled_at_ms"),
                             "run_id": r.get("run_id")} for r in same
                        ],
                    })
                    break
            continue
        checked.append({
            "cron_name": name,
            "task_id": t.get("task_id"),
            "runs": len(runs),
            "distinct_conversations": len(distinct),
        })
        for sid in distinct:
            same = [r for r in runs if r.get("session_id") == sid]
            if len(same) > 1:
                cls = classify_reuse(spec, same, now_ms, tz)
                findings.append({
                    "task_id": t.get("task_id"),
                    "cron_name": name,
                    "session_id": sid,
                    "runs": len(runs),
                    "distinct_conversations": len(distinct),
                    "schedule": schedule,
                    "classification": cls["classification"],
                    "window_fires": cls["window_fires"],
                    "fires_since": cls["fires_since"],
                    "cycle_days": cls["cycle_days"],
                    "reason": cls["reason"],
                    "reused_in_runs": [
                        {"scheduled_at_ms": r.get("scheduled_at_ms"),
                         "run_id": r.get("run_id")} for r in same
                    ],
                })
                break
    return findings, checked, fixed_checked


def lint_shared_scripts(repo_dir=None):
    """Lint the shared scripts every routine fetches at run time.

    WHY
    ---
    cloud-prompts/_shared/*.sh is executed by every routine in the fleet, on every fire. A
    syntax error in one of them is not one routine's problem — it is all 27 of them, and it
    lands the next time any of them fires. Nothing checked them.

    This runs inside cron #91 (the schedule-drift guard), which fires at 04:05 ET daily —
    before the weekday routines — and which already clones this repo, so the scripts are on
    disk. Because #91 FETCHES this file at run time, adding the check needs no deployment:
    the next 04:05 ET fire picks it up.

    Returns a list of human-readable problems (empty = clean).
    """
    problems = []
    # The repo must come from the CALLER (--repo / the resolved clone), NOT from this file's
    # own location: #91 fetches the detector to a FLAT scratch dir (/workspace/guard/), so
    # resolving from __file__ yields /workspace, where cloud-prompts/_shared/ does not exist
    # ⇒ the sweeps ran against an EMPTY list and the two "must also RUN" scripts were
    # reported MISSING (measured 2026-11-07: the fleet's shared scripts were unlinted).
    repo = repo_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    shared = os.path.join(repo, "cloud-prompts", "_shared")
    tools_dir = os.path.join(repo, "tools")
    if not os.path.isdir(shared):
        problems.append("LINT repo: cloud-prompts/_shared/ not found under %s — "
                        "the lint inspected ZERO files (pass --repo or run from the clone)" % repo)

    scripts = []
    if os.path.isdir(shared):
        scripts += [os.path.join(shared, f) for f in sorted(os.listdir(shared)) if f.endswith(".sh")]
    if os.path.isdir(tools_dir):
        scripts += [os.path.join(tools_dir, f) for f in sorted(os.listdir(tools_dir)) if f.endswith(".sh")]
    for sc in scripts:
        try:
            r = subprocess.run(["sh", "-n", sc], capture_output=True, text=True, timeout=30)
        except Exception as exc:
            problems.append(f"LINT {os.path.basename(sc)}: could not be checked ({exc})")
            continue
        if r.returncode != 0:
            problems.append(f"LINT {os.path.basename(sc)}: sh -n failed: "
                            f"{(r.stderr or '').strip().splitlines()[0] if (r.stderr or '').strip() else 'syntax error'}")

    pys = []
    for d in (shared, tools_dir):
        if os.path.isdir(d):
            pys += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".py")]
    for py in pys:
        try:
            r = subprocess.run([sys.executable, "-m", "py_compile", py],
                               capture_output=True, text=True, timeout=60)
        except Exception as exc:
            problems.append(f"LINT {os.path.basename(py)}: could not be checked ({exc})")
            continue
        if r.returncode != 0:
            problems.append(f"LINT {os.path.basename(py)}: does not compile: "
                            f"{(r.stderr or '').strip().splitlines()[-1] if (r.stderr or '').strip() else 'syntax error'}")

    # The two scripts every routine executes: they must also RUN, not just parse.
    for name in ("verify_delivery.sh", "push_artifact.sh"):
        sc = os.path.join(shared, name)
        if not os.path.exists(sc):
            problems.append(f"LINT {name}: MISSING from cloud-prompts/_shared/")
            continue
        try:
            r = subprocess.run(["sh", sc, "--bogus-argument"], capture_output=True, text=True, timeout=30)
        except Exception as exc:
            problems.append(f"LINT {name}: does not execute ({exc})")
            continue
        if r.returncode == 0:
            problems.append(f"LINT {name}: accepted a bogus argument (should refuse)")
        if "unknown argument" not in (r.stderr or "").lower():
            problems.append(f"LINT {name}: did not report the bad argument clearly")

    return problems

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", required=True, help="saved cron_read view=list JSON")
    ap.add_argument("--run-chunks", default=DEFAULT_RUN_CHUNKS,
                    help="glob for the persisted cron_read view=runs tool results")
    ap.add_argument("--runs-file", help="agent-written run table: '<task_id> <session_id> <scheduled_at_ms>' per line")
    ap.add_argument("--no-run-chunks", action="store_true",
                    help="skip the conversation-reuse proof (schedule check only)")
    ap.add_argument("--repair", action="store_true",
                    help="repair drift via cron_update (needs the MCP tools)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--now", help="epoch seconds for the reference time (testing)")
    ap.add_argument("--ground-truth", default=GROUND_TRUTH_PATH,
                    help="ground-truth JSON (default: tools/schedule-ground-truth.json)")
    ap.add_argument("--repo", help="repo clone to compare the run-time specs against")
    ap.add_argument("--no-spec-check", action="store_true",
                    help="skip the skill-spec drift check (schedule + conversation only)")
    ap.add_argument("--no-fetch-externals", action="store_true",
                    help="do not fetch the guarded externals' own run history")
    ap.add_argument("--spec-timeout", type=int, default=30,
                    help="per-URL timeout for the spec fetch (seconds)")
    args = ap.parse_args()

    # The tasks payload is resolved, not merely opened: the caller's path may
    # hold a HISTORICAL snapshot (see resolve_tasks_source), and comparing that
    # against the ground truth yields findings about a fleet that no longer
    # exists. Measured 2026-12-03: the recipe's chunk glob still matched the
    # 2026-11-23 snapshot after the sandbox changed layout, and the guard
    # reported four phantom PROMPT-DRIFTs.
    try:
        tasks_path, tasks, tasks_note = resolve_tasks_source(
            args.tasks, now_ms=int(datetime.now(_et_tz()).timestamp() * 1000))
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}")
        return 2
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2
    print(tasks_note)
    try:
        EXPECTED = load_ground_truth(args.ground_truth)
    except FileNotFoundError:
        print(f"ERROR: ground truth not found: {args.ground_truth}")
        return 2
    try:
        CONTRACTS = load_spec_contracts(args.ground_truth)
    except Exception:                               # noqa: BLE001
        CONTRACTS = {}
    try:
        EXTERNALS = load_guarded_externals(args.ground_truth)
    except Exception:                               # noqa: BLE001
        EXTERNALS = {}

    now = datetime.now(_et_tz())
    if args.now:
        try:
            now = datetime.fromtimestamp(float(args.now), _et_tz())
        except ValueError:
            print("ERROR: --now must be epoch seconds")
            return 2

    # TWO CLASSES OF GUARDED ROUTINE. The fleet's `.md` routines and the guarded
    # externals are checked by the SAME checks, so both go into one expected set.
    # A guarded external past its `expires` date has done its job and is expected
    # to be GONE (it deletes itself), so it leaves the expected set entirely -- it
    # is then neither expected-live nor a roster gap, whichever way it went.
    EXPIRED = expired_externals(EXTERNALS, now)
    EXPECTED_ALL = dict(EXPECTED)
    for _name, _v in EXTERNALS.items():
        _e = dict(_v)
        _e["external"] = True
        EXPECTED_ALL[_name] = _e
    # A retired external that has GONE (it deletes itself) is neither expected
    # nor a roster gap: it must not raise a MISSING finding every night after
    # it has done its job. One that is STILL there is retired but not gone, and
    # it stays in the roster on both sides so the numbers still balance.
    _live_names = set()
    for _t in tasks:
        _live_names.add(urllib.parse.unquote(_t.get("cron_name", "")))
    RETIRED_GONE = set(_n for _n in EXPIRED if _n not in _live_names)
    EXPECTED_ROSTER = set(EXPECTED_ALL) - RETIRED_GONE

    drift, unknown, missing = [], [], []
    seen = set()
    for t in tasks:
        # The platform URL-encodes the cron_name, so cron #07 arrives as
        # "07-stock-screener-focus-rvol-09%3A45.md" while the repo file is
        # "...-09:45.md". Decode before matching, or the routine silently
        # reports as UNKNOWN + MISSING instead of being checked.
        name = urllib.parse.unquote(t.get("cron_name", ""))
        if name.startswith("@"):
            continue                      # self-reminders are not fleet routines
        entry = EXPECTED_ALL.get(name)
        if entry is None:
            if name.endswith(".md"):
                unknown.append(name)     # a live .md routine the ground truth lacks
            continue                      # a one-off task is not a fleet routine
        seen.add(name)
        want_sched = entry["schedule"]
        want_tz = entry["timezone"]
        live_sched = (t.get("schedule") or "").strip()
        live_tz = (t.get("timezone") or "").strip()
        if live_sched != want_sched or live_tz != want_tz:
            drift.append({
                "task_id": t.get("task_id"),
                "cron_name": name,
                "live_schedule": live_sched,
                "expected_schedule": want_sched,
                "live_timezone": live_tz,
                "expected_timezone": want_tz,
                "next_run": t.get("next_run"),
                "model": t.get("model"),
            })

    for name in EXPECTED_ROSTER:
        if name not in seen:
            missing.append(name)

    mode_findings, binding_findings = check_session_modes(tasks, EXPECTED_ALL)
    disabled = check_disabled(tasks, EXPECTED_ALL)

    roster = check_roster(tasks, EXPECTED_ROSTER)

    reuse_findings, conv_checked = [], []
    run_files = 0
    rejected = 0
    runs_by_task = {}
    now_ms = int(now.timestamp() * 1000)
    if args.runs_file:
        if not os.path.exists(args.runs_file):
            print(f"ERROR: no such file: {args.runs_file}")
            return 2
        runs_by_task, rejected = parse_runs_file(args.runs_file, now_ms=now_ms)
    elif not args.no_run_chunks:
        runs_by_task, run_files = scan_run_chunks(args.run_chunks)
    # The guarded externals are NOT in the agent's hand-written run table (they
    # are not .md routines), so their own history is fetched here. Without it
    # their conversation hygiene would be silently unchecked -- the exact failure
    # mode this guard exists to catch.
    externals_fetched = 0
    external_errors = []
    if EXTERNALS and not args.no_fetch_externals:
        for _t in tasks:
            _name = urllib.parse.unquote(_t.get("cron_name", ""))
            if _name not in EXTERNALS:
                continue
            _tid = str(_t.get("task_id"))
            _runs, _err = fetch_task_runs(_tid)
            if _runs is None:
                # The bridge did not answer. The sandbox may still hold the
                # persisted result of an EARLIER cron_read view=runs call for this
                # task, and that is the same evidence -- so look there before
                # declaring the check impossible.
                _runs = runs_for_task_in_chunks(_tid, args.run_chunks)
                if _runs:
                    _err = None
                    _runs = sanitize_fetched_runs(_runs, now_ms=now_ms)
                    externals_fetched += merge_runs(runs_by_task, {_tid: _runs})
                    continue
                external_errors.append(f"{_name}: {_err}")
                continue
            _runs = sanitize_fetched_runs(_runs, now_ms=now_ms)
            externals_fetched += merge_runs(runs_by_task, {_tid: _runs})
    reuse_findings, conv_checked, fixed_checked = check_conversation_reuse(
        tasks, runs_by_task, EXPECTED=EXPECTED_ALL, now_ms=now_ms)
    live_reuse = [r for r in reuse_findings if r.get("classification") == "LIVE"]
    hist_reuse = [r for r in reuse_findings if r.get("classification") != "LIVE"]

    # --- skill-spec drift -------------------------------------------------------
    spec_findings, spec_checked = [], []
    spec_error = None
    # --- prompt drift -----------------------------------------------------------
    # The same tip-pinned repo copy is the reference side of this comparison, so
    # it runs only when the copy could be pinned.
    prompt_findings, prompt_checked = [], 0
    prompt_error = None
    # Resolve the repo ONCE, OUTSIDE the spec-check block: resolving it inside left the
    # shared-script lint with no repo under --no-spec-check, i.e. a gate that only runs
    # on one path is not a gate.
    repo_dir = find_repo_dir(args.repo)
    if not repo_dir:
        repo_dir = clone_repo()
    # The repo copy must be main's TIP before it is used as the reference side of
    # a spec comparison. A copy that lags main makes every comparison false, and
    # the false direction is the expensive one (it buries a real finding under
    # phantom drift). If the copy cannot be pinned to the tip, the spec check is
    # NOT RUN and the reason is reported -- an unchecked comparison beats a wrong
    # one. Measured 2026-11-15: a clone one minute old still landed on the
    # previous commit and produced 10 phantom SPEC-DRIFT lines.
    repo_state = None
    repo_ok = True
    if repo_dir:
        try:
            repo_ok, repo_state = ensure_repo_at_tip(repo_dir)
        except Exception as exc:                     # noqa: BLE001
            repo_ok, repo_state = False, f"{type(exc).__name__}: {exc}"
    if not args.no_spec_check:
        if not repo_dir:
            spec_error = "no repo clone available (clone failed and no --repo was given)"
        elif not repo_ok:
            spec_error = repo_state
        else:
            try:
                spec_findings, spec_checked = check_spec_drift(
                    tasks, EXPECTED, CONTRACTS, repo_dir=repo_dir,
                    timeout=args.spec_timeout)
            except Exception as exc:                 # noqa: BLE001
                spec_error = f"{type(exc).__name__}: {exc}"
            if not spec_error:
                try:
                    prompt_findings, prompt_checked = check_prompt_drift(tasks, repo_dir)
                except Exception as exc:             # noqa: BLE001
                    prompt_error = f"{type(exc).__name__}: {exc}"
            else:
                prompt_error = spec_error

    report = {"drift": drift, "unknown_routines": unknown, "missing_routines": missing,
              "roster": roster,
              "session_mode_findings": mode_findings,
              "session_binding_findings": binding_findings,
              "conversation_reuse_findings": reuse_findings,
              "fixed_conversation_checked": fixed_checked,
              "expired_externals": sorted(EXPIRED),
              "retired_and_gone": sorted(RETIRED_GONE),
              "conversation_reuse_live": live_reuse,
              "conversation_reuse_historical": hist_reuse,
              "conversation_checked": conv_checked,
              "spec_findings": spec_findings,
              "prompt_drift_findings": prompt_findings,
              "prompt_checked": prompt_checked,
              "spec_checked": len(spec_checked),
              "spec_error": spec_error,
              "run_chunk_files": run_files,
              "disabled_findings": disabled,
              "checked": len(seen), "repaired": []}

    if args.repair and drift:
        report["repaired"] = repair(drift)

    lint_problems = lint_shared_scripts(repo_dir=repo_dir)
    findings = bool(drift or unknown or missing or disabled or mode_findings or binding_findings
                     or live_reuse or lint_problems or spec_findings or spec_error
                     or not roster["match"])

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"checked {len(seen)} routines against the ground truth")
        print(f"linted {len(lint_problems)} problem(s) in the shared scripts")
        print(f"roster: {roster['live']} live / {roster['expected']} expected"
              + ("" if roster["match"] else "  -- MISMATCH"))
        if not findings:
            print("OK: no schedule drift")
        for d in drift:
            print(f"DRIFT  {d['cron_name']}")
            print(f"         live    {d['live_schedule']}  tz={d['live_timezone']}")
            print(f"         expected {d['expected_schedule']}  tz={d['expected_timezone']}")
            print(f"         task_id {d['task_id']}")
        for n in unknown:
            print(f"UNKNOWN  {n}  (not in the ground truth -- add it or ignore)")
        for n in missing:
            print(f"MISSING  {n}  (in the ground truth but not on the scheduler)")
        for x in disabled:
            print(f"DISABLED  {x['cron_name']}  (task_id {x['task_id']}, next_run "
                  f"{x['next_run']}, run_count {x['run_count']}) -- the scheduler has switched "
                  f"it OFF; it will not fire. Re-enable it in STEP 3b (cron_update with "
                  f"enabled: true, schedule and timezone) - a platform run-budget pause comes "
                  f"back with run_count +50")
        if not roster["match"]:
            print(f"ROSTER  {roster['live']} live / {roster['expected']} expected -- the "
                  f"two must be equal or a routine is being checked by nothing")
            for n in roster["in_live_not_expected"]:
                print(f"         live but not in the ground truth: {n}")
            for n in roster["in_expected_not_live"]:
                print(f"         in the ground truth but not live: {n}")
        for r in report["repaired"]:
            print(f"REPAIRED  {r['cron_name']} -> {r['schedule']} (verified)")
        for r in report.get("failed", []):
            print(f"REPAIR-FAILED  {r['cron_name']}: {r['error']}")
        for lp in lint_problems:
            print(f"LINT  {lp}")
        for m in mode_findings:
            print(f"SESSION-MODE  {m['cron_name']}: live mode='{m['live_session_mode']}' "
                  f"expected '{m['expected_session_mode']}' "
                  f"(task_id {m['task_id']}, session_id {m['live_session_id'] or '-'})")
        for b in binding_findings:
            print(f"SESSION-BINDING  {b['cron_name']}: bound to conversation "
                  f"'{b['live_session_id']}' but the ground truth records "
                  f"'{b['expected_session_id']}' (task_id {b['task_id']}) -- REPORT, never repair")
        if rejected:
            print(f"WARNING: {rejected} run-table line(s) rejected as malformed "
                  f"-- a mis-copied digit cannot create a false reuse finding")
        fires = sum(c["runs"] for c in conv_checked)
        convos = sum(c["distinct_conversations"] for c in conv_checked)
        print(f"CONVERSATIONS  {len(conv_checked)} routines checked, {fires} recent run(s), "
              f"{convos} distinct conversation(s)")
        if EXTERNALS:
            print(f"GUARDED EXTERNALS  {len(EXTERNALS)} routine(s) outside the .md "
                  f"convention; {externals_fetched} run(s) fetched from the bridge")
            for _e in external_errors:
                print(f"GUARDED-EXTERNAL-RUNS NOT CHECKED  {_e}")
        for r in reuse_findings:
            cls = r.get("classification", "LIVE")
            if r.get("kind") == "CONV-BINDING":
                print(f"CONV-BINDING {cls}  {r['cron_name']}: {len(r['reused_in_runs'])} run(s) "
                      f"used conversation {r['session_id']}, but the ground truth binds it to "
                      f"conversation {r['expected_session_id']} (task_id {r['task_id']})")
                continue
            print(f"CONV-REUSE {cls}  {r['cron_name']}: conversation {r['session_id']} was used by "
                  f"{len(r['reused_in_runs'])} runs (task_id {r['task_id']})")
            if r.get("window_fires") is not None:
                print(f"           window {r['window_fires']} fire(s) of `{r.get('schedule')}`"
                      f" -- {r.get('fires_since')} fire(s) ago")
            if r.get("reason"):
                print(f"           {r['reason']}")
            for rr in r["reused_in_runs"]:
                when = ""
                if rr.get("scheduled_at_ms"):
                    when = datetime.fromtimestamp(rr["scheduled_at_ms"] / 1000,
                                                  _et_tz()).strftime("%Y-%m-%d %H:%M ET")
                print(f"           run_id {rr.get('run_id')} scheduled {when}")
        print(f"conversation reuse: {len(live_reuse)} live, {len(hist_reuse)} historical")
        for fxc in fixed_checked:
            print(f"FIXED-CONVERSATION  {fxc['cron_name']}: bound to conversation "
                  f"{fxc['expected_session_id'] or '-'} by design; {fxc['runs']} run(s), "
                  f"{fxc['distinct_conversations']} distinct conversation(s) -- verified, not a finding")
        if args.no_spec_check:
            print("spec drift: NOT CHECKED (--no-spec-check)")
        elif spec_error:
            print(f"spec drift: NOT CHECKED -- {spec_error}")
        else:
            print(f"spec drift: {len(spec_checked)} routine(s) compared, "
                  f"{len([s for s in spec_findings if s['kind'] == 'SPEC-DRIFT'])} drifted")
        if repo_state:
            print(f"repo copy: {repo_state}")
        if args.no_spec_check:
            print("prompt drift: NOT CHECKED (--no-spec-check)")
        elif prompt_error:
            print(f"prompt drift: NOT CHECKED -- {prompt_error}")
        else:
            print(f"prompt drift (tip-verified): {len(prompt_findings)} of "
                  f"{prompt_checked} deployed prompts differ from the repo")
        for p in prompt_findings:
            print(f"PROMPT-DRIFT  {p['cron_name']}: repo {p['repo_bytes']}B vs "
                  f"deployed {p['deployed_bytes']}B (task_id {p['task_id']})")
        for s in spec_findings:
            if s["kind"] == "SPEC-DRIFT":
                print(f"SPEC-DRIFT  {s['cron_name']}: repo {s['repo_hash']} vs live {s['live_hash']}")
                print(f"             {s['path']} (task_id {s['task_id']})")
            elif s["kind"] == "SPEC-UNREACHABLE":
                print(f"SPEC-UNREACHABLE  {s['cron_name']}: {s['reason']}")
            elif s["kind"] == "SPEC-SECTION-MISSING":
                print(f"SPEC-SECTION-MISSING  {s['cron_name']}: {s['reason']}")
            elif s["kind"] == "SPEC-PATH-MISMATCH":
                print(f"SPEC-PATH-MISMATCH  {s['cron_name']}: {s['reason']}")
        print(f"RESULT: schedule_drift={len(drift)} unknown={len(unknown)} "
              f"missing={len(missing)} disabled={len(disabled)} session_mode={len(mode_findings)} "
              f"conv_reuse_live={len(live_reuse)} conv_reuse_historical={len(hist_reuse)} "
              f"roster={roster['live']}/{roster['expected']} "
              f"spec_findings={len(spec_findings)} prompt_drift={len(prompt_findings)} "
              f"routines_with_runs={len(conv_checked)}")

        # A REPLY BLOCK, so the lines the reply must carry are not left to the
        # agent's initiative. Copy them verbatim.
        print("--- REPLY BLOCK (copy these lines into the reply verbatim) ---")
        print(f"roster: {roster['live']} live / {roster['expected']} expected")
        for x in disabled:
            print(f"DISABLED {x['cron_name']}: enabled=false, next_run={x['next_run']} "
                  f"(task_id {x['task_id']}) -- re-enable per STEP 3b")
        if not roster["match"]:
            print(f"ROSTER MISMATCH: {roster['live']} live / {roster['expected']} expected")
            for n in roster["in_live_not_expected"]:
                print(f"  live but not in the ground truth: {n}")
            for n in roster["in_expected_not_live"]:
                print(f"  in the ground truth but not live: {n}")
        for s in spec_findings:
            if s["kind"] == "SPEC-DRIFT":
                print(f"SPEC-DRIFT {s['cron_name']}: repo {s['repo_hash']} vs live {s['live_hash']}")
            elif s["kind"] == "SPEC-UNREACHABLE":
                print(f"SPEC-UNREACHABLE {s['cron_name']}: {s['reason']}")
            elif s["kind"] == "SPEC-SECTION-MISSING":
                print(f"SPEC-SECTION-MISSING {s['cron_name']}: {s['reason']}")
            elif s["kind"] == "SPEC-PATH-MISMATCH":
                print(f"SPEC-PATH-MISMATCH {s['cron_name']}: {s['reason']}")
        if spec_error:
            print(f"spec drift: NOT CHECKED -- {spec_error}")
        for p in prompt_findings:
            print(f"PROMPT-DRIFT {p['cron_name']}: repo {p['repo_bytes']}B vs "
                  f"deployed {p['deployed_bytes']}B")
        if prompt_error:
            print(f"prompt drift: NOT CHECKED -- {prompt_error}")
        elif not args.no_spec_check:
            print(f"prompt drift: {len(prompt_findings)} of {prompt_checked} deployed "
                  f"prompts differ from the repo (tip-verified)")
        for b in binding_findings:
            print(f"SESSION-BINDING {b['cron_name']}: bound to conversation "
                  f"'{b['live_session_id']}' but the ground truth records "
                  f"'{b['expected_session_id']}' (task_id {b['task_id']})")
        for r in live_reuse:
            if r.get("kind") == "CONV-BINDING":
                print(f"CONV-BINDING LIVE {r['cron_name']}: {len(r['reused_in_runs'])} run(s) used "
                      f"conversation {r['session_id']}, but the ground truth binds it to conversation "
                      f"{r['expected_session_id']} (task_id {r['task_id']})")
                continue
            print(f"CONV-REUSE LIVE {r['cron_name']}: conversation {r['session_id']} was used by "
                  f"{len(r['reused_in_runs'])} runs (task_id {r['task_id']})")
        print("--- END REPLY BLOCK ---")

    return 1 if findings else 0


def repair(drift):
    """Repair each drifted routine with cron_update.

    Only `schedule` and `timezone` are sent. NEVER send `model` (the MCP tool has
    no such field) and never send `enabled` (the transport coerces it to the
    string "true" and validation fails). A partial update preserves the model
    config, the prompt, the session binding, the project and the task_id --
    verified 2026-10-31 on cron #26: repairing the schedule left the model's
    `thinking.effort: high` untouched.

    Session-mode and conversation-reuse findings are NEVER repaired here. A
    fixed-conversation binding can be a deliberate choice, and the only safe
    response is to report it.
    """
    import subprocess
    repaired, failed = [], []
    for d in drift:
        payload = json.dumps({
            "task_id": d["task_id"],
            "schedule": d["expected_schedule"],
            "timezone": d["expected_timezone"],
        })
        try:
            res = subprocess.run(
                ["mcp_invoke", "--tool", "cron_update", "--args", payload],
                capture_output=True, text=True, timeout=120)
            out = (res.stdout or "") + (res.stderr or "")
            if res.returncode == 0 and '"ok": true' in out:
                repaired.append({"cron_name": d["cron_name"],
                                "schedule": d["expected_schedule"],
                                "task_id": d["task_id"]})
            else:
                failed.append({"cron_name": d["cron_name"], "error": out.strip()[:400]})
        except Exception as exc:                     # noqa: BLE001
            failed.append({"cron_name": d["cron_name"], "error": repr(exc)[:400]})
    return repaired


if __name__ == "__main__":
    sys.exit(main())
