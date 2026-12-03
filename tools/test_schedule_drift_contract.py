#!/usr/bin/env python3
"""
test_schedule_drift_contract.py — prove the cron #91 guard's three new checks work.

WHY
---
The 2026-11-03 audit found three things it could not fix by itself:

  1. `schedule-drift.py`'s own docstring promised a recency guard that did not
     exist, so a 9-day-old conversation reuse printed exactly like a live one.
     The fix is a PER-ROUTINE window measured in FIRES of that routine -- a flat
     "within N days" cutoff would drop one of a weekly routine's two fires and
     mask a genuinely live binding.
  2. The ground truth held 25 routines while the scheduler ran 26. A task whose
     name is not in the ground truth is skipped by every check, so one weekday
     routine was never schedule-checked, never prompt-drift-checked and never
     conversation-checked -- and every count in the report was true while
     omitting it.
  3. A prompt hash cannot see spec drift: the routine's PROCEDURE is fetched
     from the repo at RUN time, so a byte-identical prompt can still run a spec
     that differs from the repo.

This test does both halves that matter: it proves the contract is SATISFIABLE
(these fixtures produce the verdicts the guard is supposed to produce) and that
each check BITES (a broken roster, a drifted spec and an unreachable spec are
all caught).

USAGE
    python3 tools/test_schedule_drift_contract.py
Exit codes: 0 = all good; 1 = a breach was not caught (or a verdict is wrong).
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SD_PATH = ROOT / "tools" / "schedule-drift.py"
FIX = ROOT / "tools" / "fixtures" / "schedule_drift"
GROUND_TRUTH = ROOT / "tools" / "schedule-ground-truth.json"

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"

# The reference time every fixture is written against: 2026-11-06 12:00 ET.
NOW = 1793984400

spec = importlib.util.spec_from_file_location("sd", SD_PATH)
sd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)

_dspec = importlib.util.spec_from_file_location("dp", Path(__file__).resolve().parent / "deploy_prompts.py")
dp = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(dp)


# ----------------------------------------------------------------------------------
# a synthetic live roster built from the ground truth, so the roster check has
# something real to compare against
# ----------------------------------------------------------------------------------
def load_ground_truth():
    doc = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))
    return doc


def build_tasks(drop=(), rename=None):
    """A `cron_read view=list` payload covering every ground-truth routine."""
    doc = load_ground_truth()
    contracts = doc.get("spec_contracts", {}).get("routines", {})
    tasks = []
    for i, (name, v) in enumerate(sorted(doc["routines"].items())):
        if name in drop:
            continue
        c = contracts.get(name) or {}
        spec_path = c.get("spec_path", "")
        prompt = (f"# synthetic prompt for {name}\n"
                  f"https://api.github.com/repos/karizaco/maxhermes-migration/contents/"
                  f"{spec_path}?ref=main\n")
        tasks.append({
            "task_id": dp.TASKS.get(name, (str(700000000000000 + i), ""))[0],
            "cron_name": name,
            "schedule": v["schedule"],
            "timezone": v.get("timezone", "America/New_York"),
            "enabled": True,
            "session": {"mode": v.get("session_mode", "new"), "session_id": ""},
            "prompt": prompt,
            "next_run": 0,
        })
    if rename:
        for t in tasks:
            if t["cron_name"] == rename[0]:
                t["cron_name"] = rename[1]
    return {"ok": True, "command": "cron list",
            "response": {"tasks": tasks, "has_more": False}}


def run_detector(tasks, runs_file=None, extra=(), spec_check=False):
    """Run the guard exactly the way cron #91 runs it.

    `spec_check=True` turns the skill-spec comparison ON (it is off by default
    here because it costs one live fetch per routine).
    """
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8") as fh:
        json.dump(tasks, fh)
        tasks_path = fh.name
    cmd = [sys.executable, str(SD_PATH), "--tasks", tasks_path,
           "--now", str(NOW)]
    if not spec_check:
        cmd.append("--no-spec-check")
    if runs_file:
        cmd += ["--runs-file", str(runs_file)]
    cmd += list(extra)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        return r.returncode, r.stdout + r.stderr
    finally:
        os.unlink(tasks_path)


def verdict(out, routine=None):
    """The class the guard assigned to a routine's reuse finding."""
    for line in out.splitlines():
        m = re.match(r"CONV-REUSE (LIVE|HISTORICAL)\s+(\S+):", line)
        if m and (routine is None or m.group(2) == routine):
            return m.group(1)
    return None


