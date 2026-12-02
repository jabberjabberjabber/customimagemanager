"""! @file
@brief service.py: the start modes the installers set up (plans, checked without
touching the machine) and a real launch / status / stop round trip on a stub server."""
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import service  # noqa: E402

TASK_NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


def _runs(steps):
    return [s[1] for s in steps if s[0] == "run"]


def _writes(steps):
    return {s[1]: s[2] for s in steps if s[0] == "write"}


def test_modes_are_checked():
    with pytest.raises(ValueError):
        service.install_plan("sometimes", "/x")


# -- Windows ----------------------------------------------------------------------------
def test_windows_none_only_grants_the_installer_the_folder():
    steps, st = service.install_plan("none", r"C:\CIM", grant_sid="S-1-5-21-1", platform="windows")
    assert _runs(steps) == [["icacls", r"C:\CIM", "/grant", "*S-1-5-21-1:(OI)(CI)M", "/Q"]]
    assert st == {"mode": "none", "port": 8000}


@pytest.mark.parametrize("mode", ["logon", "startup"])
def test_windows_tasks(mode):
    steps, st = service.install_plan(mode, r"C:\CIM", port=8123, user_sid="S-1-5-21-9", platform="windows")
    name = service.task_name(mode)
    runs = _runs(steps)
    assert runs[0][:5] == ["schtasks", "/Create", "/F", "/TN", name] and runs[0][5] == "/XML"
    assert runs[1] == ["schtasks", "/Run", "/TN", name]
    (path, xml), = _writes(steps).items()
    assert path == runs[0][6]
    t = ET.fromstring(xml.replace('encoding="UTF-16"', ""))          # well-formed Task XML
    trig = t.find(f"{TASK_NS}Triggers")[0].tag
    principal = t.find(f"{TASK_NS}Principals/{TASK_NS}Principal")
    args = t.find(f"{TASK_NS}Actions/{TASK_NS}Exec/{TASK_NS}Arguments").text
    assert "service.py" in args and "run --log --port 8123" in args
    assert t.find(f"{TASK_NS}Settings/{TASK_NS}ExecutionTimeLimit").text == "PT0S"
    if mode == "startup":
        assert trig == f"{TASK_NS}BootTrigger" and principal.find(f"{TASK_NS}UserId").text == "S-1-5-18"
    else:
        assert trig == f"{TASK_NS}LogonTrigger" and principal.find(f"{TASK_NS}UserId").text == "S-1-5-21-9"
        assert principal.find(f"{TASK_NS}LogonType").text == "InteractiveToken"
    assert st["user"] == "S-1-5-21-9" and st["port"] == 8123
    rm = service.remove_plan(st, r"C:\CIM", platform="windows")
    assert ["schtasks", "/Delete", "/F", "/TN", name] in _runs(rm)


def test_windows_service_is_winsw():
    steps, st = service.install_plan("service", r"C:\CIM", platform="windows")
    exe = service.winsw_exe(r"C:\CIM")
    assert _runs(steps) == [[exe, "install"], [exe, "start"]]
    (path, xml), = _writes(steps).items()
    assert path == os.path.splitext(exe)[0] + ".xml"
    s = ET.fromstring(xml)
    assert s.find("id").text == service.NAME and s.find("startmode").text == "Automatic"
    assert "run --log --port 8000" in s.find("arguments").text
    assert s.find("onfailure").get("action") == "restart"
    assert _runs(service.remove_plan(st, r"C:\CIM", platform="windows")) == [[exe, "stop"], [exe, "uninstall"]]


def test_xml_escapes_odd_paths():
    xml = service.windows_task_xml("startup", r"C:\A & B <x>", None)
    ET.fromstring(xml.replace('encoding="UTF-16"', ""))
    ET.fromstring(service.winsw_xml(r"C:\A & B <x>"))


# -- Linux ------------------------------------------------------------------------------
@pytest.mark.skipif(os.name == "nt", reason="systemd / crontab plans: built on Linux only")
def test_linux_logon_is_a_user_unit_or_autostart(tmp_path):
    steps, st = service.install_plan("logon", "/opt/cim", platform="linux", systemd_user=True,
                                     home=str(tmp_path))
    unit = _writes(steps)[str(tmp_path / ".config/systemd/user" / service.UNIT)]
    assert "ExecStart=" in unit and "service.py run --log --port 8000" in unit and "User=" not in unit
    assert ["systemctl", "--user", "enable", "--now", service.UNIT] in _runs(steps)
    assert st["scope"] == "user"
    steps, st = service.install_plan("logon", "/opt/cim", platform="linux", systemd_user=False,
                                     home=str(tmp_path))
    desk = _writes(steps)[str(tmp_path / ".config/autostart/customimagemanager.desktop")]
    assert "launch --no-browser" in desk and st["scope"] == "autostart"
    assert service.remove_plan(st, "/opt/cim", platform="linux", home=str(tmp_path)) == [
        ("delete", str(tmp_path / ".config/autostart/customimagemanager.desktop"))]


