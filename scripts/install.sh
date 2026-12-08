#!/usr/bin/env bash
# PortWarden installer: puts the plugin into SwiftBar. No sudo, everything under $HOME.
set -euo pipefail

REPO="git-ishaan/portwarden"
NAME="portwarden"
PLUGIN="$NAME.10s.py"

say() { printf '==> %s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: install.sh [--plugin-dir PATH] [--no-launch] [--version TAG] [--help]

  --plugin-dir PATH  SwiftBar plugin folder to use if SwiftBar has none set
                     (default: ~/swiftbar-plugins)
  --no-launch        do not open SwiftBar at the end
  --version TAG      install the plugin from this tag (default: latest tag, else main)
  --help             show this help
EOF
}

find_plugin() {
  # Next to the script: repo checkout, release ZIP or Homebrew pkgshare
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)" || here=""
  for f in "$here/../plugin/$PLUGIN" "$here/$PLUGIN" "$here/../$PLUGIN"; do
    if [[ -n "$here" && -f "$f" ]]; then
      SRC="$f"
      return
    fi
  done

  local ref="$VERSION"
  if [[ -z "$ref" ]]; then
    ref="$(curl -fsSL "https://api.github.com/repos/$REPO/tags" 2>/dev/null \
      | sed -n 's/.*"name": *"\([^"]*\)".*/\1/p' | head -n 1 || true)"
    ref="${ref:-main}"
  fi
  SRC="$TMP/$PLUGIN"
  say "Downloading plugin ($ref)"
  curl -fsSL "https://raw.githubusercontent.com/$REPO/$ref/plugin/$PLUGIN" -o "$SRC" \
    || die "could not download the plugin. Download the ZIP from https://github.com/$REPO/releases and run scripts/install.sh from it."
}

check_python() {
  if ! xcode-select -p >/dev/null 2>&1 || ! python3 -c 'pass' >/dev/null 2>&1; then
    printf 'python3 / Xcode Command Line Tools are missing.\nRun: xcode-select --install\nthen re-run this installer.\n' >&2
    exit 1
  fi
  say "python3 found: $(python3 --version 2>&1)"
}

manual_swiftbar() {
  die "could not install SwiftBar automatically. Install it from https://github.com/swiftbar/SwiftBar/releases (move it to Applications), then re-run this installer."
}

find_swiftbar() {
  for d in /Applications "$HOME/Applications"; do
    if [[ -d "$d/SwiftBar.app" ]]; then
      say "SwiftBar found in $d"
      return
    fi
  done

  if command -v brew >/dev/null 2>&1 && [[ -w "$(brew --prefix)" ]]; then
    say "Installing SwiftBar with Homebrew"
    brew install --cask swiftbar || manual_swiftbar
    return
  fi

  say "Downloading SwiftBar from GitHub"
  local json url
  json="$(curl -fsSL https://api.github.com/repos/swiftbar/SwiftBar/releases/latest 2>/dev/null)" || manual_swiftbar
  url="$(printf '%s\n' "$json" | sed -n 's/.*"browser_download_url": *"\([^"]*\.zip\)".*/\1/p' | head -n 1)"
  [[ -n "$url" ]] || url="$(printf '%s\n' "$json" | sed -n 's/.*"browser_download_url": *"\([^"]*\.dmg\)".*/\1/p' | head -n 1)"
  [[ -n "$url" ]] || manual_swiftbar

  mkdir -p "$HOME/Applications"
  if [[ "$url" == *.zip ]]; then
    curl -fsSL "$url" -o "$TMP/swiftbar.zip" || manual_swiftbar
    ditto -x -k "$TMP/swiftbar.zip" "$TMP/sb" || manual_swiftbar
  else
    curl -fsSL "$url" -o "$TMP/swiftbar.dmg" || manual_swiftbar
    mkdir -p "$TMP/sb" "$TMP/mnt"
    hdiutil attach -nobrowse -quiet -mountpoint "$TMP/mnt" "$TMP/swiftbar.dmg" || manual_swiftbar
    cp -R "$TMP/mnt/SwiftBar.app" "$TMP/sb/" || true
    hdiutil detach -quiet "$TMP/mnt" || true
  fi
  [[ -d "$TMP/sb/SwiftBar.app" ]] || manual_swiftbar
  # Quarantine is left in place on purpose: Gatekeeper may ask you to approve the first launch.
  mv "$TMP/sb/SwiftBar.app" "$HOME/Applications/"
  say "SwiftBar installed to ~/Applications (if macOS blocks it: right-click SwiftBar, Open)"
}

plugin_dir() {
  local cur
  cur="$(defaults read com.ameba.SwiftBar PluginDirectory 2>/dev/null || true)"
  if [[ -n "$cur" ]]; then
    DIR="$cur"
    say "Using SwiftBar plugin folder: $DIR"
  else
    DIR="${DIR:-$HOME/swiftbar-plugins}"
    defaults write com.ameba.SwiftBar PluginDirectory -string "$DIR"
    say "Set SwiftBar plugin folder: $DIR"
  fi
  mkdir -p "$DIR" || die "could not create $DIR"
}

copy_plugin() {
  local dest="$DIR/$PLUGIN"
  if [[ -f "$dest" ]]; then
    # not executable, so SwiftBar does not run the backup as a second plugin
    cp "$dest" "$dest.bak" && chmod -x "$dest.bak"
    say "Backed up existing plugin to $PLUGIN.bak"
  fi
  if ! { cp "$SRC" "$dest.tmp" && chmod +x "$dest.tmp" && mv "$dest.tmp" "$dest"; }; then
    die "could not copy the plugin to $dest"
  fi
  say "Installed $dest"
}

main() {
  DIR=""
  LAUNCH=1
  VERSION=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --plugin-dir) [[ $# -ge 2 ]] || die "--plugin-dir needs a path"; DIR="$2"; shift 2 ;;
      --no-launch) LAUNCH=0; shift ;;
      --version) [[ $# -ge 2 ]] || die "--version needs a tag"; VERSION="$2"; shift 2 ;;
      -h|--help) usage; exit 0 ;;
      *) usage >&2; die "unknown option: $1" ;;
    esac
  done

  [[ "$(uname)" == "Darwin" ]] || die "PortWarden is macOS only."
  [[ "$(id -u)" -ne 0 ]] || die "do not run this with sudo."

  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT

  check_python
  find_plugin
  find_swiftbar
  plugin_dir
  copy_plugin

  if [[ "$LAUNCH" -eq 1 ]]; then
    say "Launching SwiftBar"
    open -a SwiftBar || say "Could not open SwiftBar, open it from Applications"
    sleep 2
    say "Within ~10 seconds you should see '⚡ N · M' in the menu bar (CPU % · listening ports)."
  fi

  cat <<EOF

Next steps
  Refresh rate:  rename the file, e.g. $NAME.10s.py -> $NAME.30s.py
  Alerts:        turn on/off from the bottom of the menu
  Settings:      click "Settings…" in the menu (~/.config/portwarden/config.json)
  Plugin file:   $DIR/$PLUGIN
  Uninstall:     curl -fsSL https://raw.githubusercontent.com/$REPO/main/scripts/uninstall.sh | bash
EOF
}

main "$@"
