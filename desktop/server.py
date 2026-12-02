"""! @file
@brief The desktop app's server: use one that is already running, or start a
private one on 127.0.0.1 and stop it again when the window closes.

Starting does what run.sh / run.bat do (module dep check, stale native build check,
then manager.py), in Python so it is the same on every platform and never stops at
a `pause`. The server's output goes to logs/desktop_server.log.
"""

import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")
## @brief The server's "start me again" exit status (manager.py RESTART_EXIT, service.py).
RESTART_EXIT = 75


def find_python(root=ROOT):
    """! @brief The interpreter the server runs under: the install's venv, a portable
    release's python/ (portable.py), else the one running the desktop app."""
    for rel in (("venv", "bin", "python"), ("venv", "Scripts", "python.exe"),
                ("python", "bin", "python"), ("python", "python.exe")):
        p = os.path.join(root, *rel)
        if os.path.isfile(p):
            return p
    return sys.executable


def is_local(url):
    """! @brief True when `url` points at this machine (a server the app may start)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    return host in LOCAL_HOSTS or host == "[::1]"


def port_of(url):
    """! @brief The port of `url` (80 / 443 when it has none)."""
    parts = urllib.parse.urlsplit(url)
    return parts.port or (443 if parts.scheme == "https" else 80)


def is_up(url, timeout=2.0):
    """! @brief True when a customimagemanager answers at `url`."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/auth/config", timeout=timeout) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return e.code == 404          # an old server without the auth endpoint
    except (urllib.error.URLError, OSError, ValueError):
        return False


def launch_steps(python, port, auto_install=True):
    """! @brief The commands that start a server, in order (the run.sh sequence).
    @return [(argv, wait)]: wait=True steps finish before the next starts.
    """
    steps = []
    if auto_install:
        steps.append(([python, "module_deps.py"], True))
    steps.append(([python, "native_build.py", "--check"], True))
    steps.append(([python, "manager.py", "--host", "127.0.0.1", "--port", str(port)], False))
    return steps


