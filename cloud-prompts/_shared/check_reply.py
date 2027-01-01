#!/usr/bin/env python3
"""check_reply.py - the reply contract, enforced deterministically.

A routine's chat reply is the only thing a human (and the next routine) sees. The
artifact contract is already checked by the per-routine checkers; the REPLY is not.
This script is that check, in stdlib python only: no network, no model call.

WHAT IT DOES
  Reads the reply the routine composed, compares it with the artifact it just wrote,
  and repairs it in place so the chat always receives a reply that is:
    - not model tool-call XML (the `<invoke ...>` leak),
    - opened by the ARTIFACT'S OWN scan line (reply state == artifact state),
    - free of a narrated-tool-call preamble,
    - carrying the sections the DELIVERY contract requires (standard routines only),
    - capped: at most 8 bullets per tier, detail left in the artifact.

  The machine-read routines (#01, #07, #90, #91, #92a, #92b, archive-flip-monitor)
  keep their OWN reply shape: with --exception only the hard checks apply (XML leak,
  empty reply). Nothing is trimmed for them.

USAGE
  python3 check_reply.py --reply /workspace/_reply.md --artifact <artifact.md> \
                         [--nn 26] [--exception] [--max-chars 3000] \
                         [--max-bullets 8] [--log /workspace/_reply_rejects.jsonl]

EXIT CODES
  0  the reply was already compliant (file unchanged)
  3  the reply was REPAIRED (file rewritten in place)
  4  the reply could not be repaired (no usable artifact) - the caller posts the
     failure line the script prints instead of the reply
"""
import argparse
import json
import os
import re
import sys
import time

SCAN_LINE_RE = re.compile(r"^\*\*(OK|DEGRADED \d+|SKIPPED|FAILED) · .+? · .+?\*\*$")
SCAN_LOOSE_RE = re.compile(r"^\*\*(OK|DEGRADED\s+\d+|SKIPPED|FAILED)\b")
XML_MARKERS = ("<invoke", "]<]", "minimax[>", "</tool_call", "<function_calls",
               '"tool_call_id"', "<|im_start|>", "<|im_end|>", "</antml")
PREAMBLE_RE = re.compile(
    r"^(run complete|all checks green|all work is complete|session correction|"
    r"settlement correction published|contract check passes|the run is complete|"
    r"here.?s (the )?(summary|delivery)|i.ve completed)", re.I)
REQUIRED_SECTIONS = ("Signal", "Method", "Files", "Push")


