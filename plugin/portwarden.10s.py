#!/usr/bin/env python3
# <swiftbar.title>PortWarden</swiftbar.title>
# <swiftbar.version>v0.1.0</swiftbar.version>
# <swiftbar.author>git-ishaan</swiftbar.author>
# <swiftbar.author.github>git-ishaan</swiftbar.author.github>
# <swiftbar.desc>See and safely stop processes, ports, dev servers and Docker containers; diagnose what slows your Mac down.</swiftbar.desc>
# <swiftbar.dependencies>python3</swiftbar.dependencies>
# <swiftbar.hideAbout>true</swiftbar.hideAbout>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisableWorkflow>true</swiftbar.hideDisableWorkflow>
import subprocess, os, sys, re, signal, shutil, json, time, resource
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote

# SwiftBar launches plugins with a minimal PATH, so add the usual tool locations
os.environ["PATH"] = ":".join([
    "/opt/homebrew/bin", "/usr/local/bin",
    "/Applications/Docker.app/Contents/Resources/bin",
    "/usr/bin", "/bin", "/usr/sbin", "/sbin", os.environ.get("PATH", "")])

HOME = os.path.expanduser("~")
ME = os.getuid()
SELF = os.path.abspath(__file__)
STATE = os.path.join(HOME, ".cache", "portwarden", "state.json")
CONFIG = os.path.join(HOME, ".config", "portwarden", "config.json")
DOCKER = shutil.which("docker")

PROTECTED = {
    "kernel_task", "WindowServer", "launchd", "loginwindow", "Finder", "Dock",
    "SystemUIServer", "ControlCenter", "NotificationCenter", "coreservicesd",
    "mds", "mds_stores", "mdworker_shared", "cfprefsd", "distnoted", "hidd",
    "powerd", "configd", "UserEventAgent", "securityd", "trustd",
    "opendirectoryd", "diskarbitrationd", "fseventsd", "notifyd", "syslogd",
    "logd", "coreauthd", "lsd", "pboard", "SwiftBar", "universalaccessd",
    "WindowManager", "Spotlight", "sharingd", "bluetoothd", "airportd",
    "usernoted", "UIKitSystem", "corespeechd", "audioaccessoryd", "coreaudiod",
    "systemstats", "thermalmonitord", "runningboardd", "amfid", "tccd",
}
PROTECTED_APPS = {"Finder", "SwiftBar", "Dock", "System Settings", "loginwindow"}
# short-lived tools this plugin runs (the plugin itself is excluded by its parent chain)
IGNORE = {"top", "ps", "lsof", "osascript", "docker",
          "memory_pressure", "pmset", "sysctl", "vm_stat"}
# data stores / services that "Stop all dev servers" should never touch
DB_KEEP = {"mongod", "postgres", "redis-server", "mysqld", "mariadbd",
           "memcached", "nginx", "httpd", "ollama"}
EDITORS = ["Cursor", "Visual Studio Code", "Zed", "Antigravity", "Sublime Text"]
HINTS = {
    "mds": "Spotlight indexing", "mds_stores": "Spotlight indexing",
    "mdworker_shared": "Spotlight indexing",
    "spotlightknowledged": "Spotlight / Siri knowledge sync",
    "photoanalysisd": "Photos library analysis", "backupd": "Time Machine backup",
    "mobileassetd": "macOS downloading assets or updates",
    "softwareupdated": "macOS software update",
    "modelcatalogd": "macOS model catalog sync",
    "WindowServer": "heavy graphics: many windows, animations or an external display",
    "kernel_task": "macOS cooling the CPU (heat) or a driver issue",
}
# AI coding agents, by command name; a process started under one of these gets tagged
AGENTS = {
    "claude": "Claude Code", "codex": "Codex", "gemini": "Gemini CLI",
    "aider": "Aider", "opencode": "opencode", "cursor-agent": "Cursor Agent",
    "amp": "Amp", "copilot": "Copilot CLI", "qwen": "Qwen Code", "goose": "Goose",
}
INTERPRETERS = ("node", "bun", "deno", "python", "ruby")
# files that mark the root of a project, for naming dev servers
MARKERS = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "Gemfile",
           "pom.xml", "build.gradle", "deno.json", "composer.json", ".git")

# Settings file: every key is optional, defaults below. Lists of protected names
# can only add to the built-in ones, never remove them.
DEFAULTS = {
    "editors": EDITORS,
    "extra_protected": [],
    "extra_protected_apps": [],
    "keep_running": [],
    "agents": {},
    "suggest_cpu_percent": 50,
    "suggest_ram_gb": 1.5,
    "idle_server_hours": 6,
    "idle_server_mb": 300,
    "leftover_minutes": 30,
    "alert_cpu_percent": 85,
    "alert_cpu_minutes": 2,
    "alert_battery_percent": 15,
    "alert_disk_percent": 92,
}


def load_config():
    """Returns (settings, problems). A bad file or value never breaks the menu."""
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG) as f:
            user = json.load(f)
    except FileNotFoundError:
        return cfg, []
    except Exception as e:
        return cfg, [f"could not read it ({type(e).__name__}), using defaults"]
    if not isinstance(user, dict):
        return cfg, ["it must be a JSON object, using defaults"]
    problems = []
    for k, v in user.items():
        if k.startswith("_"):
            continue
        if k not in DEFAULTS:
            problems.append(f"unknown setting '{k}'")
            continue
        d = DEFAULTS[k]
        if isinstance(d, list):
            ok = isinstance(v, list) and all(isinstance(x, str) for x in v)
        elif isinstance(d, dict):
            ok = isinstance(v, dict) and all(isinstance(x, str) for x in v.values())
        else:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
        if ok:
            cfg[k] = v
        else:
            problems.append(f"'{k}' has the wrong type, using {json.dumps(d)}")
    return cfg, problems


