#!/usr/bin/env python3
"""! @file
@brief Run the app in the background, open it, stop it, and make it start by itself
(standard library only; the same on Windows and Linux).

    python service.py launch [--no-browser]     # start it hidden unless it already runs, open the browser
    python service.py run [--log]               # the server in the foreground (what run.sh / run.bat do)
    python service.py stop                      # stop it, however it was started
    python service.py status
    python service.py install --mode MODE [--port N] [--user SID] [--grant SID] [--dry-run]
    python service.py remove [--dry-run]        # undo install: no more starting by itself

Start modes (install --mode):
    none      only when you start it (the Start menu / app menu entry runs `launch`)
    logon     when you sign in, as you           Windows: scheduled task   Linux: systemd user unit
                                                                                  (else XDG autostart)
    startup   when the computer starts            Windows: scheduled task as SYSTEM
                                                  Linux: an @reboot line in your crontab
    service   when the computer starts, as a      Windows: a Windows service (WinSW, tools\\cim-service.exe),
              service that restarts on a crash             restarted on failure
                                                  Linux: systemd unit (root: a system unit running
                                                         as the folder's owner; else a user
                                                         unit + loginctl enable-linger)

The Windows installer (packaging/windows/cim.wxs) runs `install` and `remove`; the
Linux one (packaging/linux/installer.sh) too. A portable folder can use them as is.
What was chosen is kept in data/service.json, so `remove` undoes exactly that.
"""

import argparse
import getpass
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from shutil import which

try:
    import ctypes                     # Windows: a message box when there is no console
except ImportError:
    ctypes = None
try:
    import pwd                        # Unix: who owns the install folder
except ImportError:
    pwd = None

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "CustomImageManager"
TITLE = "Custom Image Manager"
MODES = ("none", "logon", "startup", "service")
STATE = os.path.join("data", "service.json")
PIDFILE = os.path.join("logs", "server.pid")
LOGFILE = os.path.join("logs", "server_console.log")
CRON_TAG = "# customimagemanager"
IS_WIN = os.name == "nt"
## @brief The server's "start me again" exit status (manager.py RESTART_EXIT; run.sh, run.bat,
# entrypoint.sh and desktop/server.py use the same number).
RESTART_EXIT = 75
## @brief Windows: start a child without a console window.
NO_WINDOW = 0x08000000


# -- the install --------------------------------------------------------------------------
def find_python(root=ROOT, windowless=False):
    """! @brief The interpreter the server runs under: the install's venv, else the
    portable release's python/, else this one. windowless: pythonw.exe on Windows."""
    names = [("venv", "Scripts"), ("python",)] if IS_WIN else [("venv", "bin"), ("python", "bin")]
    exe = ("pythonw.exe" if windowless else "python.exe") if IS_WIN else "python3"
    for d in names:
        for e in (exe, "python"):
            p = os.path.join(root, *d, e)
            if os.path.isfile(p):
                return p
    if IS_WIN and windowless:
        w = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.isfile(w):
            return w
    return sys.executable


