#!/usr/bin/env python3
"""build_us_refs.py - the 08:00 board's US pre-market prints and reference closes.

The gap path measures against the move the MORNING BOARD published, not against
a live scanner print taken at read time (measured 2026-12-22: PEPG read 19.41%
live against 17.58% on the 08:00 board - two different prints of the same
pre-market move, and a reader comparing the two artifacts must not see them
disagree). So the pre-market column is parsed OUT of the morning artifact.

USAGE
    python3 build_us_refs.py --artifact earnings/2026-12-23-reactions.md \
        --out us_ref_close.json
"""
import argparse, json, re

SECS = ("US — Headline table", "US — QUIET one-liners")


def _section(text, name):
    m = re.search(r"^## " + re.escape(name) + r"[^\n]*\n(.*?)(?=^## )", text, re.M | re.S)
    return m.group(1) if m else ""


def _rows(body):
    lines = [l.strip() for l in body.splitlines() if l.strip().startswith("|")]
    if not lines:
        return [], []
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
    return hdr, out


def _num(v):
    if v is None:
        return None
    v = str(v).replace("%", "").replace("+", "").strip()
    try:
        return float(v)
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    text = open(args.artifact, encoding="utf-8").read()
    out, order = {}, []
    for sec in SECS:
        body = _section(text, sec)
        hdr, rows = _rows(body)
        if not rows:
            continue
        ipm = hdr.index("Pre-mkt %") if "Pre-mkt %" in hdr else None
        irc = hdr.index("Ref close") if "Ref close" in hdr else None
        for r in rows:
            t = r.get("Ticker")
            if not t or t == "—":
                continue
            if t not in out:
                order.append(t)
            rec = out.setdefault(t, {})
            if ipm is not None:
                v = _num(r.get("Pre-mkt %"))
                if v is not None:
                    rec["premarket_pct"] = v
            if irc is not None:
                v = _num(r.get("Ref close"))
                if v is not None:
                    rec["ref_close"] = v
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print(f"build_us_refs: {len(out)} US names -> {args.out}")


if __name__ == "__main__":
    main()
