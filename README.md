# PortWarden

A macOS menu bar watcher for processes, ports and system load: see what's running, why your Mac is slow, and stop the right thing safely.

<!-- Screenshot coming soon: ![PortWarden menu](docs/screenshot.png) -->

## About this project

> **This is a hobby project.** I built it in about two hours to fix my own problem, so please treat it that way: it works on my machine, it has not been through a formal test cycle, and there is no warranty.
>
> I'm a power user. I run multiple AI agents, a pile of terminals, and lots of local dev servers at the same time. Projects keep running in the background long after I'm done with them, quietly eating CPU, RAM and ports until my Mac slows to a crawl. Figuring out *what* to stop, without killing something important, was slow guesswork.
>
> So I made a menu bar tool to **track** what's running, **spectate** why the machine is slow, and **kill** the right things safely. It solved my problem in about 20 seconds, so I'm sharing it in case it helps you too. Issues and PRs are welcome, but expect hobby-project response times.

## What it shows

- **Menu bar title** `⚡ 10% · 13`: CPU and listening-port count. Turns orange or red only when something is wrong.
- **System gauges**: CPU (cores, load), memory (pressure), swap, disk, battery, heat throttling, plus CPU/memory sparklines.
- **What's slowing you down**: a plain-language diagnosis ranked by severity, naming the culprit. Knows common macOS system tasks (Spotlight, Time Machine, ...).
- **Suggested to kill**: your own processes using 50%+ CPU, 1.5 GB+ RAM, idle dev servers (on a port, idle, up 6h+, 300 MB+), servers left over from an AI agent session that has ended, or servers whose folder you moved to the Trash, with how much RAM/CPU you'd free. All limits can be changed in Settings.
- **Housekeeping**: duplicate dev servers and possible orphans (parent is `launchd`).
- **Ports**: one row per process with its project name (from `package.json`, or the folder with `pyproject.toml`, `Cargo.toml`, `go.mod`, `.git`...), ports, CPU and memory. Submenu: open `localhost:PORT`, open the folder in Finder or your editor, command line, parent, uptime, Kill / Force kill.
- **AI agents**: servers started by Claude Code, Codex, Gemini CLI, Aider, opencode, Cursor Agent, Amp, Copilot CLI, Qwen Code or Goose are tagged `🤖 Claude Code`. The tag stays after the agent exits, marked `(ended)`, so you can spot what a finished session left running. Add your own agents in Settings.
- **Stop all dev servers**: one button, one confirmation listing exactly what stops. Skips browsers, GUI apps, databases and the AI agents themselves (they open ports too).
- **Docker**: running containers with CPU and memory; Stop and Restart. Only shown when Docker is running.
- **Battery drain suspects** (when unplugged) and **memory by app**, with graceful Quit.
- **Alerts**: macOS notifications for sustained high CPU, low battery, full disk, critical memory pressure and heat throttling, with cooldowns. Toggle in the menu.

## Install

**A. One command (fastest)**
```bash
curl -fsSL https://raw.githubusercontent.com/git-ishaan/portwarden/main/scripts/install.sh | bash
```
Prefer to read it first?
```bash
curl -fsSL https://raw.githubusercontent.com/git-ishaan/portwarden/main/scripts/install.sh -o install.sh
less install.sh
bash install.sh
```

