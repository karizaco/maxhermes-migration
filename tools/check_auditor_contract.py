#!/usr/bin/env python3
"""
check_auditor_contract.py - the GATE on cron #90's output.

WHY A GATE
----------
Cron #90 (delivery-auditor) is the fleet's external observer: it decides which
routines delivered, which are missing, and WHY. It is also a REASONING routine,
so it can - and did - get the classification wrong in ways that look fine:

  * a routine that ran and correctly wrote nothing was reported MISSING,
    because the auditor had only three states and no way to say "ran, and
    correctly produced no artifact";
  * a gap line was published with an EMPTY reason, so the operator had to go
    and find the cause themselves;
  * a live routine that was absent from the ground truth was never checked at
    all, and the audit reported `roster_desync: 0` while it was unmonitored.

A prose rule does not prevent any of that. This checker does. It reads what
the audit actually produced - the status file AND the digest that is published
to the operator - and fails when the output breaks the contract in
`tools/auditor-contract.json`.

USAGE
-----
  python3 tools/check_auditor_contract.py --status _audit/status.json
  python3 tools/check_auditor_contract.py --status _audit/status.json \
      --reply digest.txt --tasks tasks.json --prompt 90-delivery-auditor.md

  --status        the produced _audit/status.json (required)
  --reply         the digest text that was published (the reply body)
  --tasks         the saved `cron_read view=list` JSON, to re-run the roster
                  check and prove every live-but-unrostered routine was named
  --ground-truth  default: tools/schedule-ground-truth.json
  --contract      default: tools/auditor-contract.json
  --prompt        the deployed prompt, to assert it still carries the contract's
                  reply templates verbatim
  --procedure     the procedure file the prompt fetches at run time, to assert
                  its inline fallback copy of the contract still agrees with the
                  contract file

EXIT CODES
----------
  0  the output satisfies the contract
  1  at least one contract violation - every violation is printed
  2  usage / input error
"""

# CHECKER_VERSION: auditor-contract-2026-12-20.1
CHECKER_VERSION = "auditor-contract-2026-12-20.1"
# CHECKER_VERSION: auditor-contract-2026-11-20.1 (legacy build accepted)
#
# The legacy marker is kept on purpose, for ONE transitional reason. The procedure
# file is fetched at RUN time, and the CDNs cache it independently: if a stale copy of
# the PREVIOUS procedure (which demands the 2026-11-20.1 marker) were ever the copy
# the routine ran, it would REFUSE this gate - the new gate does not carry its marker -
# and that cycle would publish with NO gate at all. Carrying the old marker here means
# such a procedure accepts THIS gate instead, and the gate then skips only the checks
# that procedure does not teach (the hygiene rules) while running every other one.
# The reverse direction stays safe: a stale gate does not carry the 2026-12-20.1 marker,
# so the current procedure still refuses it.
#
# Remove this line once no procedure copy can demand the 2026-11-20.1 marker again.
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_CONTRACT = os.path.join(HERE, "auditor-contract.json")
DEFAULT_GROUND_TRUTH = os.path.join(HERE, "schedule-ground-truth.json")

DASH = r"(?:\u2014|\u2013|--)"

RE_SUMMARY = re.compile(r"^audit:\s+(\S+)\s+due=(\d+)\s+delivered=(\d+)\s+missing=(\d+)\s*$")
RE_GAP = re.compile(r"^gap:\s+(\S+)\s+(\S+)\s+(\S+)\s+" + DASH +
                    r"\s+cause=(\S+)\s+age_h=([0-9]+(?:\.[0-9]+)?)"
                    r"(?:\s+" + DASH + r"\s+(.*))?$")
RE_GAP_BARE = re.compile(r"^gap:\s+(\S+)\s+(\S+)\s+(\S+)\s+" + DASH + r"\s*(.*)$")
RE_SKIPPED = re.compile(r"^skipped:\s+(\S+)\s+(.+?)(?:\s+" + DASH + r"\s+(\S+))?\s*$")
RE_ROSTER_GAP = re.compile(r"^roster_gap:\s+(.+?)\s+\(task\s+(\S+)\)\s+is live but not in\s+"
                           r"schedule-ground-truth\.json\s*$")
RE_STREAK = re.compile(r"^streak:\s+(\S+)\s+(\d+)\s+consecutive missed fires\s*$")
RE_PUSH = re.compile(r"^push:\s+(.+)$")
# Every non-blank line of the reply must be one of these kinds. The reply is
# MACHINE-READ: a prose line is not a line the reader can parse, and a prose
# OPENER makes every audit's first line differ from the last.
REPLY_LINE_KINDS = ("audit:", "gap:", "skipped:", "roster_gap:", "streak:", "push:", "errors:")
# The procedure file must carry this marker before the gate enforces the reply hygiene
# rules: a procedure that does not teach a rule cannot be held to it. The fleet uses
# the same pattern everywhere else (WINDOW_CHECK_V2, AUDITOR_PROCEDURE_V1).
REPLY_HYGIENE_MARKER = "AUDITOR-REPLY-HYGIENE-V1"
RE_ERRORS = re.compile(r"^errors:\s+(\d+)\s*$")


class Report:
    """Collects contract violations. Every one is printed; none is fatal."""

    def __init__(self):
        self.failures = []
        self.checks = 0

    def check(self, ok, cid, message):
        self.checks += 1
        if not ok:
            self.failures.append(f"FAIL {cid} {message}")
        return bool(ok)

    def fail(self, cid, message):
        self.checks += 1
        self.failures.append(f"FAIL {cid} {message}")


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


