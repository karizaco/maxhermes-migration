#!/usr/bin/env python3
"""
test_in_play_contract_v6.py — the v6 contract rules for cron #17's board.

WHAT THIS GUARDS
----------------
The 2026-12-02 pre-close board published the session's VOLUME as if it were settled. It
was not: Yahoo's daily bar read at ~16:02 ET is a floor (median 0.964 of the settled
volume, p10 0.796) and **72 of 772 published names changed tier** on the settled
numbers. A board that asserts a settled volume it cannot support is a contract failure,
not a style preference, so from v6 the checker enforces it.

These are FAULT INJECTIONS: each one takes a board that SHOULD pass and breaks it in
one specific way, and asserts that the checker catches it. A check that only speaks on
its failure path is indistinguishable from a check that never ran, so each case also
asserts the POSITIVE path.

USAGE
    python3 test_in_play_contract_v6.py
"""
import csv
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKER = os.path.join(HERE, "check_in_play_artifact.py")

# the published 2026-12-02 board + its candidates CSV, if they are on disk
BOARD = "/workspace/us-stocks-in-play/2026-12-02.md"
CSVF = "/workspace/us-stocks-in-play/2026-12-02-candidates.csv"

FAILURES = []
CHECKS = 0


def check(label, got, want):
    global CHECKS
    CHECKS += 1
    if got != want:
        FAILURES.append(label)
        print("  FAIL %s: got %r want %r" % (label, got, want))
    else:
        print("  ok   %s" % label)


def run_checker(md_text, rows, tmp):
    p = os.path.join(tmp, "b.md")
    c = os.path.join(tmp, "b.csv")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(md_text)
    cols = list(rows[0].keys())
    with open(c, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    proc = subprocess.run([sys.executable, CHECKER, "--md", p, "--csv", c,
                           "--slot", "preclose"], capture_output=True, text=True)
    fails = [l.strip() for l in proc.stdout.split(chr(10)) if l.strip().startswith("- ")]
    return proc.returncode, fails


def v6_rows(rows, at_gate=0):
    out = []
    for i, r in enumerate(rows):
        d = dict(r)
        d["tier_gate_status"] = "AT_GATE" if i < at_gate else "OVER"
        out.append(d)
    return out


def main():
    if not (os.path.exists(BOARD) and os.path.exists(CSVF)):
        print("SKIP: the 2026-12-02 board is not on disk "
              "(run the preclose slot first, or test against a live board)")
        return 0

    md = open(BOARD, encoding="utf-8").read()
    rows = list(csv.DictReader(open(CSVF, encoding="utf-8")))
    tmp = tempfile.mkdtemp()

    print("test_in_play_contract_v6")

    # 1. the PUBLISHED v5 board is grandfathered: it carries no floor label and no
    #    tier_gate_status column, and it must still pass.
    rc, fails = run_checker(md, rows, tmp)
    check("the published v5 board is grandfathered (rc 0)", rc, 0)
    check("the published v5 board raises no failure", fails, [])

    v6 = md.replace("in-play-artifact-v5", "in-play-artifact-v6")

    # 2. a v6 board that does NOT label the volume as unsettled FAILS
    rc, fails = run_checker(v6, v6_rows(rows), tmp)
    check("a v6 board without the floor label fails", rc, 1)
    check("the failure names the floor label",
          bool([f for f in fails if "floor" in f.lower()]), True)

    # 3. a v6 board that DOES label it PASSES
    labelled = v6.replace(
        "This is the SETTLED 2026-12-02 regular session.",
        "This is the SETTLED 2026-12-02 regular session. The session VOLUME is a FLOOR: "
        "it is the 16:02 ET bar.")
    rc, fails = run_checker(labelled, v6_rows(rows), tmp)
    check("a v6 board with the floor label passes", rc, 0)
    check("the labelled v6 board raises no failure", fails, [])

    # 4. AT-GATE names in the CSV but not named in the board FAILS
    rc, fails = run_checker(labelled, v6_rows(rows, at_gate=5), tmp)
    check("a v6 board with unnamed AT-GATE names fails", rc, 1)
    check("the failure names AT-GATE",
          bool([f for f in fails if "AT-GATE" in f]), True)

    # 5. naming them PASSES
    named = labelled.replace("## Tier A ",
                             "Five names sit AT-GATE." + chr(10) + chr(10) + "## Tier A ", 1)
    rc, fails = run_checker(named, v6_rows(rows, at_gate=5), tmp)
    check("a v6 board that names its AT-GATE names passes", rc, 0)
    check("the named v6 board raises no failure", fails, [])

    print("")
    if FAILURES:
        print("%d of %d CHECKS FAILED" % (len(FAILURES), CHECKS))
        for f in FAILURES:
            print("  - %s" % f)
        return 1
    print("all %d checks passed" % CHECKS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
