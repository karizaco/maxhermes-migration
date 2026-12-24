#!/usr/bin/env python3
"""render_gap_path.py - build the '## US gap path' section for cron #15b.

WHAT IT PUBLISHES
    For every US name the 08:00 ET scan covered: the pre-market move the board
    published, the open, the session marks, how much of the OPENING move is
    still standing at the read, and how much of the PRE-MARKET move was already
    gone before the bell. The give-back is a DESCRIPTOR - no name is dropped or
    re-ranked for it.

THE COUNTS ARE SCOPED, AND THE SCOPE IS STATED
    A name whose opening move was inside the 2% noise band has no gap to give
    back: its give-back cell is the helper's arithmetic, not a fade (measured
    2026-12-22: 16 of 123 names read "over 25% given back", but 9 of those 16
    opened inside the band - the fleet convention counts 7 of the 91 names that
    opened with a REAL gap). Both numbers are published, each with its scope.

THE READ IS MID-SESSION
    The US cash session is open at 12:15 ET, so the last point is a snapshot,
    never a settle, and the bell has not been read.

USAGE
    python3 render_gap_path.py --artifact earnings/<date>-reactions-settled.md \
        --morning earnings/<date>-reactions.md --raw gap_path_raw.json
"""
import argparse, datetime, json, re

SECS = ("US — Headline table", "US — QUIET one-liners")


def _section(text, name):
    m = re.search(r"^## " + re.escape(name) + r"[^\n]*\n(.*?)(?=^## )", text, re.M | re.S)
    return m.group(1) if m else ""


def _rows(body):
    lines = [l.strip() for l in body.splitlines() if l.strip().startswith("|")]
    if not lines:
        return []
    hdr = [c.strip() for c in re.split(r"(?<!\\)\|", lines[0])]
    if hdr and hdr[0] == "":
        hdr = hdr[1:]
    out = []
    for l in lines[2:]:
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", l)]
        if cells and cells[0] == "":
            cells = cells[1:]
        if len(cells) < 3 or cells[0] in ("Ticker", "—", "-"):
            continue
        if set(cells[0]) <= set("-: "):
            continue
        out.append(dict(zip(hdr, cells)))
    return out


def _num(v):
    if v is None:
        return None
    v = str(v).replace("%", "").replace("+", "").strip()
    try:
        return float(v)
    except ValueError:
        return None


def pct(v, dec=2):
    return "—" if v is None else f"{v:+.{dec}f}"


