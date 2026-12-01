#!/usr/bin/env bash
set -euo pipefail

# Safe installer for the user's own machine. No changes unless --apply.
mode="${1:---check}"
if [[ "$mode" != "--check" && "$mode" != "--apply" ]]; then
  echo "Usage: $0 [--check | --apply]" >&2
  exit 2
fi

src_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
root="${GEMINI_HOME:-$HOME/.gemini}"
files=("GEMINI.md" "AGENTS.md" "config/rules/swarm-model-routing.md")
for rel in "${files[@]}"; do
  [[ -f "$src_dir/$rel" ]] || { echo "Missing bundle file: $src_dir/$rel" >&2; exit 1; }
done

echo "Target: $root"
echo "Files to replace (after backup):"
for rel in "${files[@]}"; do
  if [[ -e "$root/$rel" ]]; then
    echo "  EXISTS: $root/$rel"
  else
    echo "  NEW:    $root/$rel"
  fi
done

echo "Other rules to inspect for competing model-routing instructions:"
if [[ -d "$root/config/rules" ]]; then
  find "$root/config/rules" -maxdepth 1 -type f -name '*.md' ! -name 'swarm-model-routing.md' -print | sort
fi
if [[ "$mode" == "--check" ]]; then
  echo "DRY RUN ONLY. No files changed. Run '$0 --apply' to back up and install."
  exit 0
fi

mkdir -p "$root" "$root/config/rules" "$root/backups"
backup_dir="$(mktemp -d "$root/backups/antigravity-rules-$(date +%Y%m%d-%H%M%S)-XXXXXX")"
for rel in "${files[@]}"; do
  if [[ -e "$root/$rel" ]]; then
    mkdir -p "$backup_dir/$(dirname -- "$rel")"
    cp -p -- "$root/$rel" "$backup_dir/$rel"
  fi
done

for rel in "${files[@]}"; do
  # Copy into a destination-local temporary file, then atomically rename.
  dst="$root/$rel"
  tmp="$(mktemp "$(dirname "$dst")/.policy-install-XXXXXX")"
  cp -- "$src_dir/$rel" "$tmp"
  chmod 0644 "$tmp"
  mv -f -- "$tmp" "$dst"
done

printf '%s\n' "$backup_dir" > "$root/.last-antigravity-rules-backup"
echo "Installed three files. Your previous local versions were backed up to:"
echo "$backup_dir"
echo "Other existing global/project rules were NOT changed. Inspect any conflicts manually."
echo "Rollback: copy the backed-up versions back to the same paths after reviewing them."