class ServerManager:
    """! @brief Attaches to the server at `url`, or starts one there when it is local.

    `state` is one of "idle", "starting", "running" (we started it), "attached"
    (it was already there), "remote", "stopped" or "failed"; `message` says why.
    """

    def __init__(self, url, root=ROOT, python=None, auto_install=None, log_path=None):
        self.url = url.rstrip("/")
        self.root = root
        self.python = python or find_python(root)
        self.auto_install = auto_install
        self.log_path = log_path or os.path.join(root, "logs", "desktop_server.log")
        self.proc = None
        self.state = "idle"
        self.message = ""
        self._lock = threading.Lock()

    @property
    def owned(self):
        """! @brief True while a server this app started is running."""
        return self.proc is not None and self.proc.poll() is None

    def ensure(self, start=True, timeout=None, on_progress=None):
        """! @brief Make the server reachable: attach, or start it and wait for it.
        @param start        start a local server when none answers.
        @param timeout      seconds to wait for a started server; None (the default) waits
                            as long as it runs: before it answers, a big library on a slow
                            disk can take many minutes to re-index, and that is progress,
                            not a hang. Only the server exiting ends the wait.
        @param on_progress  fn(text): what the server is doing (its log's last line).
        @return True when the server answers.
        """
        say = on_progress or (lambda text: None)
        if is_up(self.url):
            self.state = "attached" if is_local(self.url) else "remote"
            self.message = "connected to " + self.url
            return True
        if not is_local(self.url):
            self.state, self.message = "failed", "no server answers at " + self.url
            return False
        if not start:
            self.state, self.message = "stopped", "no server running at " + self.url
            return False
        if not os.path.isfile(os.path.join(self.root, "manager.py")):
            self.state, self.message = "failed", "manager.py not found in " + self.root
            return False
        self.start(say)
        began = time.time()
        while timeout is None or time.time() - began < timeout:
            if self.proc is not None and self.proc.poll() is not None:
                self.state = "failed"
                self.message = "the server exited (code {}); see {}".format(
                    self.proc.returncode, self.log_path)
                self.proc = None
                return False
            if is_up(self.url, timeout=1.0):
                self.state, self.message = "running", "local server on " + self.url
                return True
            last = (self.log_tail(1) or "").strip()
            say("starting the local server ({}s): {}".format(int(time.time() - began), last[:160]))
            time.sleep(1.0)
        self.state, self.message = "failed", "the server did not answer within {}s; see {}".format(
            int(timeout), self.log_path)
        return False

    def start(self, say=lambda text: None):
        """! @brief Run the preparation steps, then start manager.py in the background."""
        with self._lock:
            if self.owned:
                return
            self.state = "starting"
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            env = dict(os.environ)
            env.setdefault("PYTHON_JIT", "1")
            env["CIM_RESTARTABLE"] = "1"      # await_restart starts it again on RESTART_EXIT
            tools = os.path.join(self.root, "tools")
            if os.path.isdir(tools):
                env["PATH"] = tools + os.pathsep + env.get("PATH", "")
            log = open(self.log_path, "ab")
            for argv, wait in launch_steps(self.python, port_of(self.url), self.auto_install):
                if wait:
                    say("preparing: " + " ".join(os.path.basename(a) for a in argv[1:]))
                    try:
                        subprocess.run(argv, cwd=self.root, env=env, stdout=log,
                                       stderr=subprocess.STDOUT, timeout=900)
                    except (OSError, subprocess.SubprocessError) as e:
                        log.write("desktop: step {} failed: {}\n".format(argv[1], e).encode())
                    continue
                kw = {}
                if os.name == "nt":
                    kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    kw["start_new_session"] = True
                self.proc = subprocess.Popen(argv, cwd=self.root, env=env, stdout=log,
                                             stderr=subprocess.STDOUT, **kw)
            log.close()

    def stop(self, timeout=15.0):
        """! @brief Stop the server this app started (an attached one is left alone).
        Interrupt first, so the server's shutdown hooks run; kill if it hangs.
        """
        with self._lock:
            proc, self.proc = self.proc, None
            if proc is None or proc.poll() is not None:
                return
            try:
                if os.name == "nt":
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    os.killpg(proc.pid, signal.SIGINT)
                proc.wait(timeout)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(5)
            self.state, self.message = "stopped", "local server stopped"

    def restart(self, on_progress=None):
        """! @brief Stop the local server and start it again (module changes need this)."""
        if not is_local(self.url):
            return False
        if not self.owned:
            # someone else's server: only ours can be restarted from here
            self.message = "the running server was not started by this app; restart it there"
            return False
        self.stop()
        return self.ensure(start=True, on_progress=on_progress)

    def await_restart(self, on_progress=None, timeout=600):
        """! @brief The server was asked to restart (Settings > General > Restart server): wait
        for it to stop and come back. One this app started exits RESTART_EXIT and is started
        again here (its steps rerun); any other is started again by its own launcher.
        @return True when it answers again."""
        say = on_progress or (lambda text: None)
        proc = self.proc
        began = time.time()
        while time.time() - began < 60:                 # the old process goes
            if proc is not None:
                if proc.poll() is not None:
                    break
            elif not is_up(self.url, timeout=1.0):
                break
            time.sleep(0.3)
        if proc is not None:
            if proc.poll() is None:
                self.state, self.message = "failed", "the server did not stop"
                return False
            self.proc = None
            if proc.returncode != RESTART_EXIT:
                self.state = "failed"
                self.message = "the server exited (code {}); see {}".format(proc.returncode, self.log_path)
                return False
            say("restarting the local server")
            return self.ensure(start=True, on_progress=on_progress)
        while time.time() - began < timeout:
            if is_up(self.url, timeout=1.0):
                self.state = "attached" if is_local(self.url) else "remote"
                self.message = "reconnected to " + self.url
                return True
            say("waiting for the server to come back ({}s)".format(int(time.time() - began)))
            time.sleep(1.0)
        self.state = "failed"
        self.message = "the server did not come back within {}s".format(int(timeout))
        return False

    def log_tail(self, lines=200):
        """! @brief The last lines of the started server's log."""
        try:
            with open(self.log_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 64 * 1024))
                text = f.read().decode("utf-8", "replace")
        except OSError:
            return ""
        return "\n".join(text.splitlines()[-lines:])