def load_contract(path):
    doc = _read_json(path)
    for key in ("causes", "state_vocabulary", "gap_labels", "label_causes",
                "status_schema", "digest"):
        if key not in doc:
            raise ValueError(f"contract is missing '{key}'")
    return doc


def check_status(status, contract, rep):
    """Every rule the status file itself must satisfy."""
    schema = contract["status_schema"]
    for key in schema["required_top_level"]:
        rep.check(key in status, "C02",
                  f"status.json is missing the required top-level key '{key}'")
    if "audit_date_et" not in status or "audit_run_et" not in status:
        return

    gaps = status.get("gaps")
    if not rep.check(isinstance(gaps, list), "C03", "status.json 'gaps' must be a list"):
        return
    causes = set(contract["causes"])
    labels = set(contract["gap_labels"])
    label_causes = contract["label_causes"]

    missing_gaps = 0
    for i, g in enumerate(gaps):
        if not isinstance(g, dict):
            rep.fail("C03", f"gaps[{i}] is not an object")
            continue
        for field in schema["gap_fields"]:
            rep.check(field in g, "C03",
                      f"gaps[{i}] ({g.get('routine', '?')}) is missing the field '{field}'")
        label = g.get("label")
        cause = g.get("cause")
        rep.check(label in labels, "C04",
                  f"gaps[{i}] ({g.get('routine', '?')}) has the unknown label '{label}'")
        rep.check(cause in causes, "C04",
                  f"gaps[{i}] ({g.get('routine', '?')}) has the cause '{cause}', which is not in "
                  f"the controlled vocabulary {sorted(causes)}")
        if label in label_causes and cause in causes:
            rep.check(cause in label_causes[label], "C05",
                      f"gaps[{i}] ({g.get('routine', '?')}) pairs label '{label}' with cause "
                      f"'{cause}', which that label does not accept")
        age = g.get("gap_age_hours")
        rep.check(isinstance(age, (int, float)) and not isinstance(age, bool) and age >= 0,
                  "C06", f"gaps[{i}] ({g.get('routine', '?')}) has a non-numeric or negative "
                         f"gap_age_hours ({age!r})")
        streak = g.get("streak")
        rep.check(isinstance(streak, int) and not isinstance(streak, bool) and streak >= 0,
                  "C07", f"gaps[{i}] ({g.get('routine', '?')}) has a non-integer or negative "
                         f"streak ({streak!r})")
        if label == "MISSING":
            missing_gaps += 1

    # The headline count must agree with the gaps it summarises.
    rep.check(status.get("missing") == missing_gaps, "C10",
              f"status.json 'missing' is {status.get('missing')!r} but {missing_gaps} gap(s) "
              f"carry the label MISSING")
    delivered = status.get("delivered")
    due = status.get("due")
    if isinstance(due, int) and isinstance(delivered, int) and isinstance(missing_gaps, int):
        rep.check(due >= delivered + missing_gaps, "C10",
                  f"status.json due={due} is smaller than delivered={delivered} + "
                  f"missing={missing_gaps}")

    # skipped_by_design: a reason is mandatory, and it must never be a MISSING.
    skipped = status.get("skipped_by_design")
    if rep.check(isinstance(skipped, list), "C08",
                 "status.json 'skipped_by_design' must be a list"):
        missing_routines = {g.get("routine") for g in gaps
                            if isinstance(g, dict) and g.get("label") == "MISSING"}
        for i, s in enumerate(skipped):
            if not isinstance(s, dict):
                rep.fail("C08", f"skipped_by_design[{i}] is not an object")
                continue
            for field in schema["skipped_fields"]:
                rep.check(field in s, "C08",
                          f"skipped_by_design[{i}] ({s.get('routine', '?')}) is missing "
                          f"the field '{field}'")
            reason = s.get("reason")
            rep.check(isinstance(reason, str) and reason.strip() != "", "C08",
                      f"skipped_by_design[{i}] ({s.get('routine', '?')}) has no reason - a "
                      f"routine that skipped by design must say why")
            rep.check(s.get("routine") not in missing_routines, "C09",
                      f"routine '{s.get('routine')}' is both skipped_by_design and a MISSING "
                      f"gap - a deliberate skip is never a delivery failure")
        count = status.get("skipped_by_design_count")
        rep.check(count is None or count == len(skipped), "C08",
                  f"status.json 'skipped_by_design_count' is {count!r} but "
                  f"{len(skipped)} routine(s) are listed")

    # The per-routine map: every routine carries a state and a streak.
    routines = status.get("routines")
    if rep.check(isinstance(routines, dict), "C11",
                 "status.json 'routines' must be an object keyed by routine name"):
        states = set(contract["state_vocabulary"])
        for name, r in routines.items():
            if not isinstance(r, dict):
                rep.fail("C11", f"routines['{name}'] is not an object")
                continue
            for field in schema["routine_fields"]:
                rep.check(field in r, "C11",
                          f"routines['{name}'] is missing the field '{field}'")
            rep.check(r.get("state") in states, "C11",
                      f"routines['{name}'] has the unknown state '{r.get('state')}'")
            streak = r.get("streak")
            rep.check(isinstance(streak, int) and not isinstance(streak, bool) and streak >= 0,
                      "C11", f"routines['{name}'] has a non-integer or negative streak "
                             f"({streak!r})")

    # C14 — a late delivery must be VISIBLE. A routine whose state is `delivered_late` MUST
    # have a `stalled` gap line, and a `stalled` gap line MUST name a routine whose state is
    # `delivered_late`. The run record's duration measures the DISPATCH, not the work, so
    # without this pairing a fire that was blocked for hours and then published late reads
    # exactly like a healthy one — which is the defect this clause exists to close.
    stalled_routines = {g.get("routine") for g in gaps
                        if isinstance(g, dict) and g.get("label") == "stalled"}
    if isinstance(routines, dict):
        for name, r in routines.items():
            state = r.get("state")
            has = name in stalled_routines
            rep.check((state == "delivered_late") == has, "C14",
                      f"routines['{name}'] has state '{state}' but "
                      f"{'no' if not has else 'a'} 'stalled' gap line")
    for g in gaps:
        if isinstance(g, dict) and g.get("label") == "stalled":
            name = g.get("routine")
            rep.check(isinstance(routines, dict) and isinstance(routines.get(name), dict)
                      and routines[name].get("state") == "delivered_late", "C14",
                      f"a 'stalled' gap line names '{name}', whose state is not 'delivered_late'")

    # C16 — the latency is a PUBLISHED field, not prose. A routine that delivered carries a
    # numeric `delivery_latency_min`; a routine with no artifact carries null. A delivered
    # routine with no latency is a late delivery nobody measured.
    if isinstance(routines, dict):
        for name, r in routines.items():
            lat = r.get("delivery_latency_min")
            state = r.get("state")
            if state in ("delivered", "delivered_late"):
                rep.check(isinstance(lat, (int, float)) and not isinstance(lat, bool)
                          and lat >= 0, "C16",
                          f"routines['{name}'] has state '{state}' but no numeric "
                          f"delivery_latency_min ({lat!r})")
            else:
                rep.check(lat is None, "C16",
                          f"routines['{name}'] has state '{state}' but carries a "
                          f"delivery_latency_min ({lat!r}); only a delivered routine has one")

    # C17 — the delivered / delivered_late call must agree with the ALLOWED latency.
    # The allowed value is PER ROUTINE: `latency.per_routine_allowed_minutes` names the
    # routines the operator accepts a slower run from; every other routine uses the
    # default. A single global number makes a chronically-slow routine flap between
    # 'delivered' and 'delivered_late' on noise - measured 2026-11-12: cron #20 ran
    # 42.7 / 50.5 / 46.1 min over three days against a 45-minute default.
    lat_contract = contract.get("latency") or {}
    default_allowed = lat_contract.get("default_allowed_minutes", 45)
    per_routine = lat_contract.get("per_routine_allowed_minutes") or {}
    if isinstance(routines, dict):
        for name, r in routines.items():
            if not isinstance(r, dict):
                continue
            lat = r.get("delivery_latency_min")
            state = r.get("state")
            if state not in ("delivered", "delivered_late"):
                continue
            if not isinstance(lat, (int, float)) or isinstance(lat, bool):
                continue                      # C16 already covers a missing latency
            allowed = per_routine.get(name, default_allowed)
            if not isinstance(allowed, (int, float)) or isinstance(allowed, bool):
                continue
            expected = "delivered_late" if lat > allowed else "delivered"
            rep.check(state == expected, "C17",
                      f"routines['{name}'] is '{state}' with a latency of {lat} min, but its "
                      f"allowed value is {allowed} min - the state must be '{expected}'")

    # C18 — a degraded artifact is a FAILING delivery, and it must say so exactly once.
    # 'present_but_empty' means the push landed a stub: the file IS there (so the routine's
    # state stays 'delivered' and the headline 'missing' count is untouched) but the same
    # routine must not ALSO be published as a MISSING gap.
    if isinstance(routines, dict):
        for g in gaps:
            if not isinstance(g, dict) or g.get("label") != "present_but_empty":
                continue
            name = g.get("routine")
            entry = routines.get(name)
            rep.check(isinstance(entry, dict) and entry.get("state") == "delivered", "C18",
                      f"a 'present_but_empty' gap names '{name}', whose state is "
                      f"{(entry or {}).get('state')!r} - a stub landed, so the state must be "
                      f"'delivered' (the file IS on the branch)")
            rep.check(name not in {x.get('routine') for x in gaps
                                   if isinstance(x, dict) and x.get('label') == 'MISSING'},
                      "C18",
                      f"'{name}' is published as both present_but_empty and MISSING - a degraded "
                      f"artifact and a missing artifact are different findings")

    # roster_gap entries
    rg = status.get("roster_gap")
    if rep.check(isinstance(rg, list), "C12", "status.json 'roster_gap' must be a list"):
        for i, g in enumerate(rg):
            if not isinstance(g, dict):
                rep.fail("C12", f"roster_gap[{i}] is not an object")
                continue
            for field in schema["roster_gap_fields"]:
                rep.check(field in g, "C12",
                          f"roster_gap[{i}] is missing the field '{field}'")

    # audit_status must agree with the findings.
    asg = status.get("audit_status")
    if asg in ("ok", "gaps_found"):
        finding_labels = {"MISSING", "present_but_empty", "roster_desync", "stalled"}
        has_finding = any(isinstance(g, dict) and g.get("label") in finding_labels for g in gaps)
        has_finding = has_finding or bool(rg)
        rep.check(not (asg == "ok" and has_finding), "C13",
                  "status.json audit_status is 'ok' but the file carries findings")
        rep.check(not (asg == "gaps_found" and not has_finding), "C13",
                  "status.json audit_status is 'gaps_found' but no finding is present")