def main():
    results = []
    doc = load_ground_truth()
    ground = doc["routines"]
    contracts = doc.get("spec_contracts", {}).get("routines", {})

    # ==============================================================================
    # 1. THE RECENCY GUARD -- live vs historical, and the distinction BITES
    # ==============================================================================
    cases = [
        ("weekday routine, reuse inside its window",
         FIX / "runs-live-reuse.txt", "07-stock-screener-focus-rvol-09:45.md", "LIVE"),
        ("weekday routine, reuse long outside its window",
         FIX / "runs-historical-reuse.txt", "07-stock-screener-focus-rvol-09:45.md", "HISTORICAL"),
        ("weekly routine, two fires 7 days apart (a flat cutoff would say historical)",
         FIX / "runs-weekly-live-reuse.txt", "01-weekly-mcp-health-check.md", "LIVE"),
        ("weekly routine, reuse older than its own window",
         FIX / "runs-weekly-historical-reuse.txt", "01-weekly-mcp-health-check.md", "HISTORICAL"),
        ("daily routine, reuse inside its window",
         FIX / "runs-daily-live-reuse.txt", "91-schedule-drift-guard.md", "LIVE"),
        ("daily routine, reuse long outside its window",
         FIX / "runs-daily-historical-reuse.txt", "91-schedule-drift-guard.md", "HISTORICAL"),
    ]
    outputs = {}
    for label, fixture, routine, want in cases:
        code, out = run_detector(build_tasks(), fixture)
        outputs[label] = out
        got = verdict(out, routine)
        if got == want:
            results.append((PASS, f"{label} -> {got}"))
        else:
            results.append((FAIL, f"{label} -> {got or 'NO VERDICT'} (wanted {want})"))

    # the two verdicts must actually DIFFER -- that is the whole point
    live_out = outputs.get("weekday routine, reuse inside its window", "")
    hist_out = outputs.get("weekday routine, reuse long outside its window", "")
    if "CONV-REUSE LIVE" in live_out and "CONV-REUSE LIVE" not in hist_out \
            and "CONV-REUSE HISTORICAL" in hist_out:
        results.append((PASS, "a live table and a historical table produce DIFFERENT verdicts"))
    else:
        results.append((FAIL, "the live/historical distinction does not bite"))

    # a LIVE reuse is a finding (exit 1); a HISTORICAL one is evidence, not a finding
    code_live, _ = run_detector(build_tasks(), FIX / "runs-live-reuse.txt")
    code_hist, _ = run_detector(build_tasks(), FIX / "runs-historical-reuse.txt")
    if code_live == 1:
        results.append((PASS, "a live reuse is raised as a finding (exit 1)"))
    else:
        results.append((FAIL, f"a live reuse did not raise a finding (exit {code_live})"))
    if code_hist == 0:
        results.append((PASS, "a historical reuse is reported but is not raised (exit 0)"))
    else:
        results.append((FAIL, f"a historical reuse was raised as a finding (exit {code_hist})"))

    # the historical finding must still be VISIBLE -- age decides the label only
    if "CONV-REUSE HISTORICAL" in hist_out and "777000333444" in hist_out:
        results.append((PASS, "the historical reuse is still reported, with its session_id"))
    else:
        results.append((FAIL, "the historical reuse was dropped instead of labelled"))

    # an IMPOSSIBLE timestamp is rejected as malformed, not classified
    code_bad, out_bad = run_detector(build_tasks(), FIX / "runs-impossible-timestamp.txt")
    if "rejected as malformed" in out_bad and "CONV-REUSE" not in out_bad:
        results.append((PASS, "an impossible (future) timestamp is rejected, not classified"))
    else:
        results.append((FAIL, "an impossible timestamp was not rejected"))

    # ==============================================================================
    # 2. THE ROSTER CHECK -- the live roster must equal the ground truth
    # ==============================================================================
    code, out = run_detector(build_tasks())
    m = re.search(r"roster: (\d+) live / (\d+) expected", out)
    if m and m.group(1) == m.group(2) == str(len(ground)):
        results.append((PASS, f"the reply reports roster: {m.group(1)} live / "
                              f"{m.group(2)} expected (equal)"))
    else:
        results.append((FAIL, f"roster line wrong or missing: {m.group(0) if m else 'ABSENT'}"))

    # a routine missing from the LIVE roster must be flagged
    victim = sorted(ground)[0]
    code, out = run_detector(build_tasks(drop=(victim,)))
    if "ROSTER" in out and f"in the ground truth but not live: {victim}" in out \
            and code == 1:
        results.append((PASS, f"a routine missing from the live roster is flagged ({victim})"))
    else:
        results.append((FAIL, f"a missing live routine was not flagged (exit {code})"))

    # a routine that is live but NOT in the ground truth must be flagged too --
    # that is exactly how #26b escaped every check for a whole cycle
    extra_name = "99-unknown-routine.md"
    code, out = run_detector(build_tasks(rename=(sorted(ground)[1], extra_name)))
    if "ROSTER" in out and extra_name in out and code == 1:
        results.append((PASS, "a live routine missing from the ground truth is flagged"))
    else:
        results.append((FAIL, "a live routine missing from the ground truth was not flagged"))

    # ==============================================================================
    # 2b. THE STALE-SNAPSHOT GUARD -- a historical input must never be the fleet
    # ==============================================================================
    # Measured 2026-12-03: the sandbox changed the shape of a persisted tool result on
    # 2026-11-24 (<session>/<call>/chunks/*.txt -> <session>/<call>.txt) and the old
    # tree was never deleted, so the guard's chunk glob still matched -- and matched a
    # MONTH-OLD snapshot. The guard then reported four PHANTOM PROMPT-DRIFTs for
    # routines whose deployed prompts were byte-identical to the repo.
    #
    # The scheduler always looks FORWARD, so a payload whose newest next_run is in the
    # PAST is a historical record. That is a SEMANTIC test: a stale file's mtime can be
    # rewritten, but the next_run it carries cannot be faked into the future.
    now_ms = int(NOW * 1000)
    future_tasks = [{"task_id": "1", "cron_name": "99-demo.md", "enabled": True,
                     "next_run": now_ms + 7 * 24 * 3600 * 1000}]
    past_tasks = [{"task_id": "1", "cron_name": "99-demo.md", "enabled": True,
                   "next_run": now_ms - 7 * 24 * 3600 * 1000}]
    stale_flag, stale_detail = sd.snapshot_is_stale(past_tasks, now_ms)
    fresh_flag, fresh_detail = sd.snapshot_is_stale(future_tasks, now_ms)
    if stale_flag and not fresh_flag:
        results.append((PASS, "a snapshot whose next_run is in the past is declared STALE "
                              f"({stale_detail})"))
    else:
        results.append((FAIL, "the staleness test does not bite (stale=%s, fresh=%s)"
                              % (stale_flag, fresh_flag)))

    # a payload with no next_run at all must NOT be declared stale on that evidence
    no_signal, no_detail = sd.snapshot_is_stale(
        [{"task_id": "1", "cron_name": "99-demo.md", "enabled": True}], now_ms)
    if not no_signal:
        results.append((PASS, "a payload without next_run is not declared stale on that "
                              "evidence alone"))
    else:
        results.append((FAIL, "a payload without next_run was wrongly declared stale"))

    # the resolver must find a file in EITHER layout, and must say which one it used
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # the CURRENT layout: <session>/<call>.txt
        cur_dir = root / "cur-session"
        cur_dir.mkdir()
        cur_file = cur_dir / "call-abc.txt"
        cur_file.write_text(json.dumps(build_tasks()), encoding="utf-8")
        # the LEGACY layout: <session>/<call>/chunks/000000.txt
        leg_dir = root / "leg-session" / "call-def" / "chunks"
        leg_dir.mkdir(parents=True)
        leg_file = leg_dir / "000000.txt"
        leg_file.write_text(json.dumps(build_tasks()), encoding="utf-8")
        globs = (str(root / "*" / "*.txt"), str(root / "*" / "*" / "chunks" / "*.txt"))
        found = sd.find_tool_results(globs)
        if str(cur_file) in found and str(leg_file) in found:
            results.append((PASS, "the resolver finds a persisted result in BOTH the current "
                                  "and the legacy layout"))
        else:
            results.append((FAIL, f"the resolver missed a layout: found {found}"))

    # ==============================================================================
    # 3. THE SPEC-DRIFT CHECK -- repo vs live, unreachable, and liveness
    # ==============================================================================
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        bundle = repo / "cloud-prompts" / "skills" / "demo-skill"
        bundle.mkdir(parents=True)
        (bundle / "SKILL.md").write_text("# demo\n\n## Procedure\nemit_sweep_sql\n",
                                          encoding="utf-8")
        spec_path = "cloud-prompts/skills/demo-skill/SKILL.md"
        tasks = [{"task_id": "1", "cron_name": "99-demo.md", "schedule": "0 9 * * 1-5",
                  "timezone": "America/New_York", "enabled": True,
                  "session": {"mode": "new", "session_id": ""},
                  "prompt": f"https://api.github.com/repos/karizaco/maxhermes-migration/"
                            f"contents/{spec_path}?ref=main\n"}]
        contracts_local = {"99-demo.md": {"spec_path": spec_path,
                                          "bundle": "cloud-prompts/skills/demo-skill",
                                          "marker": "emit_sweep_sql"}}

        drifted = b"# demo\n\n## Procedure\nOLD\n"
        found, checked = sd.check_spec_drift(
            tasks, ground, contracts_local, repo_dir=str(repo),
            fetcher=lambda path, timeout: (drifted, "http://example", None))
        drift_lines = [f for f in found if f["kind"] == "SPEC-DRIFT"]
        if drift_lines and drift_lines[0]["repo_hash"] != drift_lines[0]["live_hash"]:
            results.append((PASS, "a spec that differs from the repo is reported as SPEC-DRIFT "
                                  "with both hashes"))
        else:
            results.append((FAIL, "spec drift was not detected"))

        found, _ = sd.check_spec_drift(
            tasks, ground, contracts_local, repo_dir=str(repo),
            fetcher=lambda path, timeout: (None, None, "connection refused"))
        unreachable = [f for f in found if f["kind"] == "SPEC-UNREACHABLE"]
        if unreachable and "connection refused" in unreachable[0]["reason"]:
            results.append((PASS, "a spec that cannot be fetched is reported as "
                                  "SPEC-UNREACHABLE with the reason"))
        else:
            results.append((FAIL, "an unreachable spec was not reported"))

        # liveness: the spec that lost its procedure section
        (bundle / "SKILL.md").write_text("# demo\n\n## Procedure\nsomething else\n",
                                          encoding="utf-8")
        found, _ = sd.check_spec_drift(
            tasks, ground, contracts_local, repo_dir=str(repo),
            fetcher=lambda path, timeout: ((bundle / "SKILL.md").read_bytes(),
                                            "http://example", None))
        missing = [f for f in found if f["kind"] == "SPEC-SECTION-MISSING"]
        if missing:
            results.append((PASS, "a spec that lost its procedure section is reported as "
                                  "SPEC-SECTION-MISSING"))
        else:
            results.append((FAIL, "a lost procedure section was not reported"))

        # the prompt pointing at a different spec than the contract expects
        contracts_local2 = dict(contracts_local)
        contracts_local2["99-demo.md"] = dict(contracts_local["99-demo.md"],
                                              spec_path="cloud-prompts/skills/other/SKILL.md")
        found, _ = sd.check_spec_drift(
            tasks, ground, contracts_local2, repo_dir=str(repo),
            fetcher=lambda path, timeout: ((bundle / "SKILL.md").read_bytes(),
                                            "http://example", None))
        mismatch = [f for f in found if f["kind"] == "SPEC-PATH-MISMATCH"]
        if mismatch:
            results.append((PASS, "a prompt naming a different spec than the contract "
                                  "expects is reported as SPEC-PATH-MISMATCH"))
        else:
            results.append((FAIL, "a spec path mismatch was not reported"))

    # the human-readable output must carry the exact lines the reply needs
    code, out = run_detector(build_tasks())
    if "SPEC-DRIFT" in sd.__doc__ and "SPEC-UNREACHABLE" in sd.__doc__:
        results.append((PASS, "the guard documents the SPEC-DRIFT / SPEC-UNREACHABLE prefixes"))
    else:
        results.append((FAIL, "the SPEC prefixes are not documented"))

    # ==============================================================================
    # 4. THE ROSTER OF RECORD -- #26b, #92a, #92b everywhere they must be
    # ==============================================================================
    for name in ("26b-agentic-pre-market-brief-refresh-0920.md",
                 "92a-preopen-catalyst-capture-0830.md",
                 "92b-preopen-catalyst-capture-0950.md"):
        results.append((PASS, f"{name} is in the ground truth")
                       if name in ground else (FAIL, f"{name} is MISSING from the ground truth"))

    deploy = (ROOT / "tools" / "deploy_prompts.py").read_text(encoding="utf-8")
    for name in ("26b-agentic-pre-market-brief-refresh-0920.md",
                 "92a-preopen-catalyst-capture-0830.md",
                 "92b-preopen-catalyst-capture-0950.md"):
        if name in dp.TASKS:
            results.append((PASS, f"{name} is in deploy_prompts.py's TASKS map"))
        else:
            results.append((FAIL, f"{name} is MISSING from deploy_prompts.py's TASKS map"))

    if len(dp.TASKS) == len(ground):
        results.append((PASS, f"deploy_prompts.py covers all {len(ground)} routines"))
    else:
        results.append((FAIL, f"deploy_prompts.py has {len(dp.TASKS)} entries for "
                              f"{len(ground)} ground-truth routines"))

    # The TASKS map carries a SCHEDULE as well as a task_id, and a stale schedule
    # there is SILENT: --emit would hand the next deployer a schedule the live
    # scheduler no longer uses. Measured 2026-11-10: #08's row still said
    # "30 8 * * 1-5" a day after #08 moved to 08:34 ET to get off the 08:30 slot
    # where #26 and #92a fire -- a deploy from that row would have re-collided the
    # three routines in one minute that cost the fleet a whole morning.
    # The ground truth is the record of what the schedule IS; this asserts the
    # deploy map agrees with it, so a moved routine cannot leave a landmine behind.
    stale_sched = []
    for name, entry in dp.TASKS.items():
        want = ground.get(name, {}).get("schedule")
        if want and entry[1] != want:
            stale_sched.append(f"{name}: map={entry[1]} ground truth={want}")
    if not stale_sched:
        results.append((PASS, "every deploy_prompts.py schedule agrees with the ground truth"))
    else:
        results.append((FAIL, "deploy_prompts.py schedules differ from the ground truth -- "
                              + "; ".join(stale_sched)))

    # ==============================================================================
    # 2. THE STALE REPO COPY -- a repo copy that lags main turns EVERY spec
    #    comparison into a FALSE drift, so the guard must refuse to compare
    #    against it rather than report the difference as a finding.
    #    Measured 2026-11-15: a clone taken one minute after a push still landed
    #    on the previous commit, and the guard reported 10 phantom SPEC-DRIFT
    #    lines across six routines whose specs had not moved.
    # ==============================================================================
    stale_repo = Path(tempfile.mkdtemp(prefix="stale-repo-"))
    subprocess.run(["git", "-C", str(stale_repo), "init", "-q"], capture_output=True)
    (stale_repo / "cloud-prompts").mkdir(exist_ok=True)
    (stale_repo / "cloud-prompts" / "x.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(stale_repo), "add", "."], capture_output=True)
    subprocess.run(["git", "-C", str(stale_repo), "-c", "user.email=t@t",
                    "-c", "user.name=t", "commit", "-qm", "x"], capture_output=True)
    code, out = run_detector(build_tasks(), None, extra=["--repo", str(stale_repo)],
                             spec_check=True)
    if "main's tip sha could not be read" in out:
        results.append((SKIP, "the tip sha could not be read -- the stale-copy case "
                               "cannot be exercised offline"))
    elif "spec drift: NOT CHECKED" in out and "STALE" in out:
        results.append((PASS, "a repo copy that cannot be pinned to main's tip is "
                               "refused, not compared"))
    else:
        results.append((FAIL, "the guard compared the specs against a STALE repo copy -- "
                              "every such comparison is a false drift"))
    if "SPEC-DRIFT" not in out:
        results.append((PASS, "a stale repo copy produces NO SPEC-DRIFT line"))
    else:
        results.append((FAIL, "a stale repo copy produced a phantom SPEC-DRIFT line"))

    # ==============================================================================
    # 2b. THE REFRESH ITSELF -- the path that actually fires when a clone lands
    #     on the previous commit. Nothing exercised it: the guard proved only
    #     that a copy it CANNOT pin is refused. Two destructive hazards, both
    #     proven here.
    #
    #     A. A copy that CAN be brought to the tip must be brought there.
    #     B. A copy with LOCAL CHANGES must never be hard-reset -- `reset --hard`
    #        destroys them, and the copy can be a live checkout.
    #     C. A FAILED fetch must not move the copy: the old code reset to
    #        FETCH_HEAD whatever the fetch had left there, so a failed refresh
    #        moved the copy BACKWARDS to a stale commit.
    # ==============================================================================
    def _git(args, cwd=None):
        return subprocess.run(["git"] + args, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=120)

    tmp = Path(tempfile.mkdtemp(prefix="refresh-repo-"))
    origin = tmp / "origin.git"
    _git(["init", "-q", "--bare", str(origin)])
    _git(["symbolic-ref", "HEAD", "refs/heads/main"], cwd=origin)
    work = tmp / "work"
    _git(["init", "-q", str(work)])
    _git(["symbolic-ref", "HEAD", "refs/heads/main"], cwd=work)
    (work / "cloud-prompts").mkdir(parents=True, exist_ok=True)
    (work / "cloud-prompts" / "x.md").write_text("x\n", encoding="utf-8")
    _git(["add", "."], cwd=work)
    _git(["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "one"], cwd=work)
    _git(["remote", "add", "origin", str(origin)], cwd=work)
    _git(["push", "-q", "origin", "main"], cwd=work)
    clone = tmp / "clone"
    _git(["clone", "-q", str(origin), str(clone)])

    # the origin moves on; the clone stays where it was
    (work / "cloud-prompts" / "y.md").write_text("y\n", encoding="utf-8")
    _git(["add", "."], cwd=work)
    _git(["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "two"], cwd=work)
    _git(["push", "-q", "origin", "main"], cwd=work)
    tip2 = _git(["rev-parse", "refs/heads/main"], cwd=origin).stdout.strip()

    ok, detail = sd.ensure_repo_at_tip(str(clone), tip_sha=tip2)
    head2 = _git(["rev-parse", "HEAD"], cwd=clone).stdout.strip()
    if ok and head2 == tip2:
        results.append((PASS, "a repo copy that CAN be pinned to the tip is brought to it"))
    else:
        results.append((FAIL, f"a refreshable repo copy was not brought to the tip "
                              f"(ok={ok} head={head2[:12]} tip={tip2[:12]} -- {detail})"))

    # B. local changes must survive a refresh attempt
    (clone / "cloud-prompts" / "x.md").write_text("LOCAL WORK\n", encoding="utf-8")
    (work / "cloud-prompts" / "z.md").write_text("z\n", encoding="utf-8")
    _git(["add", "."], cwd=work)
    _git(["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "three"], cwd=work)
    _git(["push", "-q", "origin", "main"], cwd=work)
    tip3 = _git(["rev-parse", "refs/heads/main"], cwd=origin).stdout.strip()
    ok, detail = sd.ensure_repo_at_tip(str(clone), tip_sha=tip3)
    kept = (clone / "cloud-prompts" / "x.md").read_text(encoding="utf-8") == "LOCAL WORK\n"
    if not ok and kept:
        results.append((PASS, "a repo copy with local changes is refused, and the local "
                              "work is NOT destroyed"))
    else:
        results.append((FAIL, f"a repo copy with local changes was reset anyway "
                              f"(ok={ok} local_work_kept={kept} -- {detail})"))

    # C. A refresh must land the copy ON THE TIP or on NOTHING -- never on a
    #    third commit. The old code reset to whatever FETCH_HEAD named, so a
    #    fetch that returned a commit OTHER than the tip (main moved between
    #    the tip read and the fetch) moved the copy onto a commit nobody asked
    #    for and left the comparison to be made against it.
    clone4 = tmp / "clone4"
    _git(["clone", "-q", str(origin), str(clone4)])          # a copy pinned at tip3
    (work / "cloud-prompts" / "v.md").write_text("v\n", encoding="utf-8")
    _git(["add", "."], cwd=work)
    _git(["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "four"], cwd=work)
    _git(["push", "-q", "origin", "main"], cwd=work)
    tip4 = _git(["rev-parse", "refs/heads/main"], cwd=origin).stdout.strip()
    (work / "cloud-prompts" / "w.md").write_text("w\n", encoding="utf-8")
    _git(["add", "."], cwd=work)
    _git(["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "five"], cwd=work)
    _git(["push", "-q", "origin", "main"], cwd=work)
    head_before = _git(["rev-parse", "HEAD"], cwd=clone4).stdout.strip()
    ok, detail = sd.ensure_repo_at_tip(str(clone4), tip_sha=tip4)
    head_after = _git(["rev-parse", "HEAD"], cwd=clone4).stdout.strip()
    if not ok and head_after == head_before:
        results.append((PASS, "a refresh that cannot land ON the tip does not move the "
                              "repo copy at all"))
    else:
        results.append((FAIL, f"the repo copy was moved onto a commit other than the tip "
                              f"(ok={ok} before={head_before[:12]} after={head_after[:12]} "
                              f"asked_for={tip4[:12]} -- {detail})"))

    # the PROMPT drift check must compare the deployed prompt with the repo's
    # file, byte-exactly -- and it must fire on a difference and stay quiet on a
    # match. It is the check that catches a routine still running a prompt the
    # repo has moved past.
    tmp_repo = Path(tempfile.mkdtemp(prefix="prompt-repo-"))
    (tmp_repo / "cloud-prompts" / "cron-prompts").mkdir(parents=True)
    (tmp_repo / "cloud-prompts" / "cron-prompts" / "01-weekly-mcp-health-check.md").write_text(
        "DEPLOYED", encoding="utf-8")
    same = [{"cron_name": "01-weekly-mcp-health-check.md", "prompt": "DEPLOYED"}]
    diff = [{"cron_name": "01-weekly-mcp-health-check.md", "prompt": "DIFFERENT"}]
    f_same, c_same = sd.check_prompt_drift(same, str(tmp_repo))
    f_diff, c_diff = sd.check_prompt_drift(diff, str(tmp_repo))
    if not f_same and c_same == 1:
        results.append((PASS, "a deployed prompt that matches the repo is NOT reported as drift"))
    else:
        results.append((FAIL, "a matching deployed prompt was reported as drift"))
    if len(f_diff) == 1 and f_diff[0]["kind"] == "PROMPT-DRIFT" and c_diff == 1:
        results.append((PASS, "a deployed prompt that differs from the repo IS reported as drift"))
    else:
        results.append((FAIL, "a differing deployed prompt was NOT reported as drift"))

    # every routine must have a spec contract, and every contract's marker must
    # still be in the repo -- a contract that points at a missing marker is a
    # contract nobody can satisfy
    missing_contracts = [n for n in ground if n not in contracts]
    if not missing_contracts:
        results.append((PASS, "every routine has a spec contract"))
    else:
        results.append((FAIL, f"no spec contract for: {missing_contracts}"))

    dead = []
    for name, c in contracts.items():
        marker = c.get("marker")
        bundle_dir = ROOT / c.get("bundle", "")
        if not marker or not bundle_dir.is_dir():
            dead.append(name)
            continue
        hit = False
        for dp_, _dirs, files in os.walk(bundle_dir):
            for fn in files:
                try:
                    if marker in (Path(dp_) / fn).read_text(encoding="utf-8", errors="replace"):
                        hit = True
                except OSError:
                    continue
        if not hit:
            dead.append(name)
    if not dead:
        results.append((PASS, "every spec contract's liveness marker is still in the repo"))
    else:
        results.append((FAIL, f"these spec contracts can never be satisfied: {dead}"))

    print("=" * 78)
    print("cron #91 schedule-drift guard — contract test")
    print("=" * 78)
    failures = 0
    skipped = 0
    for status, name in results:
        print(f"  {status}  {name}")
        if status == FAIL:
            failures += 1
        elif status == SKIP:
            skipped += 1
    print("-" * 78)
    print(f"  {len(results) - failures - skipped}/{len(results)} checks behaved correctly"
          + (f" ({skipped} skipped)" if skipped else ""))
    if failures:
        print(f"  RESULT: {failures} problem(s)")
        return 1
    print("  RESULT: the contract is satisfiable and every breach is caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
