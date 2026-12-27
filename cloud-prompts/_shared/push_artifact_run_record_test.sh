#!/bin/sh
# push_artifact_run_record_test.sh - OFFLINE end-to-end tests for push_artifact.sh's RUN RECORD.
#
# WHY THIS EXISTS
# ---------------
# The run record is the fleet's only in-repo account of WHEN a slot delivered and HOW
# (on time or late, which status the artifact claimed). A record that is silently not
# written, lands in a second commit, or misreads the artifact's scan line would make the
# reliability views lie. These cases drive the real script against a local bare repo
# (REMOTE_URL) and assert on what actually landed on `main`.
#
#   1. a delivery commits the artifact AND its record in ONE commit;
#   2. the record carries window_check.sh's state (stall, run_status, early close);
#   3. the scan line and the front matter are read, and a contradiction between them is
#      flagged (status_consistent=false) rather than resolved;
#   4. a re-push keeps first_pushed_at_et and counts pushes;
#   5. a state file from ANOTHER routine is not misattributed;
#   6. PUSH_RUN_RECORD=0 disables the record and the push still lands.
#
# USAGE:  sh push_artifact_run_record_test.sh        EXIT: 0 = all passed, 1 = a failure.
set -u

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PA="$HERE/push_artifact.sh"
TMP=$(mktemp -d 2>/dev/null || echo /tmp/pa_rr_test.$$)
mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$1"; [ $# -gt 1 ] && printf '       %s\n' "$2"; }

# --- a local "GitHub": a bare repo with one commit on main ------------------------
export HOME="$TMP/home"; mkdir -p "$HOME"
git init -q --bare "$TMP/origin.git"
git -C "$TMP/origin.git" symbolic-ref HEAD refs/heads/main
git init -q "$TMP/seed"
git -C "$TMP/seed" config user.email t@t; git -C "$TMP/seed" config user.name t
echo seed > "$TMP/seed/README.md"
git -C "$TMP/seed" add README.md; git -C "$TMP/seed" commit -q -m seed
git -C "$TMP/seed" push -q "$TMP/origin.git" HEAD:refs/heads/main

export GITHUB_TOKEN=dummy-not-a-token
export _PUSH_ARTIFACT_HEALED=1          # never self-heal from the network in a test
export REMOTE_URL="$TMP/origin.git"
export GIT_SSL_CAINFO="$TMP/none.crt"
export REPO_DIR="$TMP/ws"
export WINDOW_CHECK_STATE_FILE="$TMP/ws/.window_check.env"
mkdir -p "$REPO_DIR"

show() { git -C "$TMP/seed" fetch -q "$TMP/origin.git" main 2>/dev/null; git -C "$TMP/seed" show "FETCH_HEAD:$1" 2>/dev/null; }
files_in_tip() { git -C "$TMP/seed" fetch -q "$TMP/origin.git" main 2>/dev/null; git -C "$TMP/seed" show --name-only --format= FETCH_HEAD; }

write_artifact() { # $1 = scan line, $2 = front-matter status, $3 = degraded_sources
  mkdir -p "$REPO_DIR/us-stocks-in-play"
  cat > "$REPO_DIR/us-stocks-in-play/2026-12-23-open.md" <<EOF
---
status: $2
degraded_sources: $3
---
# US stocks in play - 2026-12-23 (open)

$1

body $(date +%s%N 2>/dev/null || date +%s)
EOF
}
write_state() { # $1 = NN, $2 = stall, $3 = run_status
  _ms=$(( $(date +%s) * 1000 - $2 * 60000 ))
  cat > "$WINDOW_CHECK_STATE_FILE" <<EOF
WC_VERSION=3
WC_NAME=us_stocks_in_play_open
WC_NN=$1
WC_FIRE_DATE=2026-12-23
WC_FIRE_HM=0950
WC_SCHED_MS=$_ms
WC_STALL_MIN=$2
WC_RUN_STATUS=$3
WC_SESSION_CLOSE=1600
WC_EARLY_CLOSE=no
WC_REPLAY=no
EOF
}
push() {
  ( cd "$REPO_DIR" && sh "$PA" --out us-stocks-in-play --add us-stocks-in-play/2026-12-23-open.md --nn 17 --src-dir "$REPO_DIR/us-stocks-in-play" ) > "$TMP/push.out" 2>&1
}
REC=runs/2026-12/2026-12-23__17__us-stocks-in-play-open.json
field() { show "$REC" | sed -n "s/.*\"$1\": *\(.*\),\{0,1\}\$/\1/p" | sed 's/,$//' | head -1; }

echo "push_artifact.sh run-record tests"
echo

