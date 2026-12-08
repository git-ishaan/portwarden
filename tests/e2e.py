#!/usr/bin/env python3
"""End-to-end test for PortWarden, macOS only, standard library only.

Runs the real plugin against real processes, with a throwaway HOME so your own
state, settings and SwiftBar setup are never touched:
  - a fake "claude" agent that starts a web server in a package.json project
  - a plain server in a pyproject project, a busy CPU loop, a renamed listener
Then runs the installer and uninstaller with a stubbed `defaults` and a fake
SwiftBar.app. Never opens dialogs, never kills anything it did not start.

Usage: python3 tests/e2e.py
"""
import json, os, shutil, signal, socket, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugin", "portwarden.10s.py")
PY = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
FAILS, STARTED = [], []


def check(ok, what, detail=""):
    print(("PASS " if ok else "FAIL ") + what + ("" if ok else f"\n     {detail}"))
    if not ok:
        FAILS.append(what)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def detached(cmd, cwd):
    """Start cmd with launchd as its parent, so it does not inherit our
    ancestry (this test may itself run under an AI agent). Returns its pid."""
    out = subprocess.run(["/bin/sh", "-c", 'nohup "$@" >/dev/null 2>&1 & echo $!', "sh", *cmd],
                         cwd=cwd, capture_output=True, text=True).stdout
    pid = int(out.strip())
    STARTED.append(pid)
    return pid


def wait_listen(port, secs=8):
    end = time.time() + secs
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def run_plugin(home):
    t = time.time()
    r = subprocess.run([PY, PLUGIN], env=dict(os.environ, HOME=home),
                       capture_output=True, text=True, timeout=60)
    return r.stdout, time.time() - t, r.stderr


def rows(out, needle):
    return [l for l in out.splitlines() if needle in l and not l.startswith("--")]


def cpu_of(out, needle):
    for l in rows(out, needle):
        if "% CPU" in l:
            return float(l.split("% CPU")[0].split()[-1])
    return None