**B. Download the ZIP** (no curl-pipe, works when browsers or brew give you trouble)
1. Go to the [Releases](https://github.com/git-ishaan/portwarden/releases) page, download `portwarden-vX.Y.Z.zip`.
2. Unzip, open Terminal in the folder, run `bash scripts/install.sh`.

**C. Clone**
```bash
git clone https://github.com/git-ishaan/portwarden.git && cd portwarden && bash scripts/install.sh
```

**D. Homebrew** (coming later)
```bash
brew tap git-ishaan/tap && brew install portwarden && portwarden-setup
```
Homebrew must be writable by your user; otherwise use method B.

**E. Manual**
1. Install [SwiftBar](https://github.com/swiftbar/SwiftBar).
2. Copy `plugin/portwarden.10s.py` into your SwiftBar plugin folder.
3. `chmod +x` it, then refresh SwiftBar from its menu.

Installer flags: `--plugin-dir PATH`, `--no-launch`, `--no-login`, `--version TAG`, `--help`. It never uses `sudo`, keeps a `.bak` of an existing plugin, and is safe to re-run. It runs the plugin once and prints its first line (`PortWarden works: ⚡ 12% · 6`), so you know it works even if the menu bar icon is hidden. It also makes SwiftBar start at login with a small LaunchAgent in `~/Library/LaunchAgents` (skip with `--no-login`); macOS may show a one-time "Login item added" notice. If SwiftBar is missing it uses Homebrew (when writable) or downloads it from GitHub into `~/Applications`, leaving Gatekeeper's quarantine in place.

**First run:** macOS asks once whether to open SwiftBar, because it was downloaded from the internet: click Open. Within about 10 seconds a `⚡ N · M` item appears in the menu bar. Click it to explore. Hover any row for details and kill/quit actions.

## Safety

- Only **your own** processes are listed or killable.
- A built-in protected list (WindowServer, Finder, Dock, launchd, kernel_task, SwiftBar itself, and others) is **hidden and blocked**.
- It never offers to kill itself or its parent chain.
- Every kill, quit, container stop and "stop all" shows a confirmation dialog that **defaults to Cancel**.
- The safety check is **re-run at click time** (protects against PID reuse).
- "Quit" is graceful (the app can ask to save). Kill is SIGTERM. Force kill is SIGKILL and is labelled as such.
- No `sudo`. **No network access from the plugin** (it only uses `urllib.parse` for quoting). State is a local JSON file at `~/.cache/portwarden/state.json`. No telemetry.

## Known limitations

- Developed and tested by one person on **macOS 27.2, Apple Silicon**. Other versions and Intel Macs are untested; please report issues.
- **Per-process energy impact is not shown.** It was unreliable from `top`, so "battery drain suspects" uses CPU per app as a proxy.
- **Memory %** comes from `memory_pressure` (free percentage) and won't exactly match Activity Monitor's "Memory Used". Per-app memory sums RSS and can double-count shared memory.
- **Disk free** can differ from Finder because of purgeable space.
- **Heat/throttling** from `pmset -g therm` can be empty on Apple Silicon, so "ok" may mean "no data".
- Only **TCP listeners** are shown.
- Needs `python3`. A fresh Mac may need `xcode-select --install` first.
- CPU is measured between two refreshes from `ps` CPU time, which costs about 0.2 s of CPU per refresh (shown at the bottom of the menu). The first refresh after a long gap or sleep takes its own 1-second sample.
- AI agent tags come from the process tree (which agent command started the server). A server whose agent had already exited before PortWarden first saw it can't be tagged.

## Configuration

Click **⚙️ Settings…** at the bottom of the menu. It creates `~/.config/portwarden/config.json` with every setting and its default, and opens it in your text editor. Delete a line to go back to its default. Reinstalling or updating never touches this file. If a value is wrong, the menu shows a `🟠 Settings file` line and uses the default.

| Setting | Default | What it does |
|---|---|---|
| `editors` | Cursor, VS Code, Zed, Antigravity, Sublime Text | Tried in order by "Open in editor" |
| `extra_protected` | `[]` | Process names to hide and never kill (added to the built-in list, which can't be shortened) |
| `extra_protected_apps` | `[]` | App names to hide and never quit |
| `keep_running` | `[]` | Extra names that "Stop all dev servers" skips (databases are already skipped) |
| `agents` | `{}` | Extra AI agents, command name to label, e.g. `{"myagent": "My Agent"}` |
| `suggest_cpu_percent` | `50` | Suggest killing a process above this CPU |
| `suggest_ram_gb` | `1.5` | ...or above this much RAM |
| `idle_server_hours` / `idle_server_mb` | `6` / `300` | ...or an idle server up this long and this big |
| `leftover_minutes` | `30` | Suggest an idle server whose AI agent session ended at least this long ago |
| `alert_cpu_percent` / `alert_cpu_minutes` | `85` / `2` | Notify when CPU stays this high this long |
| `alert_battery_percent` | `15` | Notify below this charge when unplugged |
| `alert_disk_percent` | `92` | Notify when the disk is this full |

- **Refresh rate**: rename the plugin file, e.g. `portwarden.30s.py` or `portwarden.1m.py`.
- **Alerts**: toggle at the bottom of the menu.

## Troubleshooting

- **Icon not showing**: the menu bar may be full or hidden behind the notch. Hold ⌘ and drag other icons away, or quit another menu bar app.
- **Gone after a restart**: SwiftBar didn't start at login. Re-run the installer without `--no-login`, or turn on "Launch at Login" in SwiftBar's preferences.
- **`python3` missing**: run `xcode-select --install`, then re-run the installer.
- **`/opt/homebrew is not writable`**: use the ZIP method (B); the installer will download SwiftBar directly.
- **"SwiftBar can't be opened"**: right-click SwiftBar in Applications, choose Open.
- **Plugin folder in `~/Documents` shows nothing**: grant SwiftBar access in System Settings → Privacy & Security → Files and Folders, or move the folder (the installer defaults to `~/swiftbar-plugins`).
- **No notifications**: System Settings → Notifications → allow "Script Editor".
- **macOS asks whether SwiftBar may access a folder** (Documents, Desktop...): PortWarden looks for `package.json` and similar files in your dev servers' folders to name them. Allow it, or deny it and the folder name is used instead.
- **See errors**: run the plugin directly in Terminal: `~/swiftbar-plugins/portwarden.10s.py`.

## Uninstall

```bash
curl -fsSL https://raw.githubusercontent.com/git-ishaan/portwarden/main/scripts/uninstall.sh | bash
```
or `bash scripts/uninstall.sh` from a checkout. It removes the plugin (and `.bak`) and the start-at-login agent, asks before removing `~/.cache/portwarden/` and your settings in `~/.config/portwarden/`, and leaves SwiftBar installed (`brew uninstall --cask swiftbar` or drag it to the Trash).

## Contributing, license, credits

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed, see [LICENSE](LICENSE). Runs on [SwiftBar](https://github.com/swiftbar/SwiftBar).