@pytest.mark.skipif(os.name == "nt", reason="systemd / crontab plans: built on Linux only")
def test_linux_service_system_or_user_with_linger(tmp_path):
    steps, st = service.install_plan("service", str(tmp_path), platform="linux", is_root=True)
    unit = _writes(steps)["/etc/systemd/system/" + service.UNIT]
    assert "WantedBy=multi-user.target" in unit and "Restart=on-failure" in unit
    assert st["scope"] == "system"
    assert ["systemctl", "disable", "--now", service.UNIT] in _runs(service.remove_plan(st, str(tmp_path),
                                                                                         platform="linux"))
    steps, st = service.install_plan("service", "/opt/cim", platform="linux", is_root=False, systemd_user=True,
                                     home=str(tmp_path))
    assert _runs(steps)[-1][:2] == ["loginctl", "enable-linger"]
    with pytest.raises(RuntimeError):
        service.install_plan("service", "/opt/cim", platform="linux", is_root=False, systemd_user=False)


@pytest.mark.skipif(os.name == "nt", reason="systemd / crontab plans: built on Linux only")
def test_linux_startup_is_a_reboot_cron_line():
    steps, st = service.install_plan("startup", "/opt/my cim", platform="linux")
    (kind, line), = steps
    assert kind == "cron" and line.startswith("@reboot cd '/opt/my cim' && ") and line.endswith(service.CRON_TAG)
    cur = "MAILTO=x\n0 3 * * * backup\n"
    once = service.cron_edit(cur, line)
    assert service.cron_edit(once, line) == once                        # set twice: one line
    assert once.count("@reboot") == 1 and "0 3 * * * backup" in once
    assert service.cron_edit(once, None) == cur                         # removed: back as it was
    assert service.remove_plan(st, "/opt/my cim", platform="linux") == [("cron", None)]


def test_run_steps_match_run_sh():
    st = service.run_steps("py", port=8001)
    assert [a for a, _ in st] == [["py", "module_deps.py"], ["py", "native_build.py", "--check"],
                                  ["py", "manager.py", "--port", "8001"]]
    assert [a[1] for a, _ in service.run_steps("py", auto_install=False)] == ["native_build.py", "manager.py"]


def test_install_and_remove_keep_the_state(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    shutil.copy(os.path.join(ROOT, "service.py"), root / "service.py")
    monkeypatch.setattr(service, "apply", lambda steps, tolerant=False: None)
    args = type("A", (), {"mode": "none", "port": 8077, "user": None, "grant": None, "dry_run": False})
    assert service.cmd_install(args, root=str(root)) == 0
    assert json.load(open(root / "data" / "service.json")) == {"mode": "none", "port": 8077}
    assert service.load_state(str(root))["port"] == 8077


# -- a real round trip: launch starts it hidden, status sees it, stop ends it -------------
STUB = textwrap.dedent('''
    import http.server, sys
    port = int(sys.argv[sys.argv.index("--port") + 1])
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path.startswith("/api/auth/config") else 404)
            self.end_headers(); self.wfile.write(b"{}")
        def log_message(self, *a): pass
    print("stub up on", port, flush=True)
    http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
''')


def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_launch_status_stop_round_trip(tmp_path):
    root = tmp_path / "app"
    (root / "logs").mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "service.py"), root / "service.py")
    (root / "manager.py").write_text(STUB)
    (root / "native_build.py").write_text("")
    (root / "module_deps.py").write_text("print('deps checked')")
    port = _free_port()
    py = [sys.executable, str(root / "service.py")]
    r = subprocess.run(py + ["launch", "--no-browser", "--port", str(port)], cwd=root, timeout=90,
                       capture_output=True, text=True)
    try:
        assert r.returncode == 0, r.stderr
        assert service.is_up(port)
        pid = int((root / "logs" / "server.pid").read_text())
        assert pid > 0
        log = (root / "logs" / "server_console.log").read_text()
        assert "deps checked" in log and "stub up on" in log
        # launching again finds it running and starts nothing new
        assert subprocess.run(py + ["launch", "--no-browser", "--port", str(port)], cwd=root,
                              timeout=30).returncode == 0
        assert int((root / "logs" / "server.pid").read_text()) == pid
    finally:
        subprocess.run(py + ["stop"], cwd=root, timeout=60)
    for _ in range(40):
        if not service.is_up(port, timeout=0.5):
            break
        time.sleep(0.25)
    assert not service.is_up(port, timeout=0.5)
    assert not (root / "logs" / "server.pid").exists()


def test_run_starts_the_server_again_when_it_asks(tmp_path, monkeypatch):
    """Settings > Restart server: the server exits RESTART_EXIT and `run` (what systemd,
    the Windows service and the scheduled tasks start) runs the steps and the server again."""
    monkeypatch.chdir(tmp_path)                   # cmd_run moves into the root: undone after
    (tmp_path / "logs").mkdir()
    count = tmp_path / "count"
    server = textwrap.dedent(f"""
        import os, sys
        p = {str(count)!r}
        n = int(open(p).read()) + 1 if os.path.exists(p) else 1
        open(p, "w").write(str(n))
        assert os.environ.get("CIM_RESTARTABLE") == "1"
        sys.exit({service.RESTART_EXIT} if n == 1 else 3)
    """)
    steps = tmp_path / "steps"
    monkeypatch.setattr(service, "find_python", lambda root: sys.executable)
    monkeypatch.setattr(service, "run_steps", lambda python, **kw: [
        ([python, "-c", f"open({str(steps)!r}, 'a').write('x')"], True), ([python, "-c", server], False)])
    args = type("A", (), {"port": None, "log": False, "host": None, "no_auto_install": True})()
    assert service.cmd_run(args, root=str(tmp_path)) == 3        # the second run's own code
    assert count.read_text() == "2" and steps.read_text() == "xx"
    assert not (tmp_path / service.PIDFILE).exists()
