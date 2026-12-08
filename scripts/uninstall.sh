#!/usr/bin/env bash
# PortWarden uninstaller: removes the plugin, asks before removing its cache and settings. Leaves SwiftBar alone.
set -euo pipefail

PLUGIN="portwarden.10s.py"
CACHE="$HOME/.cache/portwarden"      # history and alert on/off
CONFIG="$HOME/.config/portwarden"    # your settings
AGENT="$HOME/Library/LaunchAgents/io.github.git-ishaan.portwarden.swiftbar.plist"  # starts SwiftBar at login

say() { printf '==> %s\n' "$*"; }

main() {
  [[ "$(id -u)" -ne 0 ]] || { echo "Error: do not run this with sudo." >&2; exit 1; }

  local dir found=0
  dir="$(defaults read com.ameba.SwiftBar PluginDirectory 2>/dev/null || true)"
  for d in "$dir" "$HOME/swiftbar-plugins"; do
    [[ -n "$d" ]] || continue
    for f in "$d/$PLUGIN" "$d/$PLUGIN.bak"; do
      if [[ -f "$f" ]]; then
        rm -f "$f"
        say "Removed $f"
        found=1
      fi
    done
  done
  [[ "$found" -eq 1 ]] || say "Plugin file not found, nothing to remove"

  if [[ -f "$AGENT" ]]; then
    launchctl bootout "gui/$(id -u)" "$AGENT" 2>/dev/null || true
    rm -f "$AGENT"
    say "SwiftBar will no longer start at login (removed $AGENT)"
  fi

  local d ans
  for d in "$CACHE" "$CONFIG"; do
    [[ -d "$d" ]] || continue
    ans=""
    # Read from the terminal so this also works under `curl | bash`
    { read -r -p "Remove $d? [y/N] " ans </dev/tty; } 2>/dev/null || true
    if [[ "$ans" =~ ^[Yy] ]]; then
      rm -rf "$d"
      say "Removed $d"
    else
      say "Kept $d"
    fi
  done

  say "Done. SwiftBar was left installed. To remove it: brew uninstall --cask swiftbar, or drag SwiftBar.app to the Trash."
}

main "$@"