def gb(v):
    return "—" if v is None else f"{v:.1f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--morning", required=True)
    ap.add_argument("--raw", required=True)
    ap.add_argument("--mode", choices=("path", "bell"), default="path",
                    help="path = the 12:15 ET mid-session read; bell = the 16:00 ET "
                         "settled close (the last bar at or before 16:00)")
    args = ap.parse_args()
    bell_mode = (args.mode == "bell")

    raw = json.load(open(args.raw, encoding="utf-8"))
    rows = {r["ticker"]: r for r in raw["rows"]}
    band = raw.get("noise_band", 2.0)

    mtext = open(args.morning, encoding="utf-8").read()
    pm, order = {}, []
    for sec in SECS:
        for r in _rows(_section(mtext, sec)):
            t = r.get("Ticker")
            if not t or t == "—":
                continue
            if t not in pm:
                order.append(t)
                pm[t] = _num(r.get("Pre-mkt %"))

    measured = [t for t in order if t in rows and not rows[t].get("error")]
    missing = [t for t in order if t not in rows or rows[t].get("error")]
    measured.sort(key=lambda t: -(abs(pm[t]) if pm[t] is not None else -1))

    real_gap = [t for t in measured if rows[t].get("open_0930") is not None
                and abs(rows[t]["open_0930"]) >= band]
    in_band = [t for t in measured if t not in real_gap]

    gt25 = sum(1 for t in real_gap if (rows[t].get("give_back") or 0) > 25)
    gt50 = sum(1 for t in real_gap if (rows[t].get("give_back") or 0) > 50)
    rev = sum(1 for t in real_gap if rows[t].get("verdict") == "reverse")
    all_gt25 = sum(1 for t in measured if (rows[t].get("give_back") or 0) > 25)
    gbs = sorted(rows[t]["give_back"] for t in measured if rows[t].get("give_back") is not None)
    med = gbs[len(gbs) // 2] if gbs else None
    mx = gbs[-1] if gbs else None
    pm_gone = sum(1 for t in measured if (rows[t].get("pm_to_open_given_back") or 0) > 25)

    read = datetime.datetime.fromisoformat(raw["read_et"])
    read_str = read.strftime("%Y-%m-%d %H:%M") + " ET"

    L = []
    A = L.append
    A("## US gap path")
    A("")
    if bell_mode:
        A(f"- Read at {read_str} from 5-minute bars (Yahoo chart API). The 16:00 bell HAS")
        A("  been read: the last point is the SETTLED session close (the last 5-minute bar")
        A("  at or before 16:00 ET), so the give-back below is the SETTLED OUTCOME - how much")
        A("  of the opening move survived the session - and not a mid-session snapshot.")
    else:
        A(f"- Read at {read_str} from 5-minute bars (Yahoo chart API). The US cash session is")
        A("  OPEN at 12:15 ET, so this is a PATH - measured points along the session - and")
        A("  never a close. The 16:00 bell has NOT been read: the 'Now %' column is a")
        A("  MID-SESSION SNAPSHOT (the last 5-minute bar at or before the read), and the")
        A("  path must be recomputed at the bell before it is read as the settled outcome.")
    A(f"- {len(measured)} of {len(order)} US names from the 08:00 ET scan are measured here,")
    A("  in the scan's own order. 'Pre-mkt % @08:00' is the move the MORNING BOARD")
    A("  published, not a live scanner print taken at read time, so this table and the")
    A("  morning board reconcile.")
    A(f"- Of the {len(real_gap)} names that opened with a REAL gap (open move at or beyond")
    A(f"  the {band:.0f}% noise band), {gt25} have given back more than 25% of it, {gt50}")
    A(f"  more than half, and {rev} reversed outright. Median give-back {gb(med)}%, max")
    A(f"  {gb(mx)}%.")
    A(f"- Across all {len(measured)} measured names the count is {all_gt25} - the extra")
    A(f"  {all_gt25 - gt25} opened inside the noise band, where the give-back cell is the")
    A("  helper's arithmetic and not a fade. Those names are marked 'no gap at the open'.")
    A(f"- {pm_gone} names had more than a quarter of the PRE-MARKET move already gone at")
    A("  the open ('Gone before the bell'): that is what the morning board's gap lost")
    A("  BEFORE the session started.")
    A("- The give-back is a DESCRIPTOR: no name is dropped or re-ranked for a high")
    A("  give-back. A name that faded out of the session may still be the morning move")
    A("  worth reviewing, so it stays published with its trajectory.")
    A("")
    nowcol = "Bell % 16:00" if bell_mode else "Now %"
    A(f"| Ticker | Pre-mkt % @08:00 | 09:30 % | 10:00 % | 12:00 % | {nowcol} | Give-back % | "
      "Gone before the bell % | Verdict | Note |")
    A("|---|---|---|---|---|---|---|---|---|---|---|")
    for t in measured:
        r = rows[t]
        note = "—"
        if r.get("verdict") == "no_move" or not r.get("real_gap"):
            note = "no gap at the open"
        elif r.get("verdict") == "reverse":
            note = "fading in progress; reversed" if r.get("fading") else "reversed"
        elif r.get("fading"):
            note = "fading in progress"
        A(f"| {t} | {pct(pm.get(t))} | {pct(r.get('open_0930'))} | {pct(r.get('at_1000'))} | "
          f"{pct(r.get('at_1200'))} | {pct(r.get('now'))} | {gb(r.get('give_back'))} | "
          f"{gb(r.get('pm_to_open_given_back'))} | {r.get('verdict') or '—'} | {note} |")
    section = "\n".join(L)

    art = open(args.artifact, encoding="utf-8").read()
    if "## US gap path" in art:
        art = re.sub(r"## US gap path\n.*?(?=^## )", section + "\n\n", art, flags=re.M | re.S)
    else:
        art = art.replace("## Source health", section + "\n\n## Source health", 1)

    # The scan line: the first line of the narrative artifact after its H1.
    if not re.search(r"^\*\*(OK|DEGRADED|SKIPPED|FAILED)", art, re.M):
        degraded = int(re.search(r"^-?\s*degraded_sources:\s*(\d+)\s*$", art, re.M).group(1))
        h1 = art.splitlines()[0]
        body = art.split("## EU/UK — Settled table")[1].split("\n## ")[0]
        eu_rows = sum(1 for l in body.splitlines()
                      if l.startswith("| ") and not l.startswith("|---")) - 1
        tag = "OK" if degraded == 0 else f"DEGRADED {degraded}"
        scan = (f"**{tag} · EU/UK earnings-reaction settlement, {eu_rows} rows · "
                f"US gap path is mid-session, not a settled close**")
        art = art.replace(h1, h1 + "\n\n" + scan, 1)

    # The TL;DR bullet: drop any earlier one, then add this run's.
    art = re.sub(r"^- US gap path[^\n]*\n", "", art, flags=re.M)
    art = re.sub(r"^- \d+ US names opened with a real gap;[^\n]*\n", "", art, flags=re.M)
    if bell_mode:
        bullet = (f"- US gap path at the bell: {len(measured)} US names from the 08:00 ET "
                  f"scan, with the SETTLED 16:00 close beside the open; {gt25} of the "
                  f"{len(real_gap)} that opened with a real gap gave back more than 25% of "
                  f"it by the bell and {rev} reversed outright.")
    else:
        bullet = (f"- US gap path: {len(measured)} US names from the 08:00 ET scan carry their "
                  f"pre-market move, their open and the share of the opening move still standing "
                  f"at the read; {gt25} of the {len(real_gap)} that opened with a real gap have "
                  f"given back more than 25% of it. The US session is open, so this is a "
                  f"mid-session path, not a close.")
    art = re.sub(r"(- Biggest settled EU/UK move:[^\n]*\n)",
                 lambda m: m.group(1) + bullet + "\n", art, count=1)

    with open(args.artifact, "w", encoding="utf-8") as fh:
        fh.write(art)
    print(f"render_gap_path: {len(measured)}/{len(order)} measured, {len(missing)} missing")
    print(f"render_gap_path: real_gap {len(real_gap)}  in_band {len(in_band)}  gt25 {gt25}  "
          f"gt50 {gt50}  reverse {rev}  all-names gt25 {all_gt25}  pm-gone-before-bell {pm_gone}")
    if missing:
        print(f"render_gap_path: MISSING {len(missing)}: {', '.join(missing)}")


if __name__ == "__main__":
    main()