def read(path):
    if not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def front_matter(artifact):
    out = {}
    if not artifact.startswith("---"):
        return out
    for line in artifact.splitlines()[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def artifact_scan_line(artifact):
    """The canonical scan line: the first `**OK/DEGRADED n/SKIPPED/FAILED ...**` line
    after the H1. The artifact generator already rendered it - the reply copies it
    instead of inventing one, so the two can never disagree."""
    lines = artifact.splitlines()
    seen_h1 = False
    for line in lines:
        if line.startswith("# "):
            seen_h1 = True
            continue
        if seen_h1 and line.strip() and SCAN_LINE_RE.match(line.strip()):
            return line.strip()
    for line in lines:
        if SCAN_LINE_RE.match(line.strip()):
            return line.strip()
    return ""


def has_xml_leak(text):
    low = text.lower()
    return any(m.lower() in low for m in XML_MARKERS)


def split_sections(text):
    """-> (head_lines, [(heading, body_lines), ...])"""
    head, secs, cur_head, cur = [], [], None, []
    for line in text.splitlines():
        if line.startswith("### "):
            if cur_head is not None:
                secs.append((cur_head, cur))
            cur_head, cur = line, []
        elif cur_head is None:
            head.append(line)
        else:
            cur.append(line)
    if cur_head is not None:
        secs.append((cur_head, cur))
    return head, secs


def render(head, secs):
    out = list(head)
    for h, body in secs:
        out.append(h)
        out.extend(body)
    return "\n".join(out).strip("\n")


def cap_bullets(secs, max_bullets):
    """Keep at most N bullets per section; replace the rest with a pointer. This is the
    DELIVERY contract's own rule ('cap by NAMES SHOWN, not by lines')."""
    new = []
    for h, body in secs:
        bullets = [i for i, l in enumerate(body) if l.lstrip().startswith(("-", "*", "1."))]
        if len(bullets) <= max_bullets:
            new.append((h, body))
            continue
        keep = set(bullets[:max_bullets])
        out = []
        dropped = 0
        for i, l in enumerate(body):
            if i in keep:
                out.append(l)
            elif l.lstrip().startswith(("-", "*", "1.")):
                dropped += 1
        if dropped:
            out.append("- ... and %d more - see the artifact" % dropped)
        new.append((h, out))
    return new


def _artifact_opener(artifact):
    """The artifact's own lead paragraph after the scan line - the sentence the artifact
    leads with. It is the opener the DELIVERY contract asks the reply for. A bullet is
    used only when the artifact has no prose there."""
    head, secs = split_sections(artifact)
    para, bullets, seen_scan = [], [], False
    for line in head:
        s = line.strip()
        if not s:
            if para:
                break
            continue
        if s.startswith("# "):
            continue
        if SCAN_LINE_RE.match(s) or SCAN_LOOSE_RE.match(s):
            seen_scan = True
            continue
        if not seen_scan:
            continue
        if s.startswith(("-", "*")):
            bullets.append(s)
        elif not bullets:
            para.append(s)
        else:
            break
    if not para and not bullets:
        for line in head:
            s = line.strip()
            if s and not s.startswith(("# ", "---")) and not re.match(r"^[a-z_]+:", s):
                para.append(s)
                break
    text = " ".join(para) if para else " ".join(bullets[:2])
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 420:
        cut = text[:420].rsplit(" ", 1)[0]
        text = cut + "..."
    return text

SKIP_HEADINGS = ("method", "source health", "caveat", "file", "appendix", "how to read",
                 "full detail", "reference", "companion", "contract", "scope", "note")


def _artifact_bullets(artifact, want, limit):
    """The bullets of the first section whose heading CONTAINS the wanted word.

    The artifacts do not all use a Signal heading - the fleet writes TL;DR, Bottom line,
    Worth your attention and a dozen others - so when the wanted section is not there,
    take the first bullets of the first CONTENT section, skipping the ones that are about
    method, sources or files."""
    _head, secs = split_sections(artifact)
    for h, body in secs:
        if want in h.lower():
            out = []
            for l in body:
                s = l.strip()
                if s.startswith(("-", "*")) or (s[:2].isdigit() and s[1:3] == ". "):
                    out.append(s)
                if len(out) >= limit:
                    break
            return out
    out = []
    for h, body in secs:
        low = h.lower()
        if any(k in low for k in SKIP_HEADINGS):
            continue
        for l in body:
            s = l.strip()
            if s.startswith(("-", "*")) or (s[:2].isdigit() and s[1:3] == ". "):
                out.append(s)
            if len(out) >= limit:
                return out
    return out

def compose_from_artifact(artifact_path, artifact, nn):
    """BUILD the reply from the artifact instead of composing it.

    WHY (2027-01-01): the reply was the one thing in the fleet that no checker covered,
    and the failures were visible - 11 of 20 replies did not open with the mandated scan
    line, and four replies were raw tool-call XML. The artifact ALREADY carries everything
    a reply needs: the scan line, the lead paragraph, the signal bullets, the source
    health, the degraded count and the file path. So when the composed reply is unusable,
    do not throw the work away and do not publish a stub: build the reply FROM the
    artifact, which is the one thing that is already verified.

    What it cannot invent: the push status (the push happens after this script runs) and
    the delivery latency. Those are named as 'see the run record' rather than guessed."""
    fm = front_matter(artifact)
    scan = artifact_scan_line(artifact) or (
        "**OK · %s · reply built from the artifact**" % (nn or "routine"))
    degraded = fm.get("degraded_sources", "")
    opener = _artifact_opener(artifact)
    signal = _artifact_bullets(artifact, "signal", 8)
    health = _artifact_bullets(artifact, "source health", 3) or \
        _artifact_bullets(artifact, "method", 3) or _artifact_bullets(artifact, "caveat", 3)

    out = [scan, ""]
    if opener:
        out.append(opener)
        out.append("")
    out.append("### Signal")
    if signal:
        out.extend(signal)
    else:
        out.append("- the signal list is in the artifact below")
    out.append("")
    out.append("### Method & caveats")
    if health:
        out.extend(health)
    else:
        out.append("- source health is in the artifact's own front matter"
                   + (" (degraded_sources: %s)." % degraded if degraded
                      else " (no degraded sources)."))
    out.append("")
    out.append("### Files")
    out.append("- `%s`" % artifact_path)
    out.append("")
    out.append("### Push / errors")
    out.append("- push: see the run record")
    out.append("- errors: %s" % (degraded if degraded else "0"))
    out.append("- reply: built from the artifact")
    return "\n".join(out)


def rebuild_from_artifact(artifact_path, artifact, nn):
    """A reply built only from the artifact - used when the composed reply is unusable
    (XML leak). The work is already done, so the chat still gets a usable message
    instead of silence."""
    return compose_from_artifact(artifact_path, artifact, nn)


def trim_to_cap(text, max_chars, artifact_path):
    """Shorten a reply WITHOUT losing the two things a reader must have: the Signal names
    and the Push/errors lines.

    The order is: drop the middle sections (Method, Files) into one pointer, then cut the
    Signal bullets to fit, and never cut the Push/errors section. A trimmed reply that lost
    its push line would report a delivery it never described - and the reply checker is
    the one thing that must not introduce a new lie."""
    head, secs = split_sections(text)
    keep, others = [], []
    for h, body in secs:
        if "signal" in h.lower() or "push" in h.lower():
            keep.append((h, body))
        else:
            others.append((h, body))
    if others:
        keep.append(("### Method & caveats",
                     ["- the method, the files and the caveats are in the artifact: `%s`"
                      % (artifact_path or "the artifact")]))
    text = render(head, keep)
    if len(text) <= max_chars:
        return text

    out_head, out_secs = split_sections(text)
    push = [(h, b) for h, b in out_secs if "push" in h.lower()]
    budget = max_chars - len(render(out_head, push))
    fixed = []
    for h, body in out_secs:
        if "push" in h.lower():
            fixed.append((h, body))
            continue
        kept_lines, used = [], 0
        for l in body:
            if l.strip() and used + len(l) > budget:
                kept_lines.append("- ... trimmed - the rest is in the artifact")
                break
            kept_lines.append(l)
            used += len(l) + 1
        fixed.append((h, kept_lines))
    return render(out_head, fixed)


def check(reply, artifact, artifact_path, is_exception, max_chars, max_bullets, nn):
    """-> (text, reasons, status) with status in OK / REPAIRED / FAILED"""
    reasons = []
    text = reply

    # --- hard check 1: model tool-call XML leaked into the reply ----------------
    if has_xml_leak(text):
        if artifact:
            return rebuild_from_artifact(artifact_path, artifact, nn), \
                   ["tool-call XML in the reply - rebuilt from the artifact"], "REPAIRED"
        return "", ["tool-call XML in the reply and no artifact to rebuild from"], "FAILED"

    text = text.strip("\n")
    if not text.strip():
        if artifact:
            return rebuild_from_artifact(artifact_path, artifact, nn), \
                   ["empty reply - rebuilt from the artifact"], "REPAIRED"
        return "", ["empty reply"], "FAILED"

    lines = text.splitlines()
    first_idx = next((i for i, l in enumerate(lines) if l.strip()), None)
    first = lines[first_idx].strip() if first_idx is not None else ""
    canonical = artifact_scan_line(artifact) if artifact else ""

    if is_exception:
        # machine-read routines keep their own shape: only the preamble goes
        if first_idx is not None and PREAMBLE_RE.match(first) and not first.startswith("**"):
            reasons.append("narrated preamble removed")
            del lines[:first_idx + 1]
            text = "\n".join(lines).strip("\n")
        return text, reasons, ("REPAIRED" if reasons else "OK")

    # --- hard check 2: the scan line --------------------------------------------
    if canonical:
        if first != canonical:
            reasons.append("scan line replaced with the artifact's own")
            # drop a leading horizontal rule and any SECOND copy of a scan line near
            # the top, so the reply does not carry the line twice
            rest = lines[first_idx + 1:]
            while rest and (not rest[0].strip() or rest[0].strip() == "---"):
                rest.pop(0)
            cleaned = []
            for l in rest:
                if SCAN_LOOSE_RE.match(l.strip()):
                    # the canonical line is already at the top - drop every other copy,
                    # including one written with a different separator (" - " for " · ")
                    continue
                cleaned.append(l)
            text = "\n".join([canonical] + cleaned)
    elif not SCAN_LINE_RE.match(first):
        # The artifact carries no scan line: that is an ARTIFACT-contract defect, not
        # something to paper over here. Leave the reply's own first line alone and say
        # so in the verdict.
        reasons.append("no scan line in the artifact - the reply's own first line is kept")

    # --- narrated preamble in front of the scan line ----------------------------
    lines = text.splitlines()
    idx = next((i for i, l in enumerate(lines) if l.strip()), None)
    if idx is not None and PREAMBLE_RE.match(lines[idx].strip()) and not lines[idx].strip().startswith("**"):
        reasons.append("narrated preamble removed")
        del lines[:idx + 1]
        text = "\n".join(lines).strip("\n")

    # --- hard check 3: required sections ----------------------------------------
    head, secs = split_sections(text)
    present = " ".join(h.lower() for h, _ in secs)
    for want in REQUIRED_SECTIONS:
        if want.lower() in present:
            continue
        reasons.append("missing section ### %s" % want)
        if want == "Signal":
            secs.append(("### Signal", ["- see the artifact"]))
        elif want == "Method":
            secs.append(("### Method & caveats", ["- see the artifact's source-health section"]))
        elif want == "Files":
            secs.append(("### Files", ["- `%s`" % (artifact_path or "artifact not written")]))
        elif want == "Push":
            secs.append(("### Push / errors", ["- push: see the run record", "- errors: 0"]))
    text = render(head, secs)

    # --- hard check 4: errors: n must equal degraded_sources: n ------------------
    if artifact:
        fm = front_matter(artifact)
        ds = fm.get("degraded_sources")
        if ds and ds.isdigit():
            m = re.search(r"^-\s*errors:\s*(\d+)\s*$", text, re.M)
            if m and m.group(1) != ds:
                reasons.append("errors count %s != degraded_sources %s" % (m.group(1), ds))
                text = re.sub(r"^-\s*errors:\s*\d+\s*$", "- errors: %s" % ds, text, flags=re.M)
            elif not m:
                reasons.append("errors line missing")
                text += "\n- errors: %s" % ds

    # --- hard check 5: bullet cap and length ceiling ----------------------------
    head, secs = split_sections(text)
    capped = cap_bullets(secs, max_bullets)
    if capped != secs:
        reasons.append("bullets capped at %d per section" % max_bullets)
    text = render(head, capped)
    if max_chars and len(text) > max_chars:
        reasons.append("reply trimmed to the %d-char ceiling" % max_chars)
        text = trim_to_cap(text, max_chars, artifact_path)

    # --- the repair is VISIBLE: the reader and the weekly cost board both see it ----
    if reasons:
        note = "- reply: repaired (%s)" % "; ".join(reasons)
        head, secs = split_sections(text)
        put = False
        for i, (h, body) in enumerate(secs):
            if h.lower().startswith("### push"):
                secs[i] = (h, [note] + list(body))
                put = True
                break
        if not put:
            secs.append(("### Push / errors", [note]))
        text = render(head, secs)

    return text, reasons, ("REPAIRED" if reasons else "OK")


def main():
    ap = argparse.ArgumentParser(description="Validate and repair a routine's chat reply.")
    ap.add_argument("--reply", required=True, help="path to the reply file")
    ap.add_argument("--artifact", default="", help="path to the artifact the reply describes")
    ap.add_argument("--nn", default="", help="routine number, for the rebuilt reply")
    ap.add_argument("--exception", action="store_true",
                    help="machine-read routine: keep its own reply shape")
    ap.add_argument("--max-chars", type=int, default=3000)
    ap.add_argument("--max-bullets", type=int, default=8)
    ap.add_argument("--log", default="", help="jsonl file for the repair log")
    args = ap.parse_args()

    reply = read(args.reply)
    artifact = read(args.artifact)
    artifact_path = args.artifact

    if not reply and not artifact:
        print("FAILED: neither a reply nor an artifact was found")
        return 4

    fixed, reasons, status = check(reply, artifact, artifact_path, args.exception,
                                   args.max_chars, args.max_bullets, args.nn)
    if status == "FAILED":
        print("FAILED: %s" % "; ".join(reasons))
        return 4

    if reasons:
        try:
            with open(args.reply, "w", encoding="utf-8") as fh:
                fh.write(fixed)
        except OSError as exc:
            print("FAILED: could not write the repaired reply (%s)" % exc)
            return 4
        verdict = "REPAIRED: %s" % "; ".join(reasons)
    else:
        verdict = "OK"

    if args.log and reasons:
        try:
            with open(args.log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": int(time.time()), "nn": args.nn,
                                     "verdict": verdict, "reply_len": len(fixed),
                                     "artifact": artifact_path}) + "\n")
        except OSError:
            pass

    print(verdict)
    return 3 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())