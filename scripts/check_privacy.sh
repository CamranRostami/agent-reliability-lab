#!/usr/bin/env bash
# Scan tracked files for things that must never be published.
#   bash scripts/check_privacy.sh [REPO_DIR]
# Generic checks: personal email addresses (anything except example.* and GitHub noreply), local home paths,
# API-key-looking strings. Extra patterns, one per line, are read from $ARL_PRIVATE_PATTERNS
# (default ~/.config/arl/private-patterns.txt). That file lives outside the repo; hits against it are reported
# by location only, so the patterns themselves never appear in output or in any tracked file.
set -euo pipefail
repo="${1:-$(git rev-parse --show-toplevel)}"
private="${ARL_PRIVATE_PATTERNS:-$HOME/.config/arl/private-patterns.txt}"
cd "$repo"
status=0
files=()
while IFS= read -r -d '' f; do
  [[ -f "$f" ]] && files+=("$f")
done < <(git ls-files -z --cached --others --exclude-standard)
[[ ${#files[@]} -eq 0 ]] && { echo "privacy scan: no files"; exit 0; }

emails=$(grep -HnIoE '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' "${files[@]}" 2>/dev/null \
  | grep -vE '@example\.(com|org|net)$|@users\.noreply\.github\.com$|^[^:]+:[0-9]+:noreply@anthropic\.com$' || true)
if [[ -n "$emails" ]]; then echo "personal email address:"; echo "$emails"; status=1; fi

paths=$(grep -HnIE '/Users/[A-Za-z]|/home/[a-z]+/' "${files[@]}" 2>/dev/null | grep -v '^scripts/check_privacy.sh:' || true)
if [[ -n "$paths" ]]; then echo "local home path:"; echo "$paths" | cut -c1-160; status=1; fi

keys=$(grep -HnIE 'sk-ant-[A-Za-z0-9]' "${files[@]}" 2>/dev/null | grep -v '^scripts/check_privacy.sh:' || true)
if [[ -n "$keys" ]]; then echo "API key pattern:"; echo "$keys" | cut -d: -f1,2; status=1; fi

if [[ -f "$private" ]]; then
  hits=$(grep -HnIiF -f <(grep -v '^[[:space:]]*$' "$private") "${files[@]}" 2>/dev/null | cut -d: -f1,2 || true)
  if [[ -n "$hits" ]]; then echo "matches a private pattern (location only):"; echo "$hits"; status=1; fi
fi

[[ $status -eq 0 ]] && echo "privacy scan: clean (${#files[@]} files)"
exit $status
