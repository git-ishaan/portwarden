# PortWarden

A macOS menu bar watcher for processes, ports and system load: see what's running, why your Mac is slow, and stop the right thing safely.

![PortWarden menu](docs/screenshot.png)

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
- **Suggested to kill**: your own processes using 50%+ CPU, 1.5 GB+ RAM, or idle dev servers (on a port, idle, up 6h+, 300 MB+), with how much RAM/CPU you'd free.
- **Housekeeping**: duplicate dev servers and possible orphans (parent is `launchd`).
- **Ports**: one row per process with ports, CPU and memory. Submenu: open `localhost:PORT`, open the folder in Finder or your editor, command line, parent, uptime, Kill / Force kill.
- **Stop all dev servers**: one button, one confirmation listing exactly what stops. Skips browsers, GUI apps and databases.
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

Installer flags: `--plugin-dir PATH`, `--no-launch`, `--version TAG`, `--help`. It never uses `sudo`, keeps a `.bak` of an existing plugin, and is safe to re-run. If SwiftBar is missing it uses Homebrew (when writable) or downloads it from GitHub into `~/Applications`, leaving Gatekeeper's quarantine in place.

**First run:** within about 10 seconds a `⚡ N · M` item appears in the menu bar. Click it to explore. Hover any row for details and kill/quit actions.

## Safety

- Only **your own** processes are listed or killable.
- A built-in protected list (WindowServer, Finder, Dock, launchd, kernel_task, SwiftBar itself, and others) is **hidden and blocked**.
- It never offers to kill itself or its parent chain.
- Every kill, quit, container stop and "stop all" shows a confirmation dialog that **defaults to Cancel**.
- The safety check is **re-run at click time** (protects against PID reuse).
- "Quit" is graceful (the app can ask to save). Kill is SIGTERM. Force kill is SIGKILL and is labelled as such.
- No `sudo`. **No network access from the plugin** (it only uses `urllib.parse` for quoting). State is a local JSON file at `~/.cache/portwarden/state.json`. No telemetry.

## Known limitations

- Developed and tested by one person on **macOS 27 (beta), Apple Silicon**. Other versions and Intel Macs are untested; please report issues.
- **Per-process energy impact is not shown.** It was unreliable from `top`, so "battery drain suspects" uses CPU per app as a proxy.
- **Memory %** comes from `memory_pressure` (free percentage) and won't exactly match Activity Monitor's "Memory Used". Per-app memory sums RSS and can double-count shared memory.
- **Disk free** can differ from Finder because of purgeable space.
- **Heat/throttling** from `pmset -g therm` can be empty on Apple Silicon, so "ok" may mean "no data".
- Only **TCP listeners** are shown.
- Needs `python3`. A fresh Mac may need `xcode-select --install` first.
- Each refresh takes about 2 seconds (it samples `top` twice).

## Configuration

Everything lives in one file: `portwarden.10s.py` in your SwiftBar plugin folder.

- **Refresh rate**: rename the file, e.g. `portwarden.30s.py` or `portwarden.1m.py`.
- **Alerts**: toggle at the bottom of the menu.
- **Editors** tried by "Open in editor": the `EDITORS` list near the top.
- **Protected processes/apps**: `PROTECTED` and `PROTECTED_APPS`. Databases skipped by "Stop all": `DB_KEEP`.

Re-running the installer overwrites your edits (a `.bak` is kept).

## Troubleshooting

- **Icon not showing**: the menu bar may be full or hidden behind the notch. Quit another menu bar app.
- **`python3` missing**: run `xcode-select --install`, then re-run the installer.
- **`/opt/homebrew is not writable`**: use the ZIP method (B); the installer will download SwiftBar directly.
- **"SwiftBar can't be opened"**: right-click SwiftBar in Applications, choose Open.
- **Plugin folder in `~/Documents` shows nothing**: grant SwiftBar access in System Settings → Privacy & Security → Files and Folders, or move the folder (the installer defaults to `~/swiftbar-plugins`).
- **No notifications**: System Settings → Notifications → allow "Script Editor".
- **See errors**: run the plugin directly in Terminal: `~/swiftbar-plugins/portwarden.10s.py`.

## Uninstall

```bash
curl -fsSL https://raw.githubusercontent.com/git-ishaan/portwarden/main/scripts/uninstall.sh | bash
```
or `bash scripts/uninstall.sh` from a checkout. It removes the plugin (and `.bak`), asks before removing `~/.cache/portwarden/`, and leaves SwiftBar installed (`brew uninstall --cask swiftbar` or drag it to the Trash).

## Contributing, license, credits

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed, see [LICENSE](LICENSE). Runs on [SwiftBar](https://github.com/swiftbar/SwiftBar).