def check_reply(reply, status, contract, rep):
    """Every rule the published digest must satisfy."""
    causes = set(contract["causes"])
    lines = [ln.strip() for ln in reply.splitlines() if ln.strip()]

    summaries = [ln for ln in lines if RE_SUMMARY.match(ln)]
    rep.check(len(summaries) == 1, "D01",
              f"the digest must carry exactly one 'audit: <date> due= delivered= missing=' "
              f"line; found {len(summaries)}")
    if summaries:
        m = RE_SUMMARY.match(summaries[0])
        date, due, delivered, missing = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
        rep.check(date == status.get("audit_date_et"), "D01",
                  f"the digest audits {date} but the status file audits "
                  f"{status.get('audit_date_et')}")
        rep.check(due == status.get("due"), "D01",
                  f"the digest says due={due} but the status file says {status.get('due')}")
        rep.check(delivered == status.get("delivered"), "D01",
                  f"the digest says delivered={delivered} but the status file says "
                  f"{status.get('delivered')}")
        rep.check(missing == status.get("missing"), "D01",
                  f"the digest says missing={missing} but the status file says "
                  f"{status.get('missing')}")

    push_lines = [ln for ln in lines if RE_PUSH.match(ln)]
    rep.check(len(push_lines) == 1, "D02",
              f"the digest must carry exactly one 'push:' line; found {len(push_lines)}")
    errors_lines = [ln for ln in lines if RE_ERRORS.match(ln)]
    rep.check(len(errors_lines) == 1, "D03",
              f"the digest must carry exactly one 'errors:' line; found {len(errors_lines)}")
    errors = int(RE_ERRORS.match(errors_lines[0]).group(1)) if errors_lines else 0

    # Gap lines: every one carries a cause from the vocabulary and an age.
    digest_gaps = []
    bare_gap_lines = []
    for ln in lines:
        if not ln.startswith("gap:"):
            continue
        m = RE_GAP.match(ln)
        if m:
            digest_gaps.append({"routine": m.group(1), "label": m.group(2), "path": m.group(3),
                                "cause": m.group(4), "age_h": float(m.group(5)),
                                "detail": (m.group(6) or "").strip()})
        else:
            bare_gap_lines.append(ln)
    for ln in bare_gap_lines:
        rep.fail("D04", f"the gap line has no 'cause=<token>' from the controlled vocabulary: "
                        f"{ln}")
    if bare_gap_lines:
        rep.check(errors >= 1, "D07",
                  f"{len(bare_gap_lines)} gap line(s) carry no cause, so 'errors' must be at "
                  f"least 1; it is {errors}")
    for g in digest_gaps:
        rep.check(g["cause"] in causes, "D04",
                  f"the gap line for '{g['routine']}' names the cause '{g['cause']}', which is "
                  f"not in the controlled vocabulary {sorted(causes)}")
        rep.check(g["age_h"] >= 0, "D05",
                  f"the gap line for '{g['routine']}' carries a negative age_h")
    status_gaps = status.get("gaps") or []
    rep.check(len(digest_gaps) == len(status_gaps), "D06",
              f"the digest publishes {len(digest_gaps)} gap line(s) but the status file holds "
              f"{len(status_gaps)}")
    for sg in status_gaps:
        if not isinstance(sg, dict):
            continue
        match = [g for g in digest_gaps
                 if g["routine"] == sg.get("routine") and g["label"] == sg.get("label")
                 and g["path"] == sg.get("path")]
        rep.check(len(match) == 1, "D06",
                  f"the status gap '{sg.get('routine')}' / '{sg.get('label')}' / "
                  f"'{sg.get('path')}' has no matching digest gap line")
        for g in match:
            rep.check(g["cause"] == sg.get("cause"), "D06",
                      f"the digest and the status file disagree on the cause for "
                      f"'{sg.get('routine')}': {g['cause']} vs {sg.get('cause')}")

    # skipped_by_design: one line per skipped routine, with its reason, and it
    # must NOT be counted as missing.
    skipped = status.get("skipped_by_design") or []
    skipped_lines = [ln for ln in lines if ln.startswith("skipped:")]
    parsed_skipped = []
    for ln in skipped_lines:
        m = RE_SKIPPED.match(ln)
        if not m:
            rep.fail("D08", f"the skipped line does not match "
                            f"'skipped: <routine> <reason> — <marker>': {ln}")
            continue
        parsed_skipped.append((m.group(1), m.group(2).strip(), m.group(3)))
    for s in skipped:
        if not isinstance(s, dict):
            continue
        name = s.get("routine")
        matches = [p for p in parsed_skipped if p[0] == name]
        rep.check(len(matches) == 1, "D08",
                  f"the status file lists '{name}' as skipped_by_design but the digest has "
                  f"{len(matches)} 'skipped:' line(s) for it")
        for p in matches:
            rep.check(p[1] != "", "D08",
                      f"the skipped line for '{name}' carries no reason")
            marker = s.get("marker")
            if isinstance(marker, str) and marker.strip():
                rep.check(marker in (p[2] or ""), "D08",
                          f"the status file records the skip marker '{marker}' for '{name}' "
                          f"but the digest names '{p[2]}'")
        rep.check(name not in {g.get("routine") for g in digest_gaps
                               if g.get("label") == "MISSING"}, "D08",
                  f"'{name}' is skipped by design but is published as a MISSING gap")
    rep.check(len(parsed_skipped) == len(skipped), "D08",
              f"the digest publishes {len(parsed_skipped)} 'skipped:' line(s) but the status "
              f"file lists {len(skipped)}")

    # roster_gap lines must match the status file exactly.
    rg_status = status.get("roster_gap") or []
    rg_lines = []
    for ln in lines:
        if not ln.startswith("roster_gap:"):
            continue
        m = RE_ROSTER_GAP.match(ln)
        if not m:
            rep.fail("D09", f"the roster_gap line does not match the contract template: {ln}")
            continue
        rg_lines.append((m.group(1), m.group(2)))
    for g in rg_status:
        if not isinstance(g, dict):
            continue
        matches = [p for p in rg_lines if p[0] == g.get("name") and p[1] == str(g.get("task_id"))]
        rep.check(len(matches) == 1, "D09",
                  f"the status file lists the roster gap '{g.get('name')}' (task "
                  f"{g.get('task_id')}) but the digest has {len(matches)} matching line(s)")
    rep.check(len(rg_lines) == len(rg_status), "D09",
              f"the digest publishes {len(rg_lines)} roster_gap line(s) but the status file "
              f"lists {len(rg_status)}")

    # A dead routine (three missed fires in a row) must be surfaced on its own line.
    streak_lines = {}
    for ln in lines:
        if not ln.startswith("streak:"):
            continue
        m = RE_STREAK.match(ln)
        if not m:
            rep.fail("D10", f"the streak line does not match "
                            f"'streak: <routine> <n> consecutive missed fires': {ln}")
            continue
        streak_lines[m.group(1)] = int(m.group(2))
    routines = status.get("routines") or {}
    for name, r in routines.items():
        if not isinstance(r, dict):
            continue
        streak = r.get("streak")
        if isinstance(streak, int) and streak >= 3:
            rep.check(name in streak_lines, "D10",
                      f"routine '{name}' has missed {streak} consecutive fires and must be "
                      f"surfaced on its own 'streak:' line")
            if name in streak_lines:
                rep.check(streak_lines[name] == streak, "D10",
                          f"the digest says '{name}' missed {streak_lines[name]} consecutive "
                          f"fires but the status file says {streak}")



