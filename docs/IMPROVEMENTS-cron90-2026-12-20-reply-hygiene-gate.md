# IMPROVEMENTS - 2026-12-20 - the auditor's reply is now SELF-ENFORCING

**Date:** 2026-12-20 (Sunday)
**Scope:** cron #90 (delivery-auditor) - the contract, the gate, the procedure, the tests.
**Why this document exists:** the 2026-12-18 audit satisfied the contract and was still bad
output. Every gap carried a valid cause and a valid age, so the gate passed it, and the
operator received ~7 KB of prose with a prose opener and an unmeasured timestamp in it.

---

## 1. The defect class

The contract was satisfiable by a reply nobody wanted to read. Three things went wrong, and
none of them broke a rule:

| # | What the 2026-12-18 reply did | What the contract said |
|---|---|---|
| 1 | opened with a prose sentence ("Audit complete. Six gaps, all with evidence-backed causes...") | nothing - the reply's line templates were listed, but a prose line was not forbidden |
| 2 | carried ~1,200 characters of detail per gap line (~7 KB in total) | nothing - the detail's length was unbounded |
| 3 | carried the timestamp "07:1x ET" and "07:2x ET" | nothing - a timestamp-shaped token was indistinguishable from a measurement |

And the defect COMPOUNDED: the published audit/status file carried "07:0x" in six gap
details, and every later audit that copied those details forward inherited the same
unmeasured token (measured 2026-12-20 against the audit/status branch).

**The general form:** a contract that checks the SHAPE of a claim but never the SIZE of the
text carrying it, and never the FRESHNESS of a measurement inside it, will happily pass a
reply that is unreadable and partly fictional.

## 2. What changed

**The contract** (tools/auditor-contract.json, contract_version v3 -> v4) gains a
reply_hygiene section:

- detail_max_chars: 480 - the ceiling on a published gap line's detail;
- status_detail_max_chars: 4000 - the ceiling on the status file's detail;
- forbidden_detail_patterns - placeholder_clock and placeholder_date, the two shapes a
  half-typed timestamp takes. A real time (07:23) and a real UTC stamp
  (2026-12-18T07:23:45Z) do not match;
- detail_must_be_excerpt_of_status: true - the published detail must appear
  character-for-character inside the status file's detail for the same gap;
- no_prose_lines / first_line_must_be_summary - every non-blank line of the reply is one of
  the contract's line templates, and the first one is the summary;
- requires_procedure_version - the version of the procedure that teaches these rules.

status_schema.gap_fields gains "detail" (schema v2 -> v3): every gap now carries the full
account in the audit's own record, and the published line quotes an excerpt of it. The record
is never the shorter of the two.

**The gate** (tools/check_auditor_contract.py, CHECKER_VERSION -> auditor-contract-2026-12-20.1)
adds D11-D15 and C22:

- D11 the published detail is over the bound;
- D12 a placeholder timestamp appears in the published detail OR in the status file's
  detail (the archive is what a later audit carries forward);
- D13 the published detail is not a verbatim excerpt of the record - or is empty while the
  record is not;
- D14 the reply carries a line that is not one of the contract's templates (the prose
  opener, the sign-off);
- D15 the reply does not start with the summary line;
- C22 a status gap carries no detail, or one over the bound.

**The procedure** (cloud-prompts/_shared/auditor-procedure.md, PROCEDURE_VERSION ->
2026-12-20.1) gains the AUDITOR-REPLY-HYGIENE-V1 marker and teaches the method: write the
status file's full account FIRST, then quote the sentence or two that carries the evidence;
take the clock from "TZ=America/New_York date +%H:%M" when you measure, never from memory; a
carried-forward gap is RE-MEASURED, not copied. STEP 6's schema example and the inline
contract copy follow.

**The prompt is unchanged, byte for byte.** The prompt owns the REPLY FORMAT and the
procedure owns the METHOD. D14/D15 enforce a rule the prompt already states ("No preamble",
"It MUST be: the listed line templates") - this is the old format finally being checked, not
a new one. The procedure is fetched at RUN time, so the change lands on the next 07:00 ET
fire with no cron_update and no prompt drift.

## 3. The skip paths, and why they are not failures

The hygiene rules are METHOD rules, so the gate enforces them only when the fetched procedure
teaches them. Two skip paths, both LOUD (printed on stdout, never a silent clean):

- the fetched CONTRACT predates reply_hygiene -> the rules do not exist yet; skip;
- the fetched PROCEDURE predates requires_procedure_version -> the routine has not been
  taught the rules yet; skip.

A procedure that CLAIMS to be current (version >= required) but carries no
AUDITOR-REPLY-HYGIENE-V1 marker is a broken deployment and FAILS. And the inline copy of the
rules in the procedure is checked against the contract file (P05), so the two cannot drift: a
procedure that teaches 480 characters while the contract enforces 800 is a contract the
routine cannot satisfy without being told why it failed.

## 4. The tests

tools/test_auditor_contract.py goes from 47 to 65 checks. Every new check is proven able to
FAIL (D11, D12 published, D12 in the status file, D12 a placeholder date, D13, D14 opener,
D14 trailer, D15, C22 missing detail, C22 blank detail, P05 drifted, P05 missing), and the
skip paths are proven to SKIP rather than fail. Two positive tests matter as much: a
correctly-shaped audit (a short excerpt of the record) passes, and a MEASURED timestamp in
the evidence is not a placeholder.

The fleet-wide ladder auditor still passes: 22 fetch sites, every gate fetched over the
ladder and demanded by its marker.

## 5. Measured against the real 2026-12-18 output

The published audit/status file for 2026-12-18 was replayed through the new gate:

    FAIL D11 the gap line for '19-earnings-reminder-daily' carries 860 characters of detail,
              over the 480-character bound.
    FAIL D12 the published gap line for '19-earnings-reminder-daily' carries the token '07:0x' -
              a clock-shaped token with a placeholder character where a digit belongs ...
    FAIL D12 the status file's detail for '19-earnings-reminder-daily' carries the token '07:0x' ...
    ... (19 violations across 427 checks)

Every defect the 2026-12-18 reply actually had is caught, and the gate names it.