CFG, CFG_PROBLEMS = load_config()
EDITORS = CFG["editors"]
PROTECTED |= set(CFG["extra_protected"])
PROTECTED_APPS |= set(CFG["extra_protected_apps"])
DB_KEEP |= set(CFG["keep_running"])
AGENTS.update({k.lower(): v for k, v in CFG["agents"].items()})


def run(cmd, timeout=20):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def name(i):
    return os.path.basename(i["comm"])


def app_of(comm):
    # Python.app is the interpreter's bundle, not a GUI app: python servers are dev
    # servers, also when that Python lives inside Xcode.app or another bundle
    if "/Python.app/" in comm:
        return None
    m = re.search(r'/([^/]+)\.app/', comm)
    return m.group(1) if m else None


def clean(s):
    return str(s).replace("|", "¦").replace("\n", " ").replace(HOME, "~").strip()


def fmt_mem(kb):
    return f"{kb/1048576:.1f}G" if kb >= 1048576 else f"{kb/1024:.0f}M"


def etime_secs(s):
    d = 0
    try:
        if "-" in s:
            d, s = s.split("-", 1)
            d = int(d)
        parts = [int(x) for x in s.split(":")]
        while len(parts) < 3:
            parts.insert(0, 0)
        return d * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]
    except Exception:
        return 0


def cpu_secs(s):
    """ps TIME ("12:34.56", "1:02:03.45", "2-01:02:03") in seconds."""
    try:
        d = 0
        if "-" in s:
            d, s = s.split("-", 1)
        t = 0.0
        for part in s.split(":"):
            t = t * 60 + float(part)
        return int(d) * 86400 + t
    except ValueError:
        return 0.0


_proj_cache = {}


def project_of(path):
    """(name, root) of the project a folder belongs to: nearest folder with a
    project marker, named by package.json's "name" when there is one."""
    if not path or not path.startswith(HOME + "/"):
        return None
    if path not in _proj_cache:
        res, d = (os.path.basename(path), path), path
        while d.startswith(HOME + "/"):
            hit = next((m for m in MARKERS if os.path.exists(os.path.join(d, m))), None)
            if hit:
                nm = os.path.basename(d)
                if hit == "package.json":
                    try:
                        with open(os.path.join(d, hit)) as f:
                            pn = json.load(f).get("name")
                        nm = pn if isinstance(pn, str) and pn else nm
                    except Exception:
                        pass
                res = (nm, d)
                break
            d = os.path.dirname(d)
        _proj_cache[path] = res
    return _proj_cache[path]


def fmt_dur(sec):
    if sec >= 86400:
        return f"{sec // 86400}d"
    if sec >= 3600:
        return f"{sec // 3600}h"
    return f"{max(sec // 60, 1)}m"


def pnum(x):
    return int(x) if x.isdigit() else 0


def fmt_ports(ps):
    xs = sorted(ps, key=pnum)
    s = ":" + ",".join(xs[:2])
    if len(xs) > 2:
        s += f"+{len(xs) - 2}"
    return s


def parse_ports(text):
    ports, cur = defaultdict(set), None
    for line in text.splitlines():
        if line[:1] == "p":
            cur = int(line[1:])
        elif line[:1] == "n" and cur:
            ports[cur].add(line.rsplit(":", 1)[-1])
    return ports


# ---------------- state (history + alert cooldowns) ----------------
def load_state():
    try:
        with open(STATE) as f:
            s = json.load(f)
            return s if isinstance(s, dict) else {}
    except Exception:
        return {}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f)
        os.replace(tmp, STATE)
    except Exception:
        pass


# ---------------- process table (all processes) ----------------
def ps_table():
    out = {}
    for line in run(["ps", "-axo", "pid=,ppid=,uid=,rss=,etime=,time=,comm="]).splitlines():
        p = line.split(None, 6)
        if len(p) == 7 and p[0].isdigit():
            out[int(p[0])] = dict(ppid=int(p[1]), uid=int(p[2]), rss=int(p[3]),
                                  et=p[4], cpu_s=cpu_secs(p[5]), comm=p[6])
    return out


T0 = time.time()
procs = ps_table()


def chain(pid):
    seen, p = [], pid
    while p > 1 and p in procs and p not in seen:
        seen.append(p)
        p = procs[p]["ppid"]
    return seen


def ps_args(pids):
    """pid -> full command line, for the given pids."""
    out = {}
    for line in run(["ps", "-o", "pid=,args=", "-p", ",".join(map(str, sorted(pids))) or "0"]).splitlines():
        p = line.split(None, 1)
        if len(p) == 2 and p[0].isdigit():
            out[int(p[0])] = p[1]
    return out


def agent_name(pid, args):
    """Label if this process is itself an AI agent CLI (native, or run by node/python...)."""
    nm = name(procs[pid]).lower()
    if nm.startswith(INTERPRETERS):
        toks = [t for t in args.get(pid, "").split()[1:] if not t.startswith("-")]
        if toks:
            nm = os.path.splitext(os.path.basename(toks[0]))[0].lower()
    return AGENTS.get(nm)