# =====================================================================================
# THE REPLY HYGIENE CHECKS (D11-D15, C22) - the rules that make the format SELF-ENFORCING
# =====================================================================================
# Measured 2026-12-18: a six-gap audit published ~1,200 characters of prose per gap line
# (~7 KB in total), opened with a prose sentence that was not part of the contract, and
# carried the timestamp "07:1x ET" - a shape that reads as a measurement and is not one.
# None of that broke the CONTRACT: every gap carried a cause from the vocabulary and an
# age, and the gate passed. The contract was satisfied and the output was still bad.
#
# These checks close that gap. They are METHOD rules (what the detail must carry and
# how long it may be), so they live in the contract and in the procedure file, which the
# routine fetches at RUN time - they land on the next fire with no prompt change.
#
# The gate enforces a rule only when the FETCHED PROCEDURE teaches it. The procedure
# carries its own PROCEDURE_VERSION; while it is older than the contract's
# requires_procedure_version, these checks are SKIPPED and the skip is PRINTED. A
# check that inspects zero files must say so - and failing an audit for a rule the
# routine was never told is worse than not checking it yet.


def _gap_lines(reply):
    """The gap lines of a reply, parsed into the fields the hygiene checks need."""
    out = []
    for ln in reply.splitlines():
        ln = ln.strip()
        if not ln.startswith("gap:"):
            continue
        m = RE_GAP.match(ln)
        if not m:
            continue
        out.append({"routine": m.group(1), "label": m.group(2), "path": m.group(3),
                    "cause": m.group(4), "age_h": float(m.group(5)),
                    "detail": (m.group(6) or "").strip(), "raw": ln})
    return out


