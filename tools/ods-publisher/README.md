# Publishing the trading journal from a spreadsheet

Three files, and one rule: **the spreadsheet is the source of truth; nothing
is ever written back into it.**

| file | what it is | where it runs |
|---|---|---|
| `journal_sync.bas` | the LibreOffice Basic macro — reads the journal sheet out of the spreadsheet and writes a CSV | on your machine, inside LibreOffice |
| `journal_sync.py` | the companion — redacts the private columns and publishes the result to GitHub | on your machine |
| `install.sh` | puts both in place and writes the configs | on your machine |

## The shape of it

```
  journal.ods                journal_sync.bas              journal_sync.py
  (your sheet)  ──macro──▶   CSV  ─────────────────────▶   redact  ──▶  GitHub
```

The two halves are separate on purpose. The macro touches the private
document and does nothing but read; the Python script is the only thing that
decides what leaves the machine.

## Install

```sh
./install.sh                 # into ~/journal
./install.sh ~/my-journal    # somewhere else
```

That copies the two scripts, writes both config files, and installs the
macro into the **LibreOffice user profile**:

```
~/.config/libreoffice/4/user/basic/Standard/Module1.xba
```

**The macro never goes into the .ods.** There is no embedded Basic, no
macro-enabled document, no event binding stored in the file. The spreadsheet
is opened, read and closed.

Then set the repo in `~/journal/journal_sync.json`, and give the script a
token:

```sh
export GITHUB_TOKEN=...      # needs "repo" scope on that repo
python3 ~/journal/bin/journal_sync.py --check
```

`--check` prints the config, whether the token is set, and which columns
would be emptied — without pushing anything.

## Running it

Three ways, all ending in the same place.

**1. By hand.** Tools ▸ Macros ▸ Edit Macros ▸ Standard ▸ Module1 ▸
`JournalSync`, press F5. Save the spreadsheet first.

**2. Bound to a key.** Tools ▸ Customize ▸ Keyboard, add
`Standard.Module1.JournalSync` to any shortcut. One key after every save.

**3. Watched (the most hands-off).**

```sh
python3 ~/journal/bin/journal_sync.py --watch
```

It polls the spreadsheet's mtime and size; when they change it runs the
macro headlessly and publishes. It does not need LibreOffice to be open, and
it cannot be broken by a document event that fails to fire.

### Why there is no "on save" event

The obvious mechanism is a document event listener
(`com.sun.star.document.XDocumentEventListener`). On the LibreOffice build
this was tested against — **7.4.7** — Basic's `CreateUnoListener()` returns
a null object and no event is ever delivered. That was measured, not
assumed: the listener came back `IsNull = True` from `AutoExec` at startup
and from a script invocation, and `addEventListener` on the null object
never fired.

So the macro does not pretend to be an on-save hook. It is a macro you can
run, bind, or have a watcher call — and it says so in its own header.

## What gets published, and what does not

The sync script **empties** these columns before anything is pushed:

```
comment, notes_raw, outcome_note, catalyst_text, theme
```

Those are the columns that carry the owner's own **prose** — their words
about a setup, their scratch column, their catalyst and their theme.

Two columns that used to be on that list are **not** on it now: the raw
setup label (`setup_raw`) and the co-trader's name (`co_traders`). The
owner decided on 2026-12-01 that neither is sensitive, and the redaction was
guarding nothing — those cells were already fetchable from the published
repository's history by SHA, and the published archetype vocabulary names the
same families. The published journal and this publisher now agree: the same
columns go out, and the same ones stay behind.

It also empties **every column whose header cell is empty**
(`empty_unnamed_columns`, on by default). The journal's own file has two
unnamed columns at the end, and the second one carries six rows of
private notes — a column with no name is not part of any published
contract, so it is withheld and counted.

They are **emptied, not dropped** — a dropped column moves every column after
it and breaks the published schema. The count of emptied cells is logged per
column; their contents are never printed, never logged and never committed.

The header cells of the journal's last two columns are empty in the source
file, so the script names them `col_17` and `col_18` — that is, a column can
still be addressed, redacted and referred to.

## How the push works

The GitHub git-data API, not a clone:

1. `GET /repos/{repo}/git/ref/heads/{branch}` — the current tip
2. `POST /repos/{repo}/git/blobs` — the new blob
3. `POST /repos/{repo}/git/trees` — `base_tree` = the tip
4. `POST /repos/{repo}/git/commits` — parent = the tip
5. `PATCH /repos/{repo}/git/refs/heads/{branch}` — `force: false`

Step 5 is the guard. With `force: false` the server refuses a commit that is
not a fast-forward of the branch it saw, so if somebody else pushed while
the script was running the update is **retried against the new tip**, never
forced. Nothing is ever force-pushed.

Step 3 passes `base_tree = the current tip`, so the new tree is the tip plus
the one file that changed: every other file in the repository is preserved
exactly. There is no local copy in the loop, so a stale checkout cannot
delete newer lines.

A save that changes nothing publishes nothing — the script compares the
SHA-256 of the redacted file with the one it last pushed.

## The logs

| file | who writes it |
|---|---|
| `~/journal/build/journal_macro.log` | the macro — which sheet it read, what it trimmed, what the sync script returned |
| `~/journal/build/journal_sync.log` | the Python script — what was emptied, what was pushed, the commit sha |

Neither log ever contains a private cell's contents.

## Troubleshooting

**The macro does nothing.** Check `~/journal/build/journal_macro.log`. A
missing sheet name is not fatal — the macro falls back to the first sheet
and logs which one it used.

**"no sheet named X; using Y".** The sheet in the spreadsheet is not named
what the config says. Either rename it or change `sheet=` in
`~/.config/libreoffice/journal_sync.conf`.

**The dates come out as numbers.** A date cell whose number format was
never set displays as a serial, and the macro publishes what the sheet
displays. Give the column a date format (Format ▸ Cells ▸ Date), or keep it
as text.

**"could not connect to soffice".** A LibreOffice instance is already
running against the same profile. The watcher uses its own
`UserInstallation` for exactly this reason; check `macro_profile` in the
config.

**The push is refused.** Somebody else pushed. The script re-reads the tip
and retries; three failures in a row are reported, and nothing is forced.
