#!/bin/sh
# install.sh — one command to put the journal publisher on your
# machine.
#
#   ./install.sh                 install into ~/journal, using the defaults
#   ./install.sh ~/my-journal    install somewhere else
#
# What it does:
#   1. copies journal_sync.bas / journal_sync.py into <dir>/bin
#   2. creates <dir>/build
#   3. writes the config <dir>/journal_sync.json
#   4. installs the macro into the LibreOffice USER PROFILE
#      (~/.config/libreoffice/4/user/basic/Standard/Module1.xba)
#      - never into the document
#   5. writes the macro's own config
#      (~/.config/libreoffice/journal_sync.conf)
#
# It does NOT touch GitHub, does NOT push, and does NOT read the ODS.
# The token is read from the environment when the sync script runs.
set -eu

DIR="${1:-$HOME/journal}"
HERE="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$DIR/bin" "$DIR/build" "$DIR/src"
cp "$HERE/journal_sync.py" "$DIR/bin/journal_sync.py"
cp "$HERE/journal_sync.bas" "$DIR/src/journal_sync.bas"
chmod +x "$DIR/bin/journal_sync.py"

# --- the sync script's config -------------------------------------------
CONF="$DIR/journal_sync.json"
if [ ! -f "$CONF" ]; then
  cat > "$CONF" <<EOF
{
  "repo": "YOUR-OWNER/YOUR-REPO",
  "branch": "main",
  "target_path": "operator-journal/source/journal-source.csv",
  "token_env": "GITHUB_TOKEN",
  "private_columns": [
    "comment",
    "setup_raw",
    "co_traders",
    "notes_raw",
    "outcome_note",
    "catalyst_text",
    "theme"
  ],
  "empty_unnamed_columns": true,
  "ods_path": "$DIR/src/journal.ods",
  "macro_source": "$DIR/src/journal_sync.bas",
  "macro_profile": "$HOME/.config/libreoffice/4",
  "out_csv": "$DIR/build/journal.csv",
  "log": "$DIR/build/journal_sync.log"
}
EOF
  echo "wrote $CONF"
else
  echo "kept the existing $CONF"
fi

# --- the macro's config --------------------------------------------------
MACRO_CONF="$HOME/.config/libreoffice/journal_sync.conf"
mkdir -p "$(dirname "$MACRO_CONF")"
cat > "$MACRO_CONF" <<EOF
# Where the macro reads from and writes to. Edit freely.
sheet=Sheet1
ods_path=$DIR/src/journal.ods
out_csv=$DIR/build/journal.csv
sync_script=$DIR/bin/journal_sync.py
sync_args=--csv
EOF
echo "wrote $MACRO_CONF"

# --- the macro, into the user profile ------------------------------------
python3 "$DIR/bin/journal_sync.py" --config "$CONF" --install-macro

cat <<EOF

Installed.

  macro   : the LibreOffice user profile (not the document)
  sync    : $DIR/bin/journal_sync.py
  config  : $CONF
            $MACRO_CONF

Next:
  1. put the spreadsheet at $DIR/src/journal.ods
  2. set the repo in $CONF
  3. export a token:      export GITHUB_TOKEN=...
  4. try it:              python3 $DIR/bin/journal_sync.py --check
  5. run the macro from Tools > Macros > Standard > Module1 > JournalSync
  6. or let it watch:     python3 $DIR/bin/journal_sync.py --watch

Nothing has been pushed. The token is never written to the log.
EOF