def _procedure_version(text):
    m = re.search(r"^PROCEDURE_VERSION:\s*(\d{4}-\d{2}-\d{2}\.\d+)\s*$", text, re.M)
    return m.group(1) if m else None


def check_reply_hygiene(reply, status, contract, procedure_text, rep):
    """The reply is machine-read, the evidence is short, and a timestamp is measured."""
    hyg = contract.get("reply_hygiene")
    if not isinstance(hyg, dict) or not hyg:
        # The rules live in the CONTRACT. An old contract means they do not exist yet,
        # and an audit cannot be blamed for not following rules it has never been shown.
        # Skip and say so - but never report it as clean.
        rep.check(True, "C22", "")
        print("CONTRACT: reply hygiene checks NOT RUN - the fetched contract carries no "
              "'reply_hygiene' section, so those rules do not exist yet")
        return
    if not procedure_text:
        # A check that inspects zero files must SAY SO. Without the procedure file the
        # gate cannot tell whether the fetched procedure teaches these rules, so the
        # checks are skipped and the skip is printed - not silently reported as clean.
        rep.check(True, "C22", "")
        print("CONTRACT: reply hygiene checks NOT RUN - no procedure file was supplied, so "
              "the gate cannot confirm the fetched procedure teaches them")
        return
    need = hyg.get("requires_procedure_version")
    have = _procedure_version(procedure_text)
    teaches = REPLY_HYGIENE_MARKER in procedure_text
    if not teaches:
        # A procedure that does not teach the rules cannot be held to them. While the
        # procedure is merely OLD, that is a legitimate transient - skip and say so. But a
        # procedure that CLAIMS to be current (version >= required) and still does not
        # teach the rules is a broken deployment, and that must fail loudly.
        if need and have and have < need:
            rep.check(True, "C22", "")
            print("CONTRACT: reply hygiene checks SKIPPED - the fetched procedure is %s and the "
                  "contract requires %s; the routine has not been taught these rules yet"
                  % (have, need))
            return
        rep.fail("C22", "the procedure file carries no %s marker but the contract requires "
                        "the reply hygiene rules (procedure version %r, required %r) - the "
                        "procedure claims to be current and does not teach them"
                 % (REPLY_HYGIENE_MARKER, have, need))
        return
    if need and have and have < need:
        rep.check(True, "C22", "")
        print("CONTRACT: reply hygiene checks SKIPPED - the fetched procedure is %s and the "
              "contract requires %s; the routine has not been taught these rules yet"
              % (have, need))
        return

    detail_max = hyg.get("detail_max_chars")
    status_max = hyg.get("status_detail_max_chars")
    patterns = hyg.get("forbidden_detail_patterns") or []

    # --- C22: the STATUS FILE holds the full account, and it is bounded ----------
    status_gaps = [g for g in (status.get("gaps") or []) if isinstance(g, dict)]
    for g in status_gaps:
        detail = g.get("detail")
        if not isinstance(detail, str) or not detail.strip():
            rep.fail("C22", "the gap for '%s' carries no detail - the status file is the "
                            "audit's own record of what happened, and it is empty"
                            % g.get("routine"))
            continue
        if isinstance(status_max, int) and len(detail) > status_max:
            rep.fail("C22", "the gap detail for '%s' is %d characters, over the %d-character "
                            "bound" % (g.get("routine"), len(detail), status_max))

    # --- D14/D15: the reply is machine-read ---------------------------------------
    lines = [ln.strip() for ln in reply.splitlines() if ln.strip()]
    if hyg.get("no_prose_lines", True):
        for ln in lines:
            if not ln.startswith(REPLY_LINE_KINDS):
                rep.fail("D14", "the reply carries a line that is not one of the contract's "
                                "line templates (%s): %r" % (", ".join(REPLY_LINE_KINDS), ln[:90]))
    if hyg.get("first_line_must_be_summary", True) and lines:
        if not RE_SUMMARY.match(lines[0]):
            rep.fail("D15", "the reply does not start with the audit summary line - it starts "
                            "with %r. The reply is machine-read: the first line is the "
                            "summary, and a prose opener changes every audit's first line"
                            % lines[0][:90])

    digest_gaps = _gap_lines(reply)
    by_key = {}
    for g in status_gaps:
        by_key[(g.get("routine"), g.get("label"), g.get("path"))] = g

    for g in digest_gaps:
        detail = g["detail"]
        # --- D11: the detail is bounded -----------------------------------------
        if isinstance(detail_max, int) and len(detail) > detail_max:
            rep.fail("D11", "the gap line for '%s' carries %d characters of detail, over the "
                            "%d-character bound. The published detail is the EVIDENCE - what "
                            "happened, whether the fire started, how many audits have "
                            "reported it - and the full account lives in the status file"
                            % (g["routine"], len(detail), detail_max))
        # --- D12: no placeholder where a measurement belongs ---------------------
        for p in patterns:
            try:
                rx = re.compile(p.get("pattern", ""))
            except re.error:
                rep.fail("D12", "the contract's forbidden pattern '%s' does not compile"
                                % p.get("id"))
                continue
            sd = (by_key.get((g["routine"], g["label"], g["path"])) or {}).get("detail")
            for where, text in (("the published gap line for '%s'" % g["routine"], detail),
                                ("the status file's detail for '%s'" % g["routine"], sd)):
                if not isinstance(text, str):
                    continue
                m = rx.search(text)
                if m:
                    rep.fail("D12", "%s carries the token %r - %s"
                             % (where, m.group(0), p.get("why", "a placeholder reads as a "
                                                             "measurement and is not one")))
        # --- D13: the published detail is a verbatim excerpt of the record -------
        if hyg.get("detail_must_be_excerpt_of_status", True):
            sg = by_key.get((g["routine"], g["label"], g["path"]))
            if sg is None:
                continue
            sd = sg.get("detail")
            if not isinstance(sd, str):
                continue
            if not detail:
                # The prompt allows omitting the detail "only when there is nothing to
                # add". So an empty published detail is a failure exactly when the
                # RECORD has something the operator is not being shown.
                if sd.strip():
                    rep.fail("D13", "the gap line for '%s' carries no detail, but the status "
                                    "file's detail for the same gap does - the record holds "
                                    "evidence the published line is not showing"
                                    % g["routine"])
            elif detail not in sd:
                rep.fail("D13", "the published detail for '%s' is not a verbatim excerpt of the "
                                "status file's detail for the same gap - the operator reads "
                                "the digest and the archive holds the account, so the digest "
                                "must not paraphrase the record"
                                % g["routine"])