mine_chain = set(chain(os.getpid()))
mine_apps = {app_of(procs[p]["comm"]) for p in mine_chain if p in procs}
my_apps = {app_of(i["comm"]) for i in procs.values()
           if i["uid"] == ME and app_of(i["comm"])}


def blocked_reason(pid):
    i = procs.get(pid)
    if not i:
        return "Process no longer exists."
    base = name(i)
    if pid <= 1:
        return "PID 0/1 is protected."
    if i["uid"] != ME:
        return f"{base} is not owned by you."
    if base in PROTECTED or app_of(i["comm"]) in PROTECTED_APPS:
        return f"{base} is a protected system process."
    if pid in mine_chain:
        return f"{base} runs this menu bar tool."
    return None


def safe(pid):
    return blocked_reason(pid) is None and name(procs[pid]) not in IGNORE


def can_quit(g):
    return (g in my_apps and g not in PROTECTED_APPS and g not in PROTECTED
            and g not in mine_apps)


def dev_pids(ports, args):
    """Your own non-GUI processes listening on a port (node, java, python...).
    AI agents (claude, codex...) open ports too but are never dev servers."""
    out = []
    for pid in ports:
        i = procs.get(pid)
        if (not i or not safe(pid) or app_of(i["comm"]) or name(i) in DB_KEEP
                or agent_name(pid, args)):
            continue
        out.append(pid)
    return sorted(out)


def dlg(msg, buttons='{"OK"}', default='"OK"'):
    msg = msg.replace('"', "'").replace("\\", "").replace("\n", " ")
    return subprocess.run(
        ["osascript", "-e",
         f'display dialog "{msg}" buttons {buttons} default button {default} with icon caution'],
        capture_output=True, text=True)


def notify(msg):
    msg = msg.replace('"', "'").replace("\\", "").replace("\n", " ")
    subprocess.run(["osascript", "-e",
                    f'display notification "{msg}" with title "PortWarden"'],
                   capture_output=True, text=True)


# ---------------- click handlers ----------------
if len(sys.argv) >= 3 and sys.argv[1] == "kill":
    if not sys.argv[2].isdigit():
        sys.exit(0)
    pid = int(sys.argv[2])
    force = len(sys.argv) > 3 and sys.argv[3] == "force"
    why = blocked_reason(pid)
    if why:
        dlg("Blocked: " + why)
        sys.exit(0)
    nm = name(procs[pid])
    verb = "FORCE KILL" if force else "Kill"
    r = dlg(f"{verb} {nm} (PID {pid})? Unsaved work in it will be lost.",
            '{"Cancel","' + verb + '"}', '"Cancel"')
    if r.returncode == 0 and verb in r.stdout:
        try:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        except Exception as e:
            dlg(f"Could not kill: {e}")
    sys.exit(0)

if len(sys.argv) >= 3 and sys.argv[1] == "quit":
    app = unquote(sys.argv[2])
    if not can_quit(app):
        dlg(f"Blocked: {app} is protected or runs this tool.")
        sys.exit(0)
    r = dlg(f"Quit {app}? It will ask to save unsaved work.",
            '{"Cancel","Quit"}', '"Cancel"')
    if r.returncode == 0 and "Quit" in r.stdout:
        subprocess.run(["osascript", "-e", f'tell application "{app}" to quit'],
                       capture_output=True, text=True)
    sys.exit(0)

if len(sys.argv) >= 3 and sys.argv[1] in ("open", "editor"):
    path = os.path.realpath(unquote(sys.argv[2]))
    if not (os.path.isdir(path) and path.startswith(HOME)):
        dlg("Blocked: only folders inside your home directory can be opened.")
        sys.exit(0)
    if sys.argv[1] == "open":
        subprocess.run(["open", path])
    else:
        for ed in EDITORS:
            if subprocess.run(["open", "-Ra", ed], capture_output=True).returncode == 0:
                subprocess.run(["open", "-a", ed, path])
                break
        else:
            dlg("No editor found. Tried: " + ", ".join(EDITORS))
    sys.exit(0)