echo "[1] one commit carries the artifact and its record"
write_artifact '**DEGRADED 2 · TSLA · Nasdaq tape unreachable**' degraded 2
write_state 17 46 late
push; RC=$?
[ "$RC" -eq 0 ] && ok "the push exits 0" || bad "the push exits 0" "rc=$RC: $(tr '\n' '/' < "$TMP/push.out")"
TIP=$(files_in_tip)
printf '%s\n' "$TIP" | grep -qx "us-stocks-in-play/2026-12-23-open.md" && printf '%s\n' "$TIP" | grep -qx "$REC" \
  && ok "the tip commit holds BOTH the artifact and $REC" \
  || bad "the tip commit holds both files" "$(printf '%s' "$TIP" | tr '\n' ' ')"
grep -q "^run-record: $REC" "$TMP/push.out" && ok "the push reports the record on one line" \
  || bad "the push reports the record" "$(tr '\n' '/' < "$TMP/push.out")"

echo
echo "[2] the record carries the window check's state and the artifact's own account"
[ "$(field run_status)" = '"late"' ] && ok "run_status is late" || bad "run_status is late" "got $(field run_status)"
[ "$(field stall_min)" = "46" ] && ok "stall_min is 46" || bad "stall_min is 46" "got $(field stall_min)"
_lag=$(field delivery_lag_min)
case "$_lag" in 46|47) ok "delivery_lag_min is measured from the scheduled instant ($_lag)" ;;
  *) bad "delivery_lag_min is measured from the scheduled instant" "got $_lag" ;; esac
[ "$(field scan_state)" = '"degraded"' ] && [ "$(field scan_degraded)" = "2" ] \
  && ok "the scan line is read (degraded, 2)" || bad "the scan line is read" "$(field scan_state) $(field scan_degraded)"
[ "$(field status_consistent)" = "true" ] && ok "a consistent artifact is consistent" \
  || bad "a consistent artifact is consistent" "got $(field status_consistent)"
[ "$(field early_close)" = "false" ] && ok "early_close is false on a 16:00 session" \
  || bad "early_close is false" "got $(field early_close)"
show "$REC" | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null \
  || show "$REC" | python -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null \
  && ok "the record is valid JSON" || bad "the record is valid JSON" "$(show "$REC" | tr '\n' ' ')"

echo
echo "[3] a re-push keeps the first delivery time and flags a contradiction"
FIRST=$(field first_pushed_at_et)
sleep 1
write_artifact '**DEGRADED 2 · TSLA · Nasdaq tape unreachable**' ok 1
write_state 17 50 late
push
[ "$(field first_pushed_at_et)" = "$FIRST" ] && ok "first_pushed_at_et survives the re-push" \
  || bad "first_pushed_at_et survives the re-push" "was $FIRST, now $(field first_pushed_at_et)"
[ "$(field pushes)" = "2" ] && ok "pushes counts 2" || bad "pushes counts 2" "got $(field pushes)"
[ "$(field status_consistent)" = "false" ] && ok "DEGRADED 2 over status: ok / degraded_sources: 1 is flagged" \
  || bad "the contradiction is flagged" "got $(field status_consistent)"

echo
echo "[4] another routine's state file is not misattributed"
write_artifact '**OK · none · quiet tape**' ok 0
write_state 04 300 late
push
[ "$(field stall_min)" = "null" ] && [ "$(field window_check)" = "null" ] \
  && ok "a #04 state file is ignored by a #17 push" || bad "a foreign state file is ignored" "stall=$(field stall_min) wc=$(field window_check)"

echo
echo "[5] PUSH_RUN_RECORD=0 disables the record; the push still lands"
rm -rf "$TMP/origin.git"; git init -q --bare "$TMP/origin.git"; git -C "$TMP/origin.git" symbolic-ref HEAD refs/heads/main
git -C "$TMP/seed" push -q -f "$TMP/origin.git" "$(git -C "$TMP/seed" rev-list --max-parents=0 HEAD | tail -1):refs/heads/main"
rm -rf "$REPO_DIR"; mkdir -p "$REPO_DIR"
write_artifact '**OK · none · quiet tape**' ok 0
write_state 17 0 on_time
PUSH_RUN_RECORD=0 push; RC=$?
[ "$RC" -eq 0 ] && show us-stocks-in-play/2026-12-23-open.md >/dev/null && ! show "$REC" >/dev/null \
  && ok "the artifact lands and no record is written" \
  || bad "PUSH_RUN_RECORD=0" "rc=$RC; $(tr '\n' '/' < "$TMP/push.out")"

echo
printf '%s\n' "----------------------------------------"
printf 'passed: %s   failed: %s\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ] || exit 1
exit 0