def load_state(root=ROOT):
    """! @brief {"mode", "port", "user"} chosen at install (defaults when none)."""
    try:
        with open(os.path.join(root, STATE), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    st.setdefault("mode", "none")
    st.setdefault("port", int(os.environ.get("CIM_PORT") or 8000))
    return st


def save_state(st, root=ROOT):
    path = os.path.join(root, STATE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=2)


def url(port):
    return f"http://127.0.0.1:{int(port)}"


def is_up(port, timeout=2.0):
    """! @brief True when the app answers on this machine at `port`."""
    try:
        with urllib.request.urlopen(url(port) + "/api/auth/config", timeout=timeout) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return e.code in (401, 403, 404)
    except (urllib.error.URLError, OSError, ValueError):
        return False


# -- run / launch / stop ------------------------------------------------------------------
def run_steps(python, port=None, host=None, auto_install=True):
    """! @brief run.sh's sequence: [(argv, wait)]; the last one is the server."""
    serve = [python, "manager.py"]
    if host:
        serve += ["--host", str(host)]
    if port:
        serve += ["--port", str(port)]
    steps = []
    if auto_install:
        steps.append(([python, "module_deps.py"], True))
    steps.append(([python, "native_build.py", "--check"], True))
    steps.append((serve, False))
    return steps


def run_env(root=ROOT):
    env = dict(os.environ)
    tools = os.path.join(root, "tools")
    if os.path.isdir(tools):
        env["PATH"] = tools + os.pathsep + env.get("PATH", "")
    env.setdefault("PYTHON_JIT", "1")
    if not IS_WIN:
        env.setdefault("MALLOC_ARENA_MAX", "4")
    env["CIM_RESTARTABLE"] = "1"        # cmd_run starts it again when it exits RESTART_EXIT
    return env


def cmd_run(args, root=ROOT):
    """! @brief The server in the foreground (services, tasks and `launch` run this)."""
    st = load_state(root)
    port = args.port or st.get("port")
    python = find_python(root)
    os.chdir(root)
    out = None
    if args.log:
        os.makedirs(os.path.join(root, "logs"), exist_ok=True)
        out = open(os.path.join(root, LOGFILE), "a", encoding="utf-8", errors="replace")
    kw = {"cwd": root, "env": run_env(root), "stdout": out, "stderr": subprocess.STDOUT if out else None}
    if IS_WIN:
        kw["creationflags"] = NO_WINDOW
    auto = not (args.no_auto_install or os.environ.get("CIM_NO_AUTO_INSTALL"))
    steps = run_steps(python, port=port, host=args.host, auto_install=auto)
    run = {"proc": None, "stopping": False}

    def _stop(*_a):
        run["stopping"] = True
        try:
            if run["proc"] is not None:
                run["proc"].terminate()
        except OSError:
            pass
    for s in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGBREAK", None)):
        if s is not None:
            try:
                signal.signal(s, _stop)
            except (ValueError, OSError):
                pass
    try:
        while True:
            # the steps run again on a restart: a module enabled since gets its packages
            for argv, _wait in steps[:-1]:
                try:
                    subprocess.call(argv, **kw)
                except OSError as e:
                    print(f"warn: {argv[1]}: {e}", file=out or sys.stderr)
            if run["stopping"]:
                return 0
            proc = run["proc"] = subprocess.Popen(steps[-1][0], **kw)
            with open(os.path.join(root, PIDFILE), "w") as fh:
                fh.write(str(proc.pid))
            try:
                rc = proc.wait()
            except KeyboardInterrupt:
                _stop()
                rc = proc.wait()
            if rc != RESTART_EXIT or run["stopping"]:
                return rc
            print("==> restarting", file=out or sys.stderr, flush=True)
    finally:
        try:
            os.remove(os.path.join(root, PIDFILE))
        except OSError:
            pass


def cmd_launch(args, root=ROOT, wait=600):
    """! @brief Open the app: start it hidden when it isn't running, wait for it, then
    the browser. Started this way it runs until `stop` (or the computer shuts down)."""
    st = load_state(root)
    port = args.port or st["port"]
    if not is_up(port):
        argv = [find_python(root, windowless=True), os.path.join(root, "service.py"), "run", "--log",
                "--port", str(port)]
        kw = {"cwd": root, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL}
        if IS_WIN:
            kw["creationflags"] = NO_WINDOW | 0x00000008 | 0x00000200   # DETACHED_PROCESS | NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        subprocess.Popen(argv, **kw)
        began = time.time()
        while not is_up(port):
            if time.time() - began > wait:
                _notify(f"{TITLE} did not start within {wait // 60} minutes: see {os.path.join(root, LOGFILE)}")
                return 1
            time.sleep(1)
    if not args.no_browser:
        webbrowser.open(url(port))
    return 0


def _notify(msg):
    print(msg, file=sys.stderr)
    if IS_WIN and (sys.stderr is None or not sys.stderr.isatty()):      # pythonw: no console to read
        try:
            ctypes.windll.user32.MessageBoxW(None, msg, TITLE, 0x10)
        except Exception:
            pass


def _pid_alive(pid):
    if IS_WIN:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def cmd_stop(args, root=ROOT):
    """! @brief Stop the server: the service or task when that is how it runs, and the
    process this install started (its pid file)."""
    st = load_state(root)
    for argv in stop_plan(st, root):
        _call(argv, check=False)
    try:
        with open(os.path.join(root, PIDFILE)) as fh:
            pid = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        pid = 0
    if pid and _pid_alive(pid):
        if IS_WIN:
            _call(["taskkill", "/PID", str(pid), "/T", "/F"], check=False)
        else:
            try:
                os.kill(pid, signal.SIGTERM)
                for _ in range(30):
                    if not _pid_alive(pid):
                        break
                    time.sleep(0.5)
                else:
                    os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    try:
        os.remove(os.path.join(root, PIDFILE))
    except OSError:
        pass
    return 0


def stop_plan(st, root=ROOT):
    """! @brief Commands that stop a server started by the chosen mode."""
    mode = st.get("mode")
    if IS_WIN:
        if mode == "service":
            return [[winsw_exe(root), "stop"]]
        if mode in ("logon", "startup"):
            return [["schtasks", "/End", "/TN", task_name(mode)]]
        return []
    if mode == "service" and st.get("scope") == "system":
        return [["systemctl", "stop", UNIT]]
    if mode in ("service", "logon") and st.get("scope") != "autostart":
        return [["systemctl", "--user", "stop", UNIT]]
    return []


def cmd_status(args, root=ROOT):
    st = load_state(root)
    up = is_up(st["port"])
    print(json.dumps({**st, "running": up, "url": url(st["port"]), "root": root}, indent=2))
    return 0 if up else 3


# -- install / remove: the plans --------------------------------------------------------
# A plan is a list of steps: ("write", path, text, encoding), ("run", argv), ("delete", path),
# ("cron", line-or-None). Plans are built without touching anything (tests check them);
# apply() carries them out.
UNIT = "customimagemanager.service"


def task_name(mode):
    return f"{NAME} ({'sign-in' if mode == 'logon' else 'startup'})"


def winsw_exe(root=ROOT):
    return os.path.join(root, "tools", "cim-service.exe")


def _xml(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def windows_task_xml(mode, root, user_sid=None, port=8000):
    """! @brief A Task Scheduler definition: at startup as SYSTEM, or at sign-in as the
    user (its SID). Runs hidden (pythonw), never times out, starts again if missed."""
    pyw = find_python(root, windowless=True)
    args = f'"{os.path.join(root, "service.py")}" run --log --port {int(port)}'
    if mode == "startup":
        trigger = "<BootTrigger><Enabled>true</Enabled><Delay>PT30S</Delay></BootTrigger>"
        principal = ("<UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel>")
    else:
        uid = f"<UserId>{_xml(user_sid)}</UserId>" if user_sid else ""
        trigger = f"<LogonTrigger><Enabled>true</Enabled>{uid}</LogonTrigger>"
        principal = f"{uid}<LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{_xml(TITLE)}: the server ({mode})</Description></RegistrationInfo>
  <Triggers>{trigger}</Triggers>
  <Principals><Principal id="Author">{principal}</Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{_xml(pyw)}</Command>
    <Arguments>{_xml(args)}</Arguments>
    <WorkingDirectory>{_xml(root)}</WorkingDirectory>
  </Exec></Actions>
</Task>
"""


def winsw_xml(root, port=8000):
    """! @brief WinSW's definition of the Windows service (beside tools\\cim-service.exe)."""
    py = find_python(root)
    return f"""<service>
  <id>{NAME}</id>
  <name>{_xml(TITLE)}</name>
  <description>{_xml(TITLE)}: the server, on port {int(port)}.</description>
  <executable>{_xml(py)}</executable>
  <arguments>"{_xml(os.path.join(root, 'service.py'))}" run --log --port {int(port)}</arguments>
  <workingdirectory>{_xml(root)}</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <onfailure action="restart" delay="10 sec"/>
  <onfailure action="restart" delay="30 sec"/>
  <resetfailure>1 hour</resetfailure>
  <stoptimeout>30 sec</stoptimeout>
  <logpath>{_xml(os.path.join(root, 'logs'))}</logpath>
  <log mode="roll-by-size"><sizeThreshold>10240</sizeThreshold><keepFiles>3</keepFiles></log>
</service>
"""


def systemd_unit(root, port=8000, user=None, wanted_by="default.target"):
    """! @brief A systemd unit running `service.py run` (system unit: User=; user unit: none)."""
    py = find_python(root)
    lines = ["[Unit]", f"Description={TITLE}", "After=network-online.target", "Wants=network-online.target", "",
             "[Service]", "Type=simple"]
    if user:
        lines.append(f"User={user}")
    lines += [f"WorkingDirectory={root}",
              f"ExecStart={shlex.quote(py)} {shlex.quote(os.path.join(root, 'service.py'))} run --log --port {int(port)}",
              "Restart=on-failure", "RestartSec=10", "TimeoutStopSec=30", "",
              "[Install]", f"WantedBy={wanted_by}", ""]
    return "\n".join(lines)


def autostart_desktop(root):
    py = find_python(root)
    return ("[Desktop Entry]\nType=Application\nName=" + TITLE + " (server)\n"
            f"Exec={shlex.quote(py)} {shlex.quote(os.path.join(root, 'service.py'))} launch --no-browser\n"
            "X-GNOME-Autostart-enabled=true\nNoDisplay=true\n")


def _have(cmd):
    return which(cmd) is not None


def _systemd_user_ok():
    if not _have("systemctl"):
        return False
    try:
        return subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _owner(path):
    if pwd is None:
        return None
    try:
        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (KeyError, OSError):
        return None


def _is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def install_plan(mode, root=ROOT, port=8000, user_sid=None, grant_sid=None, platform=None,
                 systemd_user=None, is_root=None, home=None):
    """! @brief The steps that make the app start in `mode` (and the state to keep).
    @param platform      "windows" / "linux" (default: this machine).
    @param systemd_user  Linux: whether `systemctl --user` works (default: ask it).
    @return (steps, state)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    platform = platform or ("windows" if IS_WIN else "linux")
    st = {"mode": mode, "port": int(port)}
    steps = []
    if platform == "windows":
        if grant_sid:
            # the person installing may change the folder (modules install their deps
            # into it); everyone else keeps Program Files' read-only rights
            steps.append(("run", ["icacls", root, "/grant", f"*{grant_sid}:(OI)(CI)M", "/Q"]))
        if mode in ("logon", "startup"):
            if user_sid:
                st["user"] = user_sid
            xml = os.path.join(root, "data", f"task-{mode}.xml")
            steps.append(("write", xml, windows_task_xml(mode, root, user_sid, port), "utf-16"))
            steps.append(("run", ["schtasks", "/Create", "/F", "/TN", task_name(mode), "/XML", xml]))
            steps.append(("run", ["schtasks", "/Run", "/TN", task_name(mode)]))
        elif mode == "service":
            exe = winsw_exe(root)
            steps.append(("write", os.path.splitext(exe)[0] + ".xml", winsw_xml(root, port), "utf-8"))
            steps.append(("run", [exe, "install"]))
            steps.append(("run", [exe, "start"]))
        return steps, st
    # linux
    home = home or os.path.expanduser("~")
    is_root = _is_root() if is_root is None else is_root
    user_units = os.path.join(home, ".config", "systemd", "user")
    if mode == "logon":
        ok = _systemd_user_ok() if systemd_user is None else systemd_user
        if ok:
            st["scope"] = "user"
            steps += [("write", os.path.join(user_units, UNIT), systemd_unit(root, port), "utf-8"),
                      ("run", ["systemctl", "--user", "daemon-reload"]),
                      ("run", ["systemctl", "--user", "enable", "--now", UNIT])]
        else:
            st["scope"] = "autostart"
            steps.append(("write", os.path.join(home, ".config", "autostart", "customimagemanager.desktop"),
                          autostart_desktop(root), "utf-8"))
    elif mode == "startup":
        py = find_python(root)
        line = (f"@reboot cd {shlex.quote(root)} && {shlex.quote(py)} service.py run --log "
                f"--port {int(port)} {CRON_TAG}")
        steps.append(("cron", line))
    elif mode == "service":
        if is_root:
            st["scope"] = "system"
            owner = _owner(root)
            unit = systemd_unit(root, port, user=owner if owner and owner != "root" else None,
                                wanted_by="multi-user.target")
            steps += [("write", os.path.join("/etc/systemd/system", UNIT), unit, "utf-8"),
                      ("run", ["systemctl", "daemon-reload"]),
                      ("run", ["systemctl", "enable", "--now", UNIT])]
        else:
            ok = _systemd_user_ok() if systemd_user is None else systemd_user
            if not ok:
                raise RuntimeError("no systemd user session here: run the installer with sudo for a "
                                   "system service, or pick --mode startup (crontab @reboot)")
            st["scope"] = "user"
            steps += [("write", os.path.join(user_units, UNIT), systemd_unit(root, port), "utf-8"),
                      ("run", ["systemctl", "--user", "daemon-reload"]),
                      ("run", ["systemctl", "--user", "enable", "--now", UNIT]),
                      # a user unit starts at boot, before anyone signs in, only with lingering on
                      ("run", ["loginctl", "enable-linger", getpass.getuser()])]
    return steps, st


def remove_plan(st, root=ROOT, platform=None, home=None):
    """! @brief The steps that undo `install` for the state it kept."""
    platform = platform or ("windows" if IS_WIN else "linux")
    mode = st.get("mode", "none")
    steps = []
    if platform == "windows":
        if mode in ("logon", "startup"):
            steps.append(("run", ["schtasks", "/End", "/TN", task_name(mode)]))
            steps.append(("run", ["schtasks", "/Delete", "/F", "/TN", task_name(mode)]))
            steps.append(("delete", os.path.join(root, "data", f"task-{mode}.xml")))
        elif mode == "service":
            exe = winsw_exe(root)
            steps += [("run", [exe, "stop"]), ("run", [exe, "uninstall"])]
        return steps
    home = home or os.path.expanduser("~")
    scope = st.get("scope")
    if mode == "startup":
        steps.append(("cron", None))
    elif scope == "system":
        steps += [("run", ["systemctl", "disable", "--now", UNIT]),
                  ("delete", os.path.join("/etc/systemd/system", UNIT)),
                  ("run", ["systemctl", "daemon-reload"])]
    elif scope == "user":
        steps += [("run", ["systemctl", "--user", "disable", "--now", UNIT]),
                  ("delete", os.path.join(home, ".config", "systemd", "user", UNIT)),
                  ("run", ["systemctl", "--user", "daemon-reload"])]
    elif scope == "autostart":
        steps.append(("delete", os.path.join(home, ".config", "autostart", "customimagemanager.desktop")))
    return steps


def cron_edit(current, line):
    """! @brief The crontab text with this app's @reboot line set (line) or dropped (None)."""
    kept = [ln for ln in (current or "").splitlines() if not ln.rstrip().endswith(CRON_TAG)]
    if line:
        kept.append(line)
    return "\n".join(kept) + ("\n" if kept else "")


def _call(argv, check=True):
    print("+ " + " ".join(argv), flush=True)
    try:
        r = subprocess.run(argv, capture_output=True, text=True)
    except OSError as e:
        if check:
            raise RuntimeError(f"{argv[0]}: {e}")
        return None
    if r.stdout.strip():
        print(r.stdout.strip())
    if r.returncode != 0:
        if check:
            raise RuntimeError(f"{' '.join(argv)} failed ({r.returncode}): {(r.stderr or r.stdout).strip()}")
        print((r.stderr or "").strip(), file=sys.stderr)
    return r


def apply(steps, tolerant=False):
    """! @brief Carry out a plan. tolerant: keep going past a failed command (remove)."""
    for step in steps:
        kind = step[0]
        if kind == "write":
            _, path, text, enc = step
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding=enc, newline="\r\n" if enc == "utf-16" else None) as fh:
                fh.write(text)
        elif kind == "delete":
            try:
                os.remove(step[1])
            except OSError:
                pass
        elif kind == "cron":
            if not _have("crontab"):
                if step[1] and not tolerant:
                    raise RuntimeError("no crontab here: pick another --mode")
                continue
            cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            new = cron_edit(cur.stdout if cur.returncode == 0 else "", step[1])
            with tempfile.NamedTemporaryFile("w", suffix=".cron", delete=False) as fh:
                fh.write(new)
            try:
                _call(["crontab", fh.name], check=not tolerant)
            finally:
                os.remove(fh.name)
        elif kind == "run":
            _call(step[1], check=not tolerant)


def _show(steps):
    for s in steps:
        if s[0] == "write":
            print(f"write {s[1]}:\n{s[2]}")
        elif s[0] == "run":
            print("run   " + " ".join(s[1]))
        else:
            print(f"{s[0]:<5} {s[1]}")


def cmd_install(args, root=ROOT):
    old = load_state(root)
    if not args.dry_run and os.path.exists(os.path.join(root, STATE)):
        apply(remove_plan(old, root), tolerant=True)        # a new mode replaces the old one
    steps, st = install_plan(args.mode, root, port=args.port or old.get("port", 8000),
                             user_sid=args.user, grant_sid=args.grant)
    if args.dry_run:
        _show(steps)
        return 0
    apply(steps)
    save_state(st, root)
    print(f"{TITLE}: start mode {args.mode}, {url(st['port'])}")
    return 0


def cmd_remove(args, root=ROOT):
    st = load_state(root)
    steps = remove_plan(st, root)
    if args.dry_run:
        _show(steps)
        return 0
    apply(steps, tolerant=True)
    cmd_stop(args, root)
    save_state({"mode": "none", "port": st.get("port", 8000)}, root)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="service.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="the server in the foreground")
    p.add_argument("--log", action="store_true", help=f"output to {LOGFILE}")
    p.add_argument("--port", type=int)
    p.add_argument("--host")
    p.add_argument("--no-auto-install", action="store_true")
    p = sub.add_parser("launch", help="start it hidden if needed, then open the browser")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--port", type=int)
    sub.add_parser("stop", help="stop it")
    sub.add_parser("status", help="mode, port and whether it answers")
    p = sub.add_parser("install", help="make it start by itself")
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--port", type=int)
    p.add_argument("--user", help="Windows: the SID a sign-in task runs as")
    p.add_argument("--grant", help="Windows: a SID that may change the install folder")
    p.add_argument("--dry-run", action="store_true", help="show what would be done")
    p = sub.add_parser("remove", help="undo install")
    p.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    fn = {"run": cmd_run, "launch": cmd_launch, "stop": cmd_stop, "status": cmd_status,
          "install": cmd_install, "remove": cmd_remove}[args.cmd]
    try:
        return fn(args) or 0
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
