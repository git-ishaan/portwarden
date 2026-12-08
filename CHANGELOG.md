# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-08

### Added
- Initial public release: SwiftBar plugin with system gauges, trend sparklines, slowdown diagnosis, kill suggestions, housekeeping, ports, Docker, battery drain suspects, memory by app and alerts.
- Project names on port rows, from `package.json` or the nearest project folder.
- AI agent tags: servers started by Claude Code, Codex, Gemini CLI and others are tagged, and servers left over after the agent exits are suggested.
- Settings file `~/.config/portwarden/config.json` (⚙️ Settings… in the menu) for limits, editors, extra protected names and extra agents.
- The menu shows PortWarden's own CPU cost per refresh.
- Servers running from a folder you moved to the Trash are suggested to kill.
- `scripts/install.sh`, `scripts/uninstall.sh` and an end-to-end test (`tests/e2e.py`). The installer checks the plugin runs, prints its first line, and makes SwiftBar start at login (`--no-login` to skip).

### Changed
- CPU is measured from `ps` CPU time between refreshes instead of `top -l 2`: about 0.2 s of CPU per refresh instead of about 1.3 s, and the menu no longer waits 2 seconds.

### Fixed
- Python servers (`python3 -m http.server`...) now appear under Ports and count as dev servers, also when Python comes from Xcode.
- "Stop all dev servers" and the duplicates check no longer include AI agents such as Claude Code, which open ports of their own.
- The trend span no longer counts samples from before a long gap (it could show "last 65656m").
- The installer's `.bak` copy is no longer executable, so SwiftBar does not run it as a second plugin.

[Unreleased]: https://github.com/git-ishaan/portwarden/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/git-ishaan/portwarden/releases/tag/v0.1.0
