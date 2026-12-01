#!/usr/bin/env python3
"""journal_sync.py — publish the trading journal from an ODS sheet to GitHub.

WHAT THIS IS
------------
The companion to `journal_sync.bas` (the LibreOffice Basic macro). The macro
reads the journal sheet out of the spreadsheet and writes a CSV; THIS script
takes that CSV, redacts the owner's own words, and publishes the result to a
GitHub repository as a single commit.

    ODS  --macro-->  CSV  --this script-->  redacted CSV  -->  GitHub

It is deliberately separate from the macro because the two halves live on
different sides of a trust boundary: the macro touches the private document
and must do nothing but read; this script is the only thing that decides
what leaves the machine.

REDACTION
---------
The columns named in `private_columns` are EMPTIED, never dropped. A dropped
column moves every column after it and breaks the published schema; an
emptied column keeps the schema stable and shows the reader that the field
exists and was withheld. The count of emptied cells is logged per column —
never their content.

PUBLISHING
----------
The push uses the GitHub git-data API (blob -> tree -> commit -> ref), not a
clone:

  1. GET    /repos/{repo}/git/ref/heads/{branch}      -> the current tip
  2. POST   /repos/{repo}/git/blobs                   -> the new blob
  3. POST   /repos/{repo}/git/trees                   -> base_tree = the tip
  4. POST   /repos/{repo}/git/commits                 -> parent = the tip
  5. PATCH  /repos/{repo}/git/refs/heads/{branch}     -> force: false

Step 5 is the guard: with `force: false` the server refuses a commit that is
not a fast-forward of the branch it saw. If somebody else pushed while this
script was running, the PATCH fails and the script re-reads the tip and
retries. Nothing is ever force-pushed.

Because step 3 passes `base_tree = the current tip`, every OTHER file in the
repository is preserved exactly — the tree is the tip plus the one file this
script changed. A stale local copy cannot delete newer lines, because there
is no local copy in the loop.

MODES
-----
    journal_sync.py --csv PATH              redact + publish
    journal_sync.py --csv PATH --dry-run    redact + write locally, no push
    journal_sync.py --watch --ods PATH      watch the ODS; on change, run the
                                            macro headlessly and publish
    journal_sync.py --check                 report the config and the columns
                                            that would be redacted

CONFIG
------
`~/.config/libreoffice/journal_sync.json` (override with --config):

    {
      "repo": "owner/repo",
      "branch": "main",
      "target_path": "operator-journal/source/journal-source.csv",
      "token_env": "GITHUB_TOKEN",
      "private_columns": ["comment", "notes_raw", "outcome_note",
                          "catalyst_text", "theme"],
      "ods_path": "~/journal/journal.ods",
      "macro_source": "~/journal/bin/journal_sync.bas",
      "macro_profile": "~/.config/libreoffice/4",
      "out_csv": "~/journal/build/journal.csv",
      "log": "~/journal/build/journal_sync.log"
    }

The token is read from the environment variable named by `token_env`. It is
never written to the log, never printed, and never committed.

Stdlib only — no pip install needed. Python 3.8+.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

DEFAULT_CONFIG = os.path.expanduser("~/.config/libreoffice/journal_sync.json")

# A header cell that is empty gets this name, so that a column can still be
# addressed, redacted and referred to. Position is preserved.
def unnamed(n: int) -> str:
    return "col_%d" % (n + 1)


# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------
def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("branch", "main")
    cfg.setdefault("target_path", "operator-journal/source/journal-source.csv")
    cfg.setdefault("token_env", "GITHUB_TOKEN")
    cfg.setdefault("private_columns", [])
    cfg.setdefault("empty_unnamed_columns", True)
    cfg.setdefault("macro_profile", "~/.config/libreoffice/4")
    cfg.setdefault("log", "~/journal/build/journal_sync.log")
    return cfg


def log(cfg: dict, msg: str) -> None:
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    path = os.path.expanduser(cfg.get("log", ""))
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# --------------------------------------------------------------------------
# redaction
# --------------------------------------------------------------------------
def read_table(path: str):
    """Read a CSV into (header, raw_header, body) with a usable name for every
    column.

    A CSV written by a spreadsheet often has EMPTY header cells - the
    journal's own file has two of them, and the SECOND one carries six rows
    of the owner's private notes. `csv.DictReader` would map both of them
    onto one key and silently lose a column, so the header is normalised
    here: an empty header becomes `col_<position>`, and the ORIGINAL
    position of every column is kept so a column can still be addressed,
    redacted and referred to.
    """
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        r = csv.reader(f)
        rows = list(r)
    if not rows:
        raise SystemExit("the CSV is empty: %s" % path)
    raw_header = rows[0]
    header, seen = [], {}
    for i, name in enumerate(raw_header):
        name = (name or "").strip()
        if not name:
            name = unnamed(i)
        if name in seen:          # a duplicate name must not collide
            name = "%s__%d" % (name, i + 1)
        seen[name] = i
        header.append(name)
    body = [r for r in rows[1:]]
    return header, raw_header, body


def redact(header, raw_header, body, private_columns, empty_unnamed=True):
    """Empty the private columns. Returns (redacted_rows, counts).

    Two rules, and both are counted:

    * a column named in `private_columns` is emptied;
    * a column whose header cell was EMPTY is emptied too, unless
      `empty_unnamed` is false. A column with no name is not part of any
      published contract, and in this journal the second unnamed column
      holds six rows of the owner's own notes. Leaving it in would publish
      private text under a generated name.

    Columns are emptied, never dropped: a dropped column moves every column
    after it and breaks the published schema.
    """
    priv = {c.strip() for c in private_columns if c and c.strip()}
    targets, counts = [], {}
    for i, name in enumerate(header):
        is_unnamed = not (raw_header[i] or "").strip()
        if name in priv:
            targets.append(i)
            counts[name] = 0
        elif is_unnamed and empty_unnamed:
            targets.append(i)
            counts[name] = 0
    out = []
    for row in body:
        r = list(row)
        for i in targets:
            if i < len(r) and (r[i] or "").strip():
                counts[header[i]] += 1
                r[i] = ""
        out.append(r)
    return out, counts


def write_table(path: str, header, rows) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# the GitHub git-data API
# --------------------------------------------------------------------------
class GitHubError(RuntimeError):
    pass


def gh(cfg: dict, method: str, path: str, payload=None, token: str = None):
    url = "https://api.github.com%s" % path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "journal-sync")
    tok = token or os.environ.get(cfg.get("token_env", "GITHUB_TOKEN"), "")
    if tok:
        req.add_header("Authorization", "Bearer %s" % tok)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise GitHubError("%s %s -> HTTP %s: %s" % (method, path, e.code, detail))
    except urllib.error.URLError as e:
        raise GitHubError("%s %s -> %s" % (method, path, e.reason))


def publish(cfg: dict, local_path: str, message: str) -> str:
    """Publish ONE file onto the branch. Returns the new commit sha.

    The branch is NOT force-pushed. If the tip moved while this ran, the
    server refuses the update and the whole thing is retried against the
    new tip — so a concurrent push is a retry, never a loss.
    """
    repo = cfg["repo"]
    branch = cfg["branch"]
    target = cfg["target_path"]

    blob = gh(cfg, "POST", "/repos/%s/git/blobs" % repo, {
        "content": base64.b64encode(open(local_path, "rb").read()).decode("ascii"),
        "encoding": "base64",
    })

    last_err = None
    for attempt in range(1, 4):
        ref = gh(cfg, "GET", "/repos/%s/git/ref/heads/%s" % (repo, branch))
        tip = ref["object"]["sha"]

        tree = gh(cfg, "POST", "/repos/%s/git/trees" % repo, {
            "base_tree": tip,
            "tree": [{"path": target, "mode": "100644",
                      "type": "blob", "sha": blob["sha"]}],
        })
        commit = gh(cfg, "POST", "/repos/%s/git/commits" % repo, {
            "message": message, "tree": tree["sha"], "parents": [tip],
        })
        try:
            gh(cfg, "PATCH", "/repos/%s/git/refs/heads/%s" % (repo, branch),
               {"sha": commit["sha"], "force": False})
            return commit["sha"]
        except GitHubError as e:
            # 422 = the branch moved under us; retry against the new tip.
            last_err = e
            log(cfg, "update refused (attempt %d): %s" % (attempt, e))
            time.sleep(1.5)
    raise GitHubError("could not update the branch after 3 attempts: %s" % last_err)


# --------------------------------------------------------------------------
# the watcher
# --------------------------------------------------------------------------
def install_macro(cfg: dict) -> None:
    """Put the macro into the LibreOffice user profile's Standard library.

    The macro goes into the PROFILE, never into the document — the ODS is
    only ever read.
    """
    src = os.path.expanduser(cfg.get("macro_source", ""))
    profile = os.path.expanduser(cfg.get("macro_profile", ""))
    if not src or not os.path.exists(src):
        raise SystemExit("macro_source not found: %s" % src)
    std = os.path.join(profile, "user", "basic", "Standard")
    os.makedirs(std, exist_ok=True)
    from xml.sax.saxutils import escape
    body = escape(open(src, encoding="utf-8").read())
    xba = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!DOCTYPE script:module PUBLIC "-//OpenOffice.org//DTD '
           'OfficeDocument 1.0//EN" "module.dtd">\n'
           '<script:module xmlns:script="http://openoffice.org/2000/script" '
           'script:name="Module1" script:language="StarBasic">%s</script:module>\n'
           % body)
    with open(os.path.join(std, "Module1.xba"), "w", encoding="utf-8") as f:
        f.write(xba)
    xlb = os.path.join(std, "script.xlb")
    entry = '<library:element library:name="Module1"/>'
    if os.path.exists(xlb):
        x = open(xlb, encoding="utf-8").read()
        if entry not in x:
            x = x.replace("</library:library>", " %s\n</library:library>" % entry)
            with open(xlb, "w", encoding="utf-8") as f:
                f.write(x)
    else:
        with open(xlb, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE library:library PUBLIC "-//OpenOffice.org//DTD '
                    'OfficeDocument 1.0//EN" "library.dtd">\n'
                    '<library:library xmlns:library="http://openoffice.org/2000/library" '
                    'library:name="Standard" library:readonly="false" '
                    'library:passwordprotected="false">\n %s\n</library:library>\n'
                    % entry)
    log(cfg, "macro installed into %s" % std)


def run_macro_headless(cfg: dict, ods_path: str, out_csv: str) -> int:
    """Run the Basic macro headlessly against the ODS.

    A DEDICATE UserInstallation is used, because a LibreOffice instance that
    is already running owns its profile and the second instance would
    refuse to start.
    """
    profile = os.path.expanduser(cfg.get("macro_profile", ""))
    env = dict(os.environ)
    env["HOME"] = os.path.expanduser("~")
    cmd = [
        "soffice", "--headless", "--norestore", "--nolockcheck", "--nodefault",
        "-env:UserInstallation=file://%s" % profile,
        "vnd.sun.star.script:Standard.Module1.JournalSync"
        "?language=Basic&location=application",
    ]
    log(cfg, "running the macro headlessly on %s" % ods_path)
    try:
        p = subprocess.run(cmd, env=env, timeout=600,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode
    except FileNotFoundError:
        raise SystemExit("soffice is not on PATH")
    except subprocess.TimeoutExpired:
        log(cfg, "the macro timed out after 600s")
        return 124


def watch(cfg: dict, ods_path: str, interval: int) -> int:
    """Poll the ODS; whenever it changes, export and publish.

    The watch is on the FILE, not on LibreOffice: it does not need the
    spreadsheet to be open, and it cannot be broken by a document event
    listener that never fires.
    """
    state_path = os.path.join(
        os.path.dirname(os.path.expanduser(cfg.get("out_csv", "journal.csv"))) or ".",
        ".journal_watch_state")
    last = None
    if os.path.exists(state_path):
        last = open(state_path, encoding="utf-8").read().strip()
    log(cfg, "watching %s (every %ds)" % (ods_path, interval))
    while True:
        try:
            st = os.stat(ods_path)
            sig = "%d:%d" % (st.st_mtime_ns, st.st_size)
        except OSError:
            time.sleep(interval)
            continue
        if sig != last:
            last = sig
            try:
                with open(state_path, "w", encoding="utf-8") as f:
                    f.write(sig)
            except OSError:
                pass
            log(cfg, "the ODS changed (%s) -> exporting" % sig)
            rc = run_macro_headless(cfg, ods_path,
                                    os.path.expanduser(cfg.get("out_csv", "")))
            if rc == 0:
                csv_path = os.path.expanduser(cfg.get("out_csv", ""))
                if os.path.exists(csv_path):
                    publish_csv(cfg, csv_path)
        time.sleep(interval)


# --------------------------------------------------------------------------
# the main path
# --------------------------------------------------------------------------
def publish_csv(cfg: dict, csv_path: str, dry_run: bool = False) -> str:
    header, raw_header, body = read_table(csv_path)
    rows, counts = redact(header, raw_header, body,
                           cfg.get("private_columns", []),
                           empty_unnamed=cfg.get("empty_unnamed_columns", True))

    out_dir = os.path.join(
        os.path.dirname(os.path.expanduser(cfg.get("out_csv", "journal.csv"))) or ".",
        "redacted")
    out_path = os.path.join(out_dir, "journal-source.csv")
    write_table(out_path, header, rows)

    digest = sha256_file(out_path)
    log(cfg, "redacted %d rows x %d columns -> %s" % (len(rows), len(header), out_path))
    if counts:
        log(cfg, "emptied: " + ", ".join("%s=%d" % (k, v) for k, v in sorted(counts.items())))
    else:
        log(cfg, "emptied: nothing (no private column carried a value)")

    if dry_run:
        log(cfg, "dry run: nothing pushed")
        return digest

    # Do not push a byte-identical file: a save with no edits should not
    # create a commit.
    marker = os.path.join(out_dir, ".published_sha256")
    if os.path.exists(marker):
        prev = open(marker, encoding="utf-8").read().strip()
        if prev == digest:
            log(cfg, "the published file is already up to date; nothing pushed")
            return digest

    message = "journal: update the ODS snapshot (%d rows)" % len(rows)
    sha = publish(cfg, out_path, message)
    with open(marker, "w", encoding="utf-8") as f:
        f.write(digest + "\n")
    log(cfg, "published %s -> %s (commit %s)" % (cfg["target_path"], cfg["branch"], sha[:12]))
    return digest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--csv", help="the CSV the macro wrote")
    ap.add_argument("--watch", action="store_true", help="watch the ODS and publish on change")
    ap.add_argument("--ods", help="the ODS to watch")
    ap.add_argument("--interval", type=int, default=20, help="poll interval, seconds")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true", help="report the config and exit")
    ap.add_argument("--install-macro", action="store_true",
                    help="copy the macro into the LibreOffice user profile")
    args = ap.parse_args(argv)

    if not os.path.exists(args.config):
        raise SystemExit("config not found: %s" % args.config)
    cfg = load_config(args.config)

    if args.install_macro:
        install_macro(cfg)
        return 0

    if args.check:
        print("config      : %s" % args.config)
        print("repo        : %s (%s)" % (cfg.get("repo", "<unset>"), cfg.get("branch")))
        print("target      : %s" % cfg.get("target_path"))
        print("token env   : %s (%s)" % (
            cfg.get("token_env"),
            "set" if os.environ.get(cfg.get("token_env", ""), "") else "NOT SET"))
        print("private cols: %s" % ", ".join(cfg.get("private_columns", [])) or "(none)")
        csv_path = os.path.expanduser(cfg.get("out_csv", ""))
        if csv_path and os.path.exists(csv_path):
            header, raw_header, body = read_table(csv_path)
            print("last CSV    : %s (%d rows x %d columns)" % (csv_path, len(body), len(header)))
            priv = {c.strip() for c in cfg.get("private_columns", [])}
            hit = [h for h in header if h in priv]
            unnamed_hits = [h for i, h in enumerate(header)
                            if not (raw_header[i] or "").strip()]
            print("would empty : %s" % (", ".join(hit) or "(none of the private columns are present)"))
            if unnamed_hits:
                if cfg.get("empty_unnamed_columns", True):
                    print("              + unnamed columns: %s" % ", ".join(unnamed_hits))
                else:
                    print("              unnamed columns left IN: %s" % ", ".join(unnamed_hits))
        return 0

    if args.watch:
        ods = args.ods or os.path.expanduser(cfg.get("ods_path", ""))
        if not ods or not os.path.exists(ods):
            raise SystemExit("--watch needs an existing ODS (--ods PATH)")
        return watch(cfg, ods, args.interval)

    if not args.csv:
        ap.error("one of --csv, --watch, --check or --install-macro is required")
    if not os.path.exists(args.csv):
        raise SystemExit("CSV not found: %s" % args.csv)
    publish_csv(cfg, args.csv, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
