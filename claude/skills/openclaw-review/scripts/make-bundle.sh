#!/usr/bin/env bash
# Build a review bundle (a snapshot) from a git repo, ready to copy into OpenClaw.
#
# Usage: make-bundle.sh <repo-dir> <out-dir> [--base <ref>] [--max-kb N]
#   default target : uncommitted work, i.e. `git diff HEAD` plus untracked files
#   --base <ref>   : committed work, i.e. `git diff <ref>...HEAD`
#   --max-kb N     : refuse bundles larger than N KB in total (default 400)
#
# Out dir layout:
#   diff.patch   unified diff of the change
#   files/<path> full NEW content of each changed text file (per-file cap 200 KB)
#   rules.md     repo-root CLAUDE.md / AGENTS.md / CONTRIBUTING.md, if present
#   MANIFEST.txt file list with sizes
#
# Safety: secret-looking files are skipped and listed; if file CONTENT looks like a
# credential the script aborts and prints file:line only (never the value).
# Exit codes: 0 ok, 1 usage/empty, 2 secret found, 3 too large.
set -euo pipefail

repo=${1:?usage: make-bundle.sh <repo-dir> <out-dir> [--base <ref>] [--max-kb N]}
out=${2:?out dir}
shift 2
base=""; max_kb=400
while [ $# -gt 0 ]; do
  case "$1" in
    --base) shift; base=${1:?} ;;
    --max-kb) shift; max_kb=${1:?} ;;
    *) echo "unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done

git -C "$repo" rev-parse --git-dir >/dev/null 2>&1 || { echo "not a git repo: $repo" >&2; exit 1; }
[ -e "$out" ] && { echo "out dir exists, refusing to reuse: $out" >&2; exit 1; }
mkdir -p "$out/files"

if [ -n "$base" ]; then
  git -C "$repo" diff --no-color "$base...HEAD" > "$out/diff.patch"
  changed=$(git -C "$repo" diff --name-only --diff-filter=AMR "$base...HEAD")
  head_ref=HEAD
else
  git -C "$repo" diff --no-color HEAD > "$out/diff.patch"
  untracked=$(git -C "$repo" ls-files --others --exclude-standard)
  # Untracked files have no diff; append them as new-file patches so the diff is complete.
  while IFS= read -r f; do
    [ -n "$f" ] && [ -f "$repo/$f" ] && git -C "$repo" diff --no-color --no-index -- /dev/null "$f" >> "$out/diff.patch" 2>/dev/null || true
  done <<< "$untracked"
  changed=$( { git -C "$repo" diff --name-only --diff-filter=AMR HEAD; printf '%s\n' "$untracked"; } | sed '/^$/d' | sort -u)
  head_ref=""
fi

[ -s "$out/diff.patch" ] || { echo "empty diff, nothing to review" >&2; rm -rf "$out"; exit 1; }

skip_re='(^|/)(\.env(\..*)?|.*\.(pem|key|p12|pfx|keystore)|id_(rsa|ed25519|ecdsa)(\.pub)?|.*secret.*|credentials(\..*)?|.*\.sqlite3?)$'
: > "$out/MANIFEST.txt"
skipped=""
while IFS= read -r f; do
  [ -n "$f" ] || continue
  if printf '%s' "$f" | grep -Eqi "$skip_re"; then skipped="$skipped $f"; continue; fi
  mkdir -p "$out/files/$(dirname "$f")"
  if [ -n "$head_ref" ]; then
    git -C "$repo" show "$head_ref:$f" > "$out/files/$f" 2>/dev/null || continue
  else
    [ -f "$repo/$f" ] || continue
    cp "$repo/$f" "$out/files/$f"
  fi
  # Binary or oversized files are dropped (their hunks stay in diff.patch if text).
  if grep -Iq . "$out/files/$f" 2>/dev/null || [ ! -s "$out/files/$f" ]; then :; else rm -f "$out/files/$f"; continue; fi
  if [ "$(wc -c < "$out/files/$f")" -gt 204800 ]; then rm -f "$out/files/$f"; echo "$f (too big, diff only)" >> "$out/MANIFEST.txt"; continue; fi
  printf '%8s  %s\n' "$(wc -c < "$out/files/$f")" "$f" >> "$out/MANIFEST.txt"
done <<< "$changed"
[ -n "$skipped" ] && printf 'SKIPPED (secret-like names):%s\n' "$skipped" | tee -a "$out/MANIFEST.txt" >&2

# Content scan: report file:line only, never the matched text.
pat='AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[abprs]-[0-9A-Za-z-]{10,}|gh[pousr]_[0-9A-Za-z]{30,}|sk-[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}'
hits=$(grep -rEnI -e "$pat" "$out/diff.patch" "$out/files" 2>/dev/null | cut -d: -f1,2 || true)
if [ -n "$hits" ]; then
  echo "ABORT: credential-like content at (file:line):" >&2
  printf '%s\n' "$hits" | sed "s#^$out/##" >&2
  rm -rf "$out"
  exit 2
fi

: > "$out/rules.md"
for r in CLAUDE.md AGENTS.md CONTRIBUTING.md; do
  root=$(git -C "$repo" rev-parse --show-toplevel)
  [ -f "$root/$r" ] && { printf '# %s\n\n' "$r"; cat "$root/$r"; printf '\n\n'; } >> "$out/rules.md"
done

total_kb=$(du -sk "$out" | cut -f1)
if [ "$total_kb" -gt "$max_kb" ]; then
  echo "bundle is ${total_kb} KB, over the ${max_kb} KB limit. Split the review by directory or raise --max-kb." >&2
  rm -rf "$out"
  exit 3
fi
echo "bundle=$out files=$(grep -c . "$out/MANIFEST.txt") diff_lines=$(wc -l < "$out/diff.patch") total_kb=$total_kb"