def check_roster(tasks_path, ground_truth, status, reply, rep):
    """Re-run the roster check and prove every live-but-unrostered routine was named."""
    sys.path.insert(0, HERE)
    try:
        import auditor_roster_check as arc
    except Exception as exc:                                  # noqa: BLE001
        rep.fail("R01", f"could not import auditor_roster_check: {exc}")
        return
    try:
        tasks = arc.load_tasks(tasks_path)
        gt = arc.load_ground_truth(ground_truth)
    except Exception as exc:                                  # noqa: BLE001
        rep.fail("R01", f"roster check could not run: {exc}")
        return
    report = arc.check(tasks, gt)
    live = {g["name"]: g for g in report["roster_gap"]}

    status_rg = {g.get("name") for g in (status.get("roster_gap") or []) if isinstance(g, dict)}
    rep.check(status_rg == set(live), "R01",
              f"the live-but-unrostered set is {sorted(live)} but the status file names "
              f"{sorted(status_rg)}")
    if reply:
        named = set()
        for ln in reply.splitlines():
            m = RE_ROSTER_GAP.match(ln.strip())
            if m:
                named.add(m.group(1))
        for name in live:
            rep.check(name in named, "R02",
                      f"'{name}' is live but not in the ground truth and the digest does not "
                      f"say so")
        rep.check(named == set(live), "R02",
                  f"the digest names the roster gaps {sorted(named)} but the live set is "
                  f"{sorted(live)}")