if len(sys.argv) >= 2 and sys.argv[1] == "devall":
    pl = parse_ports(run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn"]))
    pids = [p for p in dev_pids(pl, ps_args(p for p in pl if p in procs)) if blocked_reason(p) is None]
    if not pids:
        dlg("No dev servers found.")
        sys.exit(0)
    items = [f"{name(procs[p])}{fmt_ports(pl[p])}" for p in pids]
    shown = ", ".join(items[:8]) + (f" +{len(items) - 8} more" if len(items) > 8 else "")
    r = dlg(f"Stop {len(pids)} dev servers? {shown}. Unsaved work in them will be lost.",
            '{"Cancel","Stop all"}', '"Cancel"')
    if r.returncode == 0 and "Stop all" in r.stdout:
        for p in pids:
            try:
                os.kill(p, signal.SIGTERM)
            except Exception:
                pass
    sys.exit(0)

if len(sys.argv) >= 4 and sys.argv[1] == "docker":
    action, cname = sys.argv[2], unquote(sys.argv[3])
    if action not in ("stop", "restart") or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', cname):
        dlg("Blocked: invalid container.")
        sys.exit(0)
    verb = action.capitalize()
    r = dlg(f"{verb} container {cname}?", '{"Cancel","' + verb + '"}', '"Cancel"')
    if r.returncode == 0 and verb in r.stdout:
        res = subprocess.run([DOCKER or "docker", action, cname],
                             capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            dlg("Docker error: " + (res.stderr.strip()[:150] or "unknown"))
    sys.exit(0)

if len(sys.argv) >= 3 and sys.argv[1] == "alerts":
    st_ = load_state()
    st_["alerts_on"] = not st_.get("alerts_on", True)
    save_state(st_)
    sys.exit(0)

if len(sys.argv) >= 3 and sys.argv[1] == "settings":
    if not os.path.exists(CONFIG):
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump(dict(_help="PortWarden settings. Delete a line to use its default. "
                                 "extra_protected* and keep_running only add to the built-in lists. "
                                 "agents maps a command name to a label, e.g. {\"myagent\": \"My Agent\"}.",
                           **DEFAULTS), f, indent=2)
    subprocess.run(["open", "-t", CONFIG])
    sys.exit(0)


# ---------------- menu rendering ----------------
def bar(p, w=12):
    n = max(0, min(w, round(p / 100 * w)))
    return "█" * n + "░" * (w - n)


SPARK = "▁▂▃▄▅▆▇█"


def spark(vals):
    return "".join(SPARK[max(0, min(7, int(v / 100 * 8)))] for v in vals)


GREEN, ORANGE, RED = "#30d158", "#f5a623", "#e5484d"


def level_color(sev):
    return [GREEN, ORANGE, RED][sev]


def main():
    cmds = {
        "lsof": ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn"],
        "mp": ["memory_pressure"],
        "lvl": ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
        "swap": ["sysctl", "-n", "vm.swapusage"],
        "memsize": ["sysctl", "-n", "hw.memsize"],
        "vm": ["vm_stat"],
        "batt": ["pmset", "-g", "batt"],
        "therm": ["pmset", "-g", "therm"],
    }
    tmo = {}
    if DOCKER:
        cmds["dps"] = [DOCKER, "ps", "--format", "{{.Names}}|{{.Image}}|{{.Status}}|{{.Ports}}"]
        cmds["dstats"] = [DOCKER, "stats", "--no-stream", "--format",
                          "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"]
        tmo = {"dps": 8, "dstats": 12}
    with ThreadPoolExecutor(len(cmds)) as ex:
        futs = {k: ex.submit(run, v, tmo.get(k, 20)) for k, v in cmds.items()}
        out = {k: f.result() for k, f in futs.items()}

    state = load_state()
    now = time.time()
    alerts_on = state.get("alerts_on", True)

    # ---- CPU: each process's CPU time since the previous refresh, from ps.
    # (`top -l 2` did this with a 1 s sample but cost ~1 s of CPU every refresh.)
    prev = state.get("cpu_prev") if isinstance(state.get("cpu_prev"), dict) else {}
    t_prev, before = prev.get("t", 0), prev.get("p", {})
    tab, t_now = procs, T0
    if not isinstance(before, dict) or not 1 <= t_now - t_prev <= 300:
        # first run, or a long gap (sleep, SwiftBar paused): take our own 1 s sample
        before = {str(p): i["cpu_s"] for p, i in procs.items()}
        t_prev = T0
        time.sleep(1)
        tab, t_now = ps_table(), time.time()
    dt = t_now - t_prev
    cpu = {}
    for pid, i in tab.items():
        b = before.get(str(pid))
        if isinstance(b, (int, float)) and i["cpu_s"] >= b:
            used = i["cpu_s"] - b
        else:  # new since the last sample (or a reused PID): count it only if it started in the window
            used = i["cpu_s"] if etime_secs(i["et"]) <= dt + 2 else 0.0
        cpu[pid] = used / dt * 100
    state["cpu_prev"] = {"t": t_now, "p": {str(p): round(i["cpu_s"], 2) for p, i in tab.items()}}
    cores = os.cpu_count() or 1
    cpu_total = min(100.0, sum(cpu.values()) / cores)
    load1 = os.getloadavg()[0]

    # ---- ports
    ports = parse_ports(out["lsof"])

    # ---- memory
    mem_used = None
    m = re.search(r'free percentage:\s*(\d+)%', out["mp"])
    if m:
        mem_used = 100 - int(m.group(1))
    else:
        try:
            vm = out["vm"]
            size = int(re.search(r'page size of (\d+)', vm).group(1))
            g = lambda k: int(re.search(k + r':\s+(\d+)', vm).group(1))
            used = g("Pages active") + g("Pages wired down") + g("Pages occupied by compressor")
            mem_used = used * size / int(out["memsize"].strip()) * 100
        except Exception:
            mem_used = None
    memsize_gb = int(out["memsize"].strip() or 0) / 1073741824
    lvl = {"1": 0, "2": 1, "4": 2}.get(out["lvl"].strip(), 0)

    # ---- swap
    swap_gb = 0.0
    m = re.search(r'used = ([\d.]+)([MG])', out["swap"])
    if m:
        swap_gb = float(m.group(1)) / (1024 if m.group(2) == "M" else 1)

    # ---- disk
    try:
        du = shutil.disk_usage("/System/Volumes/Data")
    except Exception:
        du = shutil.disk_usage("/")
    disk_pct = (du.total - du.free) / du.total * 100
    disk_free_gb = du.free / 1073741824

    # ---- battery / thermal
    batt = None
    if "InternalBattery" in out["batt"]:
        m = re.search(r'(\d+)%;\s*([\w ]+?);', out["batt"])
        t = re.search(r';\s*(\d+:\d+) remaining', out["batt"])
        if m:
            batt = dict(pct=int(m.group(1)), state=m.group(2).strip(),
                        on_batt="Battery Power" in out["batt"],
                        left=t.group(1) if t else "")
    m = re.search(r'CPU_Speed_Limit\s*=\s*(\d+)', out["therm"])
    therm_limit = int(m.group(1)) if m else 100

    # ---- severity
    sev_cpu = 2 if cpu_total >= 85 else 1 if cpu_total >= 60 else 0
    sev_mem = 2 if (lvl == 2 or (mem_used or 0) >= 92) else 1 if (lvl == 1 or (mem_used or 0) >= 80) else 0
    sev_swap = 2 if swap_gb >= 6 else 1 if swap_gb >= 2 else 0
    swap_leftover = sev_swap > 0 and lvl == 0 and (mem_used or 0) < 80
    if swap_leftover:
        sev_swap = min(sev_swap, 1)
    sev_disk = 2 if disk_pct >= 92 else 1 if disk_pct >= 85 else 0
    sev_therm = 2 if therm_limit < 70 else 1 if therm_limit < 100 else 0
    sev_batt = 0
    if batt and batt["on_batt"]:
        sev_batt = 2 if batt["pct"] < 15 else 1 if batt["pct"] < 30 else 0
    worst = max(sev_cpu, sev_mem, sev_swap, sev_disk, sev_therm, sev_batt)

    # ---- history (for sparklines)
    hist = state.get("hist", [])
    if not hist or now - hist[-1][0] >= 5:
        hist.append([now, round(cpu_total, 1), round(mem_used or 0, 1)])
    hist = [h for h in hist if now - h[0] <= 3600][-30:]  # drop samples from before a long gap
    state["hist"] = hist

    # ---- diagnosis
    def cpu_ranked():
        return [p for p in sorted(cpu, key=lambda x: -cpu[x])
                if p in procs and name(procs[p]) not in IGNORE and p not in mine_chain]

    diag = []
    ranked = cpu_ranked()
    if sev_cpu and ranked:
        tp = ranked[0]
        nm = name(procs[tp])
        if safe(tp):
            diag.append((sev_cpu, f"CPU is busy ({cpu_total:.0f}%). Biggest: {nm} at {cpu[tp]:.0f}%"))
        else:
            hint = HINTS.get(nm, "a macOS system task, usually settles on its own")
            diag.append((sev_cpu, f"CPU is busy ({cpu_total:.0f}%). Biggest: {nm} (system, {hint})"))
    groups = defaultdict(lambda: [0, 0])
    for pid, i in procs.items():
        if i["uid"] != ME or name(i) in IGNORE or pid in mine_chain:
            continue
        gname = app_of(i["comm"]) or name(i)
        groups[gname][0] += i["rss"]
        groups[gname][1] += 1
    top_groups = sorted(groups.items(), key=lambda kv: -kv[1][0])
    if sev_mem and top_groups:
        gname, (rss, cnt) = top_groups[0]
        diag.append((sev_mem, f"Memory is tight. Biggest: {gname} ({fmt_mem(rss)} across {cnt} processes)"))
    if sev_swap:
        if swap_leftover:
            diag.append((sev_swap, f"{swap_gb:.1f}G swap left over from earlier, memory is fine now. Restarting heavy apps clears it"))
        else:
            diag.append((sev_swap, f"Swapping {swap_gb:.1f}G to disk, which slows everything. Close heavy apps"))
    if sev_therm:
        diag.append((sev_therm, f"CPU throttled to {therm_limit}% by heat. Check fans, vents and heavy loads"))
    if sev_disk:
        diag.append((sev_disk, f"Disk is {disk_pct:.0f}% full ({disk_free_gb:.0f}G free). Free up space"))
    if sev_batt:
        diag.append((sev_batt, f"Battery low ({batt['pct']}%) and unplugged"))
    elif batt and batt["on_batt"] and cpu_total >= 60:
        diag.append((1, "Running on battery with high CPU, it will drain fast"))

    # ---- alerts (macOS notifications, with cooldown)
    def fire(key, msg, cooldown=1800):
        al = state.setdefault("alerts", {})
        if now - al.get(key, 0) >= cooldown:
            al[key] = now
            notify(msg)

    if cpu_total >= CFG["alert_cpu_percent"]:
        since = state.get("cpu_high_since") or now
        state["cpu_high_since"] = since
        if alerts_on and now - since >= CFG["alert_cpu_minutes"] * 60 and ranked:
            fire("cpu", f"CPU at {cpu_total:.0f}% for {int((now - since) / 60)}+ min. Biggest: {name(procs[ranked[0]])}")
    else:
        state["cpu_high_since"] = None
    if alerts_on:
        if batt and batt["on_batt"] and batt["pct"] < CFG["alert_battery_percent"]:
            fire("batt", f"Battery at {batt['pct']}% and unplugged")
        if disk_pct >= CFG["alert_disk_percent"]:
            fire("disk", f"Disk is {disk_pct:.0f}% full, only {disk_free_gb:.0f}G free", 21600)
        if lvl == 2:
            fire("mem", "Memory pressure is critical" + (f". Biggest: {top_groups[0][0]}" if top_groups else ""))
        if therm_limit < 70:
            fire("heat", f"CPU throttled to {therm_limit}% by heat")

    # ---- suggestions: what to kill
    sugg = []
    for pid, i in procs.items():
        if not safe(pid):
            continue
        c = cpu.get(pid, 0.0)
        gb = i["rss"] / 1048576
        secs = etime_secs(i["et"])
        if c >= CFG["suggest_cpu_percent"]:
            extra = f" and {gb:.1f} GB RAM" if gb >= 1 else ""
            sugg.append((1000 + c, pid, f"{c:.0f}% CPU",
                         f"Using {c:.0f}% CPU (about {c/100:.1f} cores){extra}."))
        elif gb >= CFG["suggest_ram_gb"]:
            sugg.append((500 + gb * 100, pid, f"{gb:.1f}G RAM", f"Holding {gb:.1f} GB of RAM."))
        elif (pid in ports and c < 1 and i["rss"] >= CFG["idle_server_mb"] * 1024
              and secs >= CFG["idle_server_hours"] * 3600):
            pt = ",".join(sorted(ports[pid], key=pnum))
            sugg.append((100 + i["rss"] / 1024, pid, f"idle :{pt} · {fmt_dur(secs)}",
                         f"Idle server on :{pt}, up {fmt_dur(secs)}, holding {fmt_mem(i['rss'])}."))
    sugg.sort(reverse=True)
    sugg = sugg[:6]

    # ---- details for displayed pids
    port_pids = [p for p in ports if p in procs and safe(p)]
    show = sorted(set(port_pids) | {s[1] for s in sugg})
    plist = ",".join(map(str, show)) or "0"
    cwd, cur = {}, None
    for line in run(["lsof", "-a", "-p", plist, "-d", "cwd", "-Fpn"]).splitlines():
        if line[:1] == "p":
            cur = int(line[1:])
        elif line[:1] == "n" and cur:
            cwd[cur] = line[1:]
    # command lines of the shown processes and their ancestors (for agent detection)
    ancestors = {a for p in show for a in chain(p)[1:]}
    args = ps_args(set(show) | ancestors)

    def label(pid):
        i = procs[pid]
        nm = name(i)
        if nm.startswith("node"):
            toks = [os.path.basename(t) if t.startswith("/") else t
                    for t in args.get(pid, "").split()[1:] if not t.startswith("--")]
            return ("node " + " ".join(toks)).strip()
        if nm.lower().startswith("python"):
            toks = [os.path.basename(t) if t.startswith("/") else t
                    for t in args.get(pid, "").split()[1:] if not t.startswith("-")]
            return ("python " + " ".join(toks)).strip()
        return nm

    # ---- project names (from the working folder)
    proj = {p: project_of(cwd.get(p)) for p in show}

    def title(pid):
        pr = proj.get(pid)
        return f"{pr[0]} · {label(pid)}" if pr else label(pid)

    # ---- AI agents: which agent started each shown process. Remembered in the
    # state file, so a server still running after its agent exited is "left over".
    def agent_of(pid):
        return next((ag for a in chain(pid)[1:] if (ag := agent_name(a, args))), None)

    seen = state.get("agents") if isinstance(state.get("agents"), dict) else {}
    agent = {}  # pid -> (agent label, agent has exited)
    for pid in show:
        start = int(T0 - etime_secs(procs[pid]["et"]))
        live, old = agent_of(pid), seen.get(str(pid))
        if live:
            agent[pid] = (live, False)
            seen[str(pid)] = [start, live]
        elif isinstance(old, list) and len(old) == 2 and isinstance(old[0], int) and abs(old[0] - start) <= 5:
            agent[pid] = (str(old[1]), True)
        elif old is not None:
            del seen[str(pid)]  # PID was reused by another process
    state["agents"] = {k: v for k, v in seen.items() if k.isdigit() and int(k) in procs}

    # servers left behind: running from a folder in the Trash, or by an agent session that ended
    in_sugg = {s[1] for s in sugg}
    trash = os.path.join(HOME, ".Trash") + "/"
    for pid in port_pids:
        ag = agent.get(pid)
        secs = etime_secs(procs[pid]["et"])
        if pid in in_sugg:
            continue
        if cwd.get(pid, "").startswith(trash):
            sugg.append((400 + procs[pid]["rss"] / 1048576, pid, "folder in Trash",
                         "Its folder was moved to the Trash, so it is probably left over."))
        elif (ag and ag[1] and cpu.get(pid, 0) < 1
                and secs >= CFG["leftover_minutes"] * 60):
            pt = ",".join(sorted(ports[pid], key=pnum))
            sugg.append((300 + procs[pid]["rss"] / 1048576, pid, f"left by {ag[0]}",
                         f"Left over from a {ag[0]} session that has ended. Idle on :{pt}, up {fmt_dur(secs)}."))
    sugg.sort(reverse=True)
    sugg = sugg[:6]
    free_mem_kb = sum(procs[s[1]]["rss"] for s in sugg)
    free_cores = sum(cpu.get(s[1], 0) for s in sugg) / 100

    def tag(pid):
        ag = agent.get(pid)
        return f"  🤖 {clean(ag[0])}{' (ended)' if ag[1] else ''}" if ag else ""

    # ---- dev servers: duplicates + orphans
    dev = dev_pids(ports, args)
    dev_set = set(dev)
    dup = defaultdict(list)
    for pid in dev:
        key = " ".join(re.sub(r'\s*\(.*?\)', '', label(pid)).split()[:2])
        dup[key].append(pid)
    dups = {k: v for k, v in dup.items() if len(v) >= 2}
    orphans = [p for p in dev if procs[p]["ppid"] == 1]

    kill_line = lambda pid, text: (
        f"--❌ {clean(text)}… | bash={SELF} param1=kill param2={pid} param3=term terminal=false refresh=true")

    def submenu(pid, why=None):
        i = procs[pid]
        st = "font=Menlo size=11"
        if why:
            print(f"--💡 {clean(why)} | size=12")
        pr, ag = proj.get(pid), agent.get(pid)
        if pr:
            print(f"--📦 Project: {clean(pr[0])} ({clean(pr[1])}) | size=12")
        if ag:
            ended = ", that session has ended" if ag[1] else ""
            print(f"--🤖 Started by {clean(ag[0])}{ended} | size=12")
        if pid in dev_set:
            for pt in sorted(ports[pid], key=pnum)[:4]:
                print(f"--🌐 Open localhost:{pt} | href=http://localhost:{pt}")
        c = cwd.get(pid)
        if c and c.startswith(HOME):
            print(f"--📂 Open folder in Finder | bash={SELF} param1=open param2={quote(c)} terminal=false")
            print(f"--🧑‍💻 Open in editor | bash={SELF} param1=editor param2={quote(c)} terminal=false")
            print("-----")
        print(f"--📁 {clean(cwd.get(pid, 'folder: n/a'))} | {st}")
        print(f"--📄 {clean(args.get(pid, ''))[:110]} | {st}")
        pp = procs.get(i["ppid"])
        print(f"--👆 Parent: {name(pp) if pp else '?'} ({i['ppid']}) | {st}")
        print(f"--⏱ Up {i['et']} · PID {pid} · {fmt_mem(i['rss'])} | {st}")
        print("-----")
        ga = app_of(i["comm"])
        if ga and can_quit(ga):
            print(f"--🚪 Quit {ga} (graceful)… | bash={SELF} param1=quit param2={quote(ga)} terminal=false refresh=true")
        print(f"--❌ Kill… | bash={SELF} param1=kill param2={pid} param3=term terminal=false refresh=true")
        print(f"--💀 Force kill… | bash={SELF} param1=kill param2={pid} param3=force terminal=false refresh=true")

    # ---- docker
    dstat = {}
    for line in out.get("dstats", "").splitlines():
        p = line.split("|")
        if len(p) == 3:
            dstat[p[0]] = (p[1].strip(), p[2].split("/")[0].strip())
    containers = []
    for line in out.get("dps", "").splitlines():
        p = line.split("|")
        if len(p) >= 4:
            containers.append(dict(name=p[0], image=p[1], status=p[2], ports=p[3]))

    # ================= RENDER =================
    tcolor = ["", f" | color={ORANGE}", f" | color={RED}"][worst]
    print(f"⚡ {cpu_total:.0f}% · {len(port_pids)}{tcolor}")
    print("---")
    for prob in CFG_PROBLEMS:
        print(f"🟠 Settings file: {clean(prob)} | size=12 bash={SELF} param1=settings param2=open terminal=false")

    # --- system gauges
    print("SYSTEM | size=11 color=gray")
    st = "font=Menlo size=12"
    print(f"CPU  {bar(cpu_total)} {cpu_total:>3.0f}%  {cores} cores · load {load1:.1f} | {st} color={level_color(sev_cpu)}")
    if mem_used is not None:
        pr = ["normal", "warning", "critical"][lvl]
        print(f"MEM  {bar(mem_used)} {mem_used:>3.0f}%  of {memsize_gb:.0f}G · pressure {pr} | {st} color={level_color(sev_mem)}")
    print(f"SWAP {bar(min(swap_gb / 8 * 100, 100))} {swap_gb:>3.1f}G  used on disk | {st} color={level_color(sev_swap)}")
    print(f"DISK {bar(disk_pct)} {disk_pct:>3.0f}%  {disk_free_gb:.0f}G free | {st} color={level_color(sev_disk)}")
    if batt:
        state_txt = "on battery" if batt["on_batt"] else batt["state"]
        extra = f" · {batt['left']} left" if batt["left"] and batt["on_batt"] else ""
        print(f"BATT {bar(batt['pct'])} {batt['pct']:>3}%  {state_txt}{extra} | {st} color={level_color(sev_batt)}")
    th = "ok" if therm_limit >= 100 else f"throttled to {therm_limit}%"
    print(f"HEAT {th} | {st} color={level_color(sev_therm)}")

    # --- trend sparklines
    span = max(int((hist[-1][0] - hist[0][0]) / 60), 0) if len(hist) > 1 else 0
    print("---")
    print(f"TREND · last {span}m | size=11 color=gray")
    print(f"CPU {spark([h[1] for h in hist])} | font=Menlo size=12 color={level_color(sev_cpu)}")
    if mem_used is not None:
        print(f"MEM {spark([h[2] for h in hist])} | font=Menlo size=12 color={level_color(sev_mem)}")

    # --- diagnosis
    print("---")
    print("WHAT'S SLOWING YOU DOWN | size=11 color=gray")
    if diag:
        for sv, txt in sorted(diag, reverse=True):
            print(f"{['🟢', '🟠', '🔴'][sv]} {clean(txt)} | size=12")
    else:
        print("✅ System looks healthy | size=12")

    # --- suggestions
    if sugg:
        print("---")
        head = f"SUGGESTED TO KILL · frees ≈ {fmt_mem(free_mem_kb)} RAM"
        if free_cores >= 0.3:
            head += f" · {free_cores:.1f} cores"
        print(f"{head} | size=11 color=gray")
        for sc, pid, short, why in sugg:
            c = cpu.get(pid, 0)
            d = "🔴" if c >= 80 else "🟠" if c >= 30 or sc >= 500 else "⚪"
            print(f"{d} {clean(title(pid)):<30.30} {short} | font=Menlo size=12")
            submenu(pid, why)

    # --- housekeeping: duplicates + orphans
    if dups or orphans:
        print("---")
        print("HOUSEKEEPING | size=11 color=gray")
        for key, pids in sorted(dups.items(), key=lambda kv: -len(kv[1])):
            vers = []
            for p in pids:
                mv = re.search(r'\((.*?)\)', label(p))
                if mv:
                    vers.append(mv.group(1))
            extra = f" · {', '.join(vers)}" if vers else ""
            print(f"🔁 {len(pids)}× {clean(key)} running{extra} | size=12")
            for p in pids:
                print(kill_line(p, f"Kill {title(p)} {fmt_ports(ports[p])} (pid {p})"))
        if orphans:
            print(f"👻 {len(orphans)} possible orphan{'s' if len(orphans) != 1 else ''}, parent is launchd | size=12")
            print("--Usually means the terminal that started it was closed. Could also be a background service. | size=11 color=gray")
            for p in orphans:
                print(kill_line(p, f"Kill {title(p)} {fmt_ports(ports[p])} (pid {p})"))

    # --- ports
    print("---")
    print(f"PORTS ({len(port_pids)}) | size=11 color=gray")
    for pid in sorted(port_pids, key=lambda p: (-cpu.get(p, 0), -procs[p]["rss"])):
        c = cpu.get(pid, 0.0)
        d = "🔴" if c >= 80 else "🟠" if c >= 30 else "🟢"
        print(f"{d} {clean(title(pid)):<30.30} {fmt_ports(ports[pid]):<14.14} {c:>4.0f}%  {fmt_mem(procs[pid]['rss']):>6}{tag(pid)} | font=Menlo size=12")
        submenu(pid)
    if len(dev) >= 2:
        print(f"🧹 Stop all dev servers ({len(dev)})… | size=12 bash={SELF} param1=devall terminal=false refresh=true")

    # --- docker
    if containers:
        print("---")
        print(f"DOCKER ({len(containers)}) | size=11 color=gray")
        for ct in containers:
            c_cpu, c_mem = dstat.get(ct["name"], ("?", "?"))
            try:
                cv = float(c_cpu.strip("%"))
            except ValueError:
                cv = 0.0
            d = "🔴" if cv >= 80 else "🟠" if cv >= 30 else "🟢"
            print(f"{d} {clean(ct['name']):<24.24} {c_cpu:>7} {c_mem:>9} | font=Menlo size=12")
            print(f"--🖼 {clean(ct['image'])} | font=Menlo size=11")
            print(f"--⏱ {clean(ct['status'])} | font=Menlo size=11")
            if ct["ports"]:
                print(f"--🔌 {clean(ct['ports'])[:100]} | font=Menlo size=11")
            if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', ct["name"]):
                print("-----")
                print(f"--⏹ Stop container… | bash={SELF} param1=docker param2=stop param3={quote(ct['name'])} terminal=false refresh=true")
                print(f"--🔄 Restart container… | bash={SELF} param1=docker param2=restart param3={quote(ct['name'])} terminal=false refresh=true")

    # --- battery drain suspects (only when unplugged)
    if batt and batt["on_batt"]:
        app_cpu = defaultdict(float)
        for pid, c in cpu.items():
            i = procs.get(pid)
            if not i or name(i) in IGNORE:
                continue
            app_cpu[app_of(i["comm"]) or name(i)] += c
        drains = sorted([(g, c) for g, c in app_cpu.items() if c >= 1.0],
                        key=lambda kv: -kv[1])[:5]
        print("---")
        print("BATTERY DRAIN SUSPECTS · CPU by app | size=11 color=gray")
        if drains:
            for g, c in drains:
                d = "🔴" if c >= 80 else "🟠" if c >= 30 else "🟢"
                print(f"{d} {g:<26.26} {c:>5.0f}% | font=Menlo size=12")
                if can_quit(g):
                    print(f"--🚪 Quit {g}… | bash={SELF} param1=quit param2={quote(g)} terminal=false refresh=true")
        else:
            print("✅ Nothing is using much CPU | size=12")

    # --- memory by app (real apps only)
    print("---")
    print("TOP MEMORY BY APP | size=11 color=gray")
    shown = 0
    for gname, (rss, cnt) in top_groups:
        if gname not in my_apps or gname in PROTECTED or shown >= 6:
            continue
        shown += 1
        print(f"{gname:<26.26} {cnt:>3} proc {fmt_mem(rss):>6} | font=Menlo size=12")
        if can_quit(gname):
            print(f"--🚪 Quit {gname}… | bash={SELF} param1=quit param2={quote(gname)} terminal=false refresh=true")

    print("---")
    print(f"🔔 Alerts: {'on' if alerts_on else 'off'} · click to turn {'off' if alerts_on else 'on'} | bash={SELF} param1=alerts param2=toggle terminal=false refresh=true")
    print(f"⚙️ Settings… | bash={SELF} param1=settings param2=open terminal=false")
    print("Refresh | refresh=true")
    used = sum(r.ru_utime + r.ru_stime for r in
               (resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)))
    print(f"PortWarden used {used:.2f}s CPU this refresh | size=11 color=gray")

    save_state(state)


try:
    main()
except Exception as e:
    print("⚠️ PortWarden")
    print("---")
    print(f"Error: {clean(e)} | color=red")
    print("Refresh | refresh=true")