def plugin_tests(home):
    web = os.path.join(home, "code", "web")
    api = os.path.join(home, "code", "api")
    os.makedirs(os.path.join(web, "src"))
    os.makedirs(api)
    with open(os.path.join(web, "package.json"), "w") as f:
        json.dump({"name": "demo-web"}, f)
    open(os.path.join(api, "pyproject.toml"), "w").close()
    trashed = os.path.join(home, ".Trash", "old-app")
    os.makedirs(trashed)
    # a trend sample from 45 days ago must not stretch the trend span
    os.makedirs(os.path.join(home, ".cache", "portwarden"))
    with open(os.path.join(home, ".cache", "portwarden", "state.json"), "w") as f:
        json.dump({"hist": [[time.time() - 45 * 86400, 5, 5]]}, f)
    bindir = os.path.join(home, "bin")
    os.makedirs(bindir)

    p_web, p_api, p_nc, p_agent, p_trash = (free_port() for _ in range(5))
    agent = os.path.join(bindir, "claude")
    with open(agent, "w") as f:
        f.write(f"#!{PY}\nimport socket, subprocess, time\n"
                f"s = socket.socket(); s.bind(('127.0.0.1', {p_agent})); s.listen()\n"
                f"subprocess.Popen(['{PY}', '-m', 'http.server', '{p_web}', '--bind', '127.0.0.1'],"
                f" cwd='{os.path.join(web, 'src')}', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                "time.sleep(3600)\n")
    os.chmod(agent, 0o755)
    agent_pid = detached([agent], home)
    detached([PY, "-m", "http.server", str(p_api), "--bind", "127.0.0.1"], api)
    detached([PY, "-m", "http.server", str(p_trash), "--bind", "127.0.0.1"], trashed)
    detached([PY, "-c", "while True: pass"], home)
    nc = os.path.join(bindir, "pwtest-listen")
    os.symlink("/usr/bin/nc", nc)  # ps reports the link name
    detached([nc, "-l", "127.0.0.1", str(p_nc)], home)
    check(wait_listen(p_web) and wait_listen(p_api) and wait_listen(p_agent) and wait_listen(p_trash),
          "test servers are listening")
    have_nc = wait_listen(p_nc, 3)
    if have_nc:  # nc exits after a connection: start a fresh one
        detached([nc, "-l", "127.0.0.1", str(p_nc)], home)
        time.sleep(0.5)
    else:
        print("SKIP /usr/bin/nc did not start, extra_protected is not tested")
    for pid in subprocess.run(["pgrep", "-f", f"http.server {p_web}"],
                              capture_output=True, text=True).stdout.split():
        STARTED.append(int(pid))

    # 1. first run: no saved state, takes its own 1 s CPU sample
    out1, t1, err1 = run_plugin(home)
    check(out1.startswith("⚡") and "⚠️" not in out1, "run 1 renders the menu", err1 or out1[:300])
    web_rows = rows(out1, f":{p_web} ")
    check(any("demo-web ·" in l for l in web_rows),
          "project name from package.json on the port row", web_rows)
    check(any("🤖 Claude Code" in l and "(ended)" not in l for l in web_rows),
          "server started by the claude agent is tagged", web_rows)
    api_rows = rows(out1, f":{p_api} ")
    check(any(l.split(" ", 1)[1].startswith("api · python http.server") for l in api_rows),
          "project name from the folder with pyproject.toml, python server listed", api_rows)
    check(not any("🤖" in l for l in api_rows), "plain server is not tagged", api_rows)
    check(bool(rows(out1, f":{p_agent} ")) and f"Open localhost:{p_agent}" not in out1
          and f"Open localhost:{p_web}" in out1,
          "agent's own port is listed but not treated as a dev server (Stop all skips it)",
          [rows(out1, f":{p_agent} "), f"Open localhost:{p_agent}" in out1, f"Open localhost:{p_web}" in out1])
    check("📦 Project: demo-web (~/code/web)" in out1, "submenu shows the project root")
    c = cpu_of(out1, "python while True")
    check(c is not None and 50 <= c <= 130, "busy loop suggested at about 100% CPU (self-sample)", c)
    check(any("folder in Trash" in l for l in rows(out1, "old-app ·")),
          "server running from a folder in the Trash is suggested")
    trend = [l for l in out1.splitlines() if l.startswith("TREND")]
    check(bool(trend) and trend[0].startswith("TREND · last 0m"), "old trend samples are dropped", trend)
    if have_nc:
        check(bool(rows(out1, f":{p_nc} ")), "renamed listener shows before it is protected")

    # 2. second run: uses the previous sample, so no 1 s wait
    time.sleep(1.5)
    out2, t2, _ = run_plugin(home)
    c = cpu_of(out2, "python while True")
    check(c is not None and 50 <= c <= 130, "busy loop at about 100% CPU (from saved sample)", c)
    check(t2 < t1 - 0.5, f"run 2 skips the 1 s sample ({t1:.2f}s then {t2:.2f}s)")
    used = [l for l in out2.splitlines() if l.startswith("PortWarden used")]
    check(bool(used), "menu shows its own CPU cost", used)
    if used:
        print("     " + used[0].split(" |")[0])

    # 3. agent exits: its server is left over; settings change thresholds
    os.kill(agent_pid, signal.SIGTERM)
    time.sleep(1)
    os.makedirs(os.path.join(home, ".config", "portwarden"))
    with open(os.path.join(home, ".config", "portwarden", "config.json"), "w") as f:
        json.dump({"leftover_minutes": 0, "suggest_cpu_percent": 1000, "bogus": 1,
                   "idle_server_mb": "lots", "extra_protected": ["pwtest-listen"]}, f)
    out3, _, err3 = run_plugin(home)
    check(out3.startswith("⚡"), "run 3 renders with a settings file", err3 or out3[:300])
    check(any("(ended)" in l for l in rows(out3, f":{p_web} ")), "tag survives the agent exiting")
    check(any("left by Claude Code" in l for l in rows(out3, "demo-web ·")),
          "left-over server is suggested")
    check(cpu_of(out3, "python while True") is None, "suggest_cpu_percent setting is applied")
    check("🟠 Settings file: unknown setting 'bogus'" in out3
          and "'idle_server_mb' has the wrong type" in out3, "bad settings are reported, not fatal")
    if have_nc:
        check(not rows(out3, f":{p_nc} "), "extra_protected hides the listener")

    # 4. broken JSON still renders
    with open(os.path.join(home, ".config", "portwarden", "config.json"), "w") as f:
        f.write("{not json")
    out4, _, _ = run_plugin(home)
    check(out4.startswith("⚡") and "could not read it" in out4, "unreadable settings fall back to defaults")


def installer_tests(home):
    stub = os.path.join(home, "stub")
    os.makedirs(stub)
    prefs = os.path.join(home, "swiftbar-prefs")
    with open(os.path.join(stub, "defaults"), "w") as f:
        f.write(f'#!/bin/sh\n[ "$1" = read ] && {{ cat "{prefs}" 2>/dev/null || exit 1; }}\n'
                f'[ "$1" = write ] && printf "%s" "$5" > "{prefs}"\nexit 0\n')
    os.chmod(os.path.join(stub, "defaults"), 0o755)
    os.makedirs(os.path.join(home, "Applications", "SwiftBar.app"))
    env = dict(os.environ, HOME=home, PATH=stub + ":" + os.environ["PATH"])
    inst = lambda: subprocess.run(["bash", os.path.join(ROOT, "scripts", "install.sh"), "--no-launch"],
                                  env=env, capture_output=True, text=True)
    dest = os.path.join(home, "swiftbar-plugins", "portwarden.10s.py")

    agent = os.path.join(home, "Library", "LaunchAgents", "io.github.git-ishaan.portwarden.swiftbar.plist")
    r = subprocess.run(["bash", os.path.join(ROOT, "scripts", "install.sh"), "--no-launch", "--no-login"],
                       env=env, capture_output=True, text=True)
    check(r.returncode == 0 and not os.path.exists(agent), "--no-login skips the login item", r.stdout + r.stderr)
    r = inst()
    check(r.returncode == 0 and os.access(dest, os.X_OK), "installer puts an executable plugin in place",
          r.stdout + r.stderr)
    check("==> PortWarden works: ⚡" in r.stdout, "installer runs the plugin once and shows it works", r.stdout)
    lint = subprocess.run(["plutil", "-lint", agent], capture_output=True, text=True)
    check(lint.returncode == 0 and "<string>SwiftBar</string>" in open(agent).read(),
          "installer adds a valid start-at-login agent", lint.stdout + lint.stderr)
    check(open(prefs).read() == os.path.join(home, "swiftbar-plugins"), "installer sets the plugin folder")
    r = inst()
    check(r.returncode == 0 and os.path.exists(dest + ".bak") and not os.access(dest + ".bak", os.X_OK),
          "re-running keeps a non-executable .bak", r.stdout + r.stderr)
    check(open(dest).read() == open(PLUGIN).read(), "installed plugin matches the repo")

    # `curl | bash`: no script file, so a plugin file in the current folder must be ignored
    decoy = os.path.join(home, "decoy")
    os.makedirs(decoy)
    with open(os.path.join(decoy, "portwarden.10s.py"), "w") as f:
        f.write("#!/bin/sh\necho decoy\n")
    with open(os.path.join(ROOT, "scripts", "install.sh")) as f:
        r = subprocess.run(["bash", "-s", "--", "--no-launch", "--no-login"], stdin=f, cwd=decoy,
                           env=env, capture_output=True, text=True)
    check("Downloading plugin" in r.stdout and "decoy" not in open(dest).read(),
          "curl | bash downloads the plugin instead of using one in the current folder", r.stdout + r.stderr)
    shutil.copy(PLUGIN, dest)

    other = os.path.join(home, "my-plugins")
    with open(prefs, "w") as f:
        f.write(other)
    r = inst()
    check(os.path.exists(os.path.join(other, "portwarden.10s.py")), "installer reuses an existing plugin folder",
          r.stdout + r.stderr)

    os.makedirs(os.path.join(home, ".config", "portwarden"), exist_ok=True)
    r = subprocess.run(["bash", os.path.join(ROOT, "scripts", "uninstall.sh")], env=env,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    gone = not any(os.path.exists(p) for p in (dest, dest + ".bak", os.path.join(other, "portwarden.10s.py")))
    check(r.returncode == 0 and gone, "uninstaller removes the plugin and .bak", r.stdout + r.stderr)
    check(not os.path.exists(agent), "uninstaller removes the start-at-login agent")
    check(os.path.isdir(os.path.join(home, ".config", "portwarden")), "uninstaller keeps settings without a yes")


def main():
    if sys.platform != "darwin":
        sys.exit("macOS only")
    # realpath: lsof reports /private/var/..., not the /var/... symlink
    home = os.path.realpath(tempfile.mkdtemp(prefix="portwarden-e2e-"))
    inst_home = os.path.realpath(tempfile.mkdtemp(prefix="portwarden-e2e-inst-"))
    print(f"plugin run with {PY} ({subprocess.run([PY, '--version'], capture_output=True, text=True).stdout.strip()})")
    try:
        plugin_tests(home)
        installer_tests(inst_home)
    finally:
        for pid in STARTED:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(inst_home, ignore_errors=True)
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'ALL PASSED'}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
