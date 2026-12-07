#!/bin/bash

# File Level Command

# This command is meant to be run on host.

# Shortcut: Shift-Z

# Expect 2 inputs, 1st is the directory, 2nd is the file name.

dir="$1"
file="$2"
cd "$dir" || exit 1
escf=$(printf '%q' "$file")
src=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
pybin="$src/subcleaner/venv/bin/python"
pybin2="$src/venv/bin/python"
pytestbin="$src/subcleaner/venv/bin/pytest"
subcleaner="$src/subcleaner/subcleaner.py"
helper="$src/subcleaner/helper.py"
convertsub="$src/convertsub.py"
subprocessing="$src/subprocessing.py"
adscan="$src/adscan.py"
zhregex="$src/subcleaner/regex_profiles/default/chinese.conf"
help=$(cat <<EOF
  q: quit
  Y: install the previewed result (default, Enter)
  r: Re-analyze subtitle
  s: install only the adscan part of the preview (its [AD] lines)
  F: re-analyze with adscan --force (allow removing more than 15% of cues)
  a: add regex to blacklist
  t: test against regex blacklist
  x: except mode: remove all detected ads except the selected lines (updates the preview)
  c: cut mode: remove these lines from the subtitle (updates the preview)
  g: automatic update of regex to Github
  u: use this subtitle as a test case for false positive (use only after cleaning)
  f: fix traditional to simplified and UTF-8 encoding
  ff: convert .ass to .srt, remove SDH and combined with the 'f' option
  h: help
EOF
)

# Everything is staged on scratch copies; the real file is written only by
# install(), with the exact bytes that were previewed, and only if it has not
# changed since. Same basename everywhere: subcleaner reads the language from it.
#   $stage/orig        copy of the file as previewed
#   $stage/mid/NAME    after adscan
#   $stage/out/NAME    after adscan + subcleaner (or + helper x/c)
name=$(basename "$file")
stage=$(mktemp -d) || exit 1
trap 'rm -rf "$stage"' EXIT
staged=0

analyze() {
  staged=0
  rm -rf "$stage"/*
  mkdir -p "$stage/mid" "$stage/out"
  cp "$file" "$stage/orig" || return
  # --sanitize: strip invisible characters / fold disguised letters in what is kept,
  # so subcleaner's literal rules (English, global) see what a viewer sees
  if ! $pybin2 $adscan --apply --sanitize $1 --out "$stage/mid/$name" "$file"; then
    echo -e "\033[0;31madscan did not produce a result (see above); nothing will be installed. 'F' forces, 'q' quits.\033[0m"
    return
  fi
  cp "$stage/mid/$name" "$stage/out/$name"
  $pybin $subcleaner "$stage/out/$name" --no-log
  staged=1
}

unchanged() {
  if [[ $staged != 1 ]]; then echo "Nothing staged; press r to analyze."; return 1; fi
  if ! cmp -s "$file" "$stage/orig"; then
    echo -e "\033[0;31m$name changed since the preview; re-analyzing instead of installing.\033[0m"
    analyze
    return 1
  fi
}

# Rewrite the file in place (keeps its inode, links, mode and xattrs).
install() {
  unchanged || return
  if cat "$1" > "$file"; then
    echo "Installed into $name."
  else
    echo -e "\033[0;31mWrite failed; the previewed original is kept at $stage/orig (not deleted).\033[0m"
    trap - EXIT
    return
  fi
  analyze
}

analyze

while true
do
  curr_file=$(basename "$escf")
  echo -e "\033[0;34m"
  read -p "File: $curr_file; Choose an option [Y|q|r|s|F|a|t|(x|c ...)|g|u|f|h], h for help: " option || break
  echo -e "\033[0m"
  case $option in
    q) break;;
    h) echo "${help}";;
    r) analyze;;
    F) analyze --force;;
    s) install "$stage/mid/$name";;
    c*|x*) if unchanged; then
             cp "$stage/mid/$name" "$stage/out/$name"
             $pybin $helper "$stage/out/$name" $option && echo "Preview updated; Enter installs it."
           fi;;
    a) nano +16,16 $zhregex;;
    t) (cd "$(dirname $subcleaner)" && $pytestbin -s --disable-warnings -q --tb=no testing.py);;
    g) (cd "$(dirname $subcleaner)" && bash git.sh);;
    f) $pybin2 $convertsub "$file"; analyze;;
    ff) $pybin2 $subprocessing "$file"; analyze;;
    u) read -p "Rename this .srt file as (foreign|zh).(movie|tv).<genre>.year.name: " rename; if [[ ! -z $rename ]]; then rename="$rename.srt"; else rename=$curr_file; fi ; cp "$file" "$(dirname $subcleaner)/sub_tests/good/$rename"; echo "$rename has been added as a test case.";;
    ""|y|Y) install "$stage/out/$name";;
    *) echo "Unknown option '$option'"; echo "${help}";;
  esac
done