def check_prompt_parity(prompt_path, contract, rep):
    """The deployed prompt must still speak the contract's reply dialect."""
    try:
        with open(prompt_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        rep.fail("P03", f"could not read the prompt: {exc}")
        return
    templates = dict(contract["digest"])
    templates.pop("line_cap", None)
    templates.pop("_line_cap_note", None)
    templates.pop("_parity_note", None)
    for key, tpl in templates.items():
        if key == "push_alternates":
            for alt in tpl:
                rep.check(alt in text, "P03",
                          f"the prompt no longer carries the reply template '{alt}'")
            continue
        rep.check(tpl in text, "P03",
                  f"the prompt no longer carries the reply template '{tpl}'")


def check_procedure_parity(procedure_path, contract, rep):
    """The procedure file's inline fallback copy must agree with the contract file."""
    try:
        with open(procedure_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        rep.fail("P01", f"could not read the procedure file: {exc}")
        return
    marker = re.search(r"^AUDITOR_PROCEDURE_V\d+\s*$", text, re.M)
    rep.check(marker is not None, "P01",
              "the procedure file carries no 'AUDITOR_PROCEDURE_V<n>' marker on its own line - "
              "the fetch ladder would reject it and the routine could not run")
    for cid, marker, key in (("P01", "AUDITOR-CONTRACT-CAUSES", "causes"),
                             ("P02", "AUDITOR-CONTRACT-STATES", "state_vocabulary")):
        m = re.search(r"<!--\s*" + marker + r"\s*\n(.*?)\n-->", text, re.S)
        if not rep.check(m is not None, cid,
                         f"the procedure carries no '<!-- {marker} ... -->' block - the inline "
                         f"fallback copy of the contract is gone"):
            continue
        inline = m.group(1).split()
        expected = list(contract[key])
        rep.check(inline == expected, cid,
                  f"the procedure's inline {key} {inline} does not match the contract file "
                  f"{expected}")



def check_procedure_hygiene_parity(procedure_path, contract, rep):
    """The procedure carries an INLINE COPY of the hygiene rules, like it does of the
    cause vocabulary and the state list. The copy is what the routine reads when the
    contract fetch fails, so the two must not drift: a procedure that teaches 480
    characters while the contract enforces 800 is a contract the routine cannot satisfy
    without being told why it failed.
    """
    try:
        with open(procedure_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        rep.fail("P05", f"could not read the procedure: {exc}")
        return
    hyg = contract.get("reply_hygiene")
    if not isinstance(hyg, dict) or not hyg:
        return                       # an old contract has no hygiene rules to mirror
    m = re.search(r"<!--\s*AUDITOR-CONTRACT-HYGIENE\s*\n(.*?)\n-->", text, re.S)
    if not rep.check(m is not None, "P05",
                     "the procedure carries no '<!-- AUDITOR-CONTRACT-HYGIENE ... -->' block - "
                     "the inline copy of the reply hygiene rules is gone, and the procedure is "
                     "what the routine reads when the contract fetch fails"):
        return
    inline = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        k, v = line.split("=", 1)
        inline[k.strip()] = v.strip()
    expected = {
        "detail_max_chars": str(hyg.get("detail_max_chars")),
        "status_detail_max_chars": str(hyg.get("status_detail_max_chars")),
        "forbidden_detail_patterns": " ".join(
            p.get("id", "") for p in (hyg.get("forbidden_detail_patterns") or [])),
        "detail_must_be_excerpt_of_status": str(
            hyg.get("detail_must_be_excerpt_of_status")).lower(),
        "no_prose_lines": str(hyg.get("no_prose_lines")).lower(),
        "first_line_must_be_summary": str(hyg.get("first_line_must_be_summary")).lower(),
    }
    for k, v in expected.items():
        rep.check(inline.get(k) == v, "P05",
                  "the procedure's inline reply-hygiene copy says %s=%r but the contract says %r"
                  % (k, inline.get(k), v))


def check_gap_lifecycle(metrics_path, status, contract, rep):
    """A gap that names an artifact which is ALREADY there is not a true statement.

    The engine measures the tree ONCE and the status file is written from that same
    measurement, so the two cannot disagree because of a race - and if they do, one
    of them is wrong. This is the check that ends a gap that would otherwise be
    carried forward for ever: cron #13's `macro-calendar/2026-11-11-midweek.md` was
    carried across five audits (age 17 h -> 113 h) because nothing ever asked whether
    the path had appeared.

    A MISSING gap must name a path the engine measured as ABSENT. A `reconstructed`
    gap must name a path the engine measured as PRESENT - the claim is that the
    artifact exists and was rebuilt after the fact.
    """
    try:
        with open(metrics_path, encoding="utf-8") as fh:
            metrics = json.load(fh)
    except (OSError, ValueError) as exc:
        rep.fail("C20", f"could not read the metrics file: {exc}")
        return
    presence = metrics.get("path_presence") or {}
    if not presence:
        return                       # nothing was measured - there is no claim to check
    for g in status.get("gaps") or []:
        if not isinstance(g, dict):
            continue
        label = g.get("label")
        path = g.get("path") or ""
        if not path or path not in presence:
            continue                   # a path the engine never measured
        present = bool(presence[path])
        if label == "MISSING" and present:
            rep.fail("C20", f"the status publishes a MISSING gap for {path}, but the engine "
                            f"measured that path as PRESENT on origin/main - the gap should "
                            f"have been retired (a reconstruction, or a delivery)")
        if label == "reconstructed" and not present:
            rep.fail("C21", f"the status publishes a reconstructed gap for {path}, but the "
                            f"engine measured that path as ABSENT on origin/main - the claim "
                            f"is not supported")


def _gap_shape(contract):
    """The contract's gap template as a regex - the placeholders become matchers."""
    tpl = (contract.get("digest") or {}).get("gap") or ""
    if not tpl:
        return None
    out = []
    for part in re.split(r"(<[^>]+>)", tpl):
        if part.startswith("<") and part.endswith(">"):
            if part == "<n>":
                out.append(r"([0-9]+(?:\.[0-9]+)?)")
            elif part == "<detail>":
                out.append(r"(.*)")
            else:
                out.append(r"(\S+)")
        else:
            out.append(re.escape(part))
    return re.compile("^" + "".join(out) + r"$")


def check_procedure_gap_templates(procedure_path, contract, rep):
    """Every gap template the procedure prints must be in the contract's exact form.

    Two templates were published in a form the gate rejects - `ROSTER_DESYNC`
    instead of `roster_desync`, and no `cause=`/`age_h=` at all - while the
    procedure said "publish each line VERBATIM". Following the procedure verbatim
    failed the gate, which is how a procedure and its own gate came to disagree.
    """
    try:
        with open(procedure_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        rep.fail("P04", f"could not read the procedure file: {exc}")
        return
    shape = _gap_shape(contract)
    if shape is None:
        return
    labels = set(contract.get("gap_labels") or [])
    causes = set(contract.get("causes") or [])
    label_causes = contract.get("label_causes") or {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("gap:"):
            continue
        m = shape.match(line)
        if not m:
            rep.fail("P04", f"the procedure prints a gap template that is not in the contract's "
                            f"form: '{line[:110]}'")
            continue
        label, cause = m.group(2), m.group(4)
        if label.startswith("<"):
            continue                   # a placeholder - only the shape can be checked
        if label not in labels:
            rep.fail("P04", f"the procedure's gap template uses the label '{label}', which is "
                            f"not in the contract's gap_labels")
        elif cause not in causes:
            rep.fail("P04", f"the procedure's gap template uses the cause '{cause}', which is "
                            f"not in the contract's causes")
        elif cause not in (label_causes.get(label) or []):
            rep.fail("P04", f"the procedure's gap template pairs '{label}' with '{cause}', which "
                            f"the contract does not allow")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", required=True, help="the produced _audit/status.json")
    ap.add_argument("--reply", help="the published digest text")
    ap.add_argument("--tasks", help="saved cron_read view=list JSON")
    ap.add_argument("--ground-truth", default=DEFAULT_GROUND_TRUTH)
    ap.add_argument("--contract", default=DEFAULT_CONTRACT)
    ap.add_argument("--prompt", help="the deployed prompt, for the reply-template parity check")
    ap.add_argument("--procedure", help="the procedure file the prompt fetches, for the "
                                        "inline-contract parity check")
    ap.add_argument("--metrics", help="the measurements the engine wrote (_audit/metrics.json), "
                                      "for the gap-lifecycle check")
    args = ap.parse_args()

    for p in (args.status, args.contract, args.ground_truth):
        if not os.path.exists(p):
            print(f"ERROR: no such file: {p}", file=sys.stderr)
            return 2
    if args.reply and not os.path.exists(args.reply):
        print(f"ERROR: no such file: {args.reply}", file=sys.stderr)
        return 2
    if args.tasks and not os.path.exists(args.tasks):
        print(f"ERROR: no such file: {args.tasks}", file=sys.stderr)
        return 2

    try:
        contract = load_contract(args.contract)
        status = _read_json(args.status)
    except Exception as exc:                                  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    rep = Report()
    check_status(status, contract, rep)

    procedure_text = ""
    if args.procedure:
        try:
            with open(args.procedure, encoding="utf-8") as fh:
                procedure_text = fh.read()
        except OSError:
            procedure_text = ""

    if args.reply:
        with open(args.reply, encoding="utf-8") as fh:
            reply = fh.read()
        check_reply(reply, status, contract, rep)
        check_reply_hygiene(reply, status, contract, procedure_text, rep)
        if args.tasks:
            check_roster(args.tasks, args.ground_truth, status, reply, rep)
    elif args.tasks:
        check_roster(args.tasks, args.ground_truth, status, "", rep)

    if args.prompt:
        check_prompt_parity(args.prompt, contract, rep)
    if args.procedure:
        check_procedure_parity(args.procedure, contract, rep)
        check_procedure_gap_templates(args.procedure, contract, rep)
        check_procedure_hygiene_parity(args.procedure, contract, rep)
    if args.metrics and os.path.exists(args.metrics):
        check_gap_lifecycle(args.metrics, status, contract, rep)
    # A MISSING metrics file means the engine did not run - the audit already says so
    # once (`errors: 1`, STEP 4z) and the agent falls back to the hand-rolled loops.
    # The gate does not pile a second failure on it: the lifecycle checks are skipped
    # because there is no measurement to check the claims against.

    if rep.failures:
        for f in rep.failures:
            print(f)
        print(f"CONTRACT: {len(rep.failures)} violation(s) across {rep.checks} checks")
        return 1
    print(f"CONTRACT: ok ({rep.checks} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
