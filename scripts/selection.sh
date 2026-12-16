#!/usr/bin/env bash
# The saved selection: the tool words and the groups and parts install.sh was given, which `./install.sh --update`
# (scripts/update.sh) installs again after moving the checkout. install.sh adds to it, uninstall.sh takes out what it
# removes. It lives in ${XDG_CONFIG_HOME:-~/.config}/dotagents/installed, one `tool <word>` or `part <word>` per line.
# Usage: selection.sh path
#        selection.sh add <tool> [<group>|<part>...]   (adds the tool word and each word not saved yet)
#        selection.sh tools | parts                    (prints the saved words of that kind, one per line)
#        selection.sh remove <part>...                 (drops each saved part named, and each saved group holding one:
#                                                       the group's other parts are saved in its place)
#        selection.sh drop-tool <tool>
#        selection.sh clear
# A missing file reads as empty. remove reads the groups through scripts/parts.sh.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FILE="${XDG_CONFIG_HOME:-$HOME/.config}/dotagents/installed"

usage() { echo "usage: $0 path | add <tool> [<word>...] | tools | parts | remove <part>... | drop-tool <tool> | clear" >&2; exit 2; }

# Prints the saved words of kind $1.
words() { [ -f "$FILE" ] || return 0; awk -v k="$1" '$1 == k { print $2 }' "$FILE"; }

# Writes the tools on fd 3 and the parts on fd 4 back to the file, each sorted once; an empty selection removes it.
write() {
  local tools parts tmp
  tools="$(sort -u <&3 | sed '/^$/d')"
  parts="$(sort -u <&4 | sed '/^$/d')"
  if [ -z "$tools$parts" ]; then rm -f "$FILE"; return; fi
  mkdir -p "$(dirname "$FILE")"
  tmp="$FILE.tmp.$$"
  {
    echo "# Saved by install.sh: what ./install.sh --update installs again. uninstall.sh takes out what it removes."
    [ -z "$tools" ] || awk '{ print "tool " $0 }' <<<"$tools"
    [ -z "$parts" ] || awk '{ print "part " $0 }' <<<"$parts"
  } >"$tmp"
  mv "$tmp" "$FILE"
}

cmd="${1:-}"
[ $# -eq 0 ] || shift
case "$cmd" in
  path) [ $# -eq 0 ] || usage; echo "$FILE" ;;
  tools) [ $# -eq 0 ] || usage; words tool ;;
  parts) [ $# -eq 0 ] || usage; words part ;;
  add)
    [ $# -ge 1 ] || usage
    tool="$1"
    shift
    write 3< <(words tool; echo "$tool") 4< <(words part; printf '%s\n' "$@")
    ;;
  remove)
    [ $# -ge 1 ] || usage
    [ -f "$FILE" ] || exit 0
    gone="$(printf '%s\n' "$@")"
    list="$(PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" list)"
    kept="$(words part | while IFS= read -r w; do
      grep -qxF "$w" <<<"$gone" && continue
      # A group: kept whole when none of its parts goes, else its parts that stay.
      members="$(awk -F '\t' -v g="$w" '$3 == g { print $1 }' <<<"$list")"
      if [ -z "$members" ] || ! grep -qxF -f <(printf '%s\n' "$gone") <<<"$members"; then
        echo "$w"
      else
        grep -vxF -f <(printf '%s\n' "$gone") <<<"$members" || true
      fi
    done)"
    write 3< <(words tool) 4<<<"$kept"
    ;;
  drop-tool)
    [ $# -eq 1 ] || usage
    write 3< <(words tool | grep -vxF "$1" || true) 4< <(words part)
    ;;
  clear) [ $# -eq 0 ] || usage; rm -f "$FILE" ;;
  *) usage ;;
esac
