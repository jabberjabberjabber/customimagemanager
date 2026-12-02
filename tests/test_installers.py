"""! @file
@brief The installers: the Linux .run (built from a small stand-in portable build and
really installed, started, updated and removed in a temp folder) and the Windows MSI
source (well-formed, wired to service.py; it is built and installed on the Windows
runner by the portable workflow)."""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import textwrap
import time
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "packaging"))
import service  # noqa: E402
from test_service import STUB, _free_port  # noqa: E402

WIX = "{http://wixtoolset.org/schemas/v4/wxs}"


# -- Windows: the .wxs --------------------------------------------------------------------
def test_msi_source_is_wired_to_service_py():
    t = ET.parse(os.path.join(ROOT, "packaging", "windows", "cim.wxs")).getroot()
    pkg = t.find(f"{WIX}Package")
    assert pkg.get("Scope") == "perMachine" and pkg.find(f"{WIX}MajorUpgrade") is not None
    props = {p.get("Id"): p for p in t.iter(f"{WIX}SetProperty")}
    setup = props["CimSetup"].get("Value")
    assert "service.py&quot;" not in setup and 'service.py" install --mode=[STARTMODE] --port=[CIMPORT]' in setup
    assert "--grant=[CIM_USERSID]" in setup and "--user=[CIM_USERSID]" in setup
    assert 'service.py" remove' in props["CimRemove"].get("Value")
    radios = [r.get("Value") for r in t.iter(f"{WIX}RadioButton")]
    assert radios == list(service.MODES)          # the page offers exactly what service.py does
    seq = {c.get("Action"): c.get("Condition") for c in t.iter(f"{WIX}Custom")}
    assert seq["CimRemove"] == 'REMOVE~="ALL"' and "NOT" in seq["CimSetup"]
    shortcuts = {s.get("Id"): s for s in t.iter(f"{WIX}Shortcut")}
    assert "launch" in shortcuts["OpenApp"].get("Arguments") and "stop" in shortcuts["StopApp"].get("Arguments")
    assert os.path.isfile(os.path.join(ROOT, "packaging", "windows", "cim.ico"))


def test_msi_build_command_and_version():
    import build_msi
    assert build_msi.msi_version("0.9.0") == "0.9.0"
    assert build_msi.msi_version("1.2-dev3") == "1.2.3" and build_msi.msi_version("300.1.1") == "255.1.1"
    cmd = build_msi.wix_command("C:\\app", "0.9.0", "out.msi")
    assert cmd[:3] == ["wix", "build", build_msi.WXS] and "AppDir=C:\\app" in cmd and "Version=0.9.0" in cmd
    assert cmd.count("-ext") == 2


# -- Linux: the .run, for real ------------------------------------------------------------
def _fake_portable(tmp_path):
    """! @brief A stand-in for the portable .tar.gz: service.py, a stub server, a python/ link."""
    top = tmp_path / "src" / "CustomImageManager-v9.9.9-linux-x86_64"
    (top / "python" / "bin").mkdir(parents=True)
    py = top / "python" / "bin" / "python3"            # this Python, through a wrapper (a link
    py.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')   # out of the archive is refused)
    py.chmod(0o755)
    shutil.copy(os.path.join(ROOT, "service.py"), top / "service.py")
    (top / "manager.py").write_text(STUB)
    (top / "native_build.py").write_text("")
    (top / "module_deps.py").write_text("")
    (top / "VERSION").write_text("9.9.9\n")
    for d in ("media", "data", "logs", "models"):
        (top / d).mkdir()
    arc = tmp_path / "portable.tar.gz"
    with tarfile.open(arc, "w:gz") as t:
        t.add(top, arcname=top.name)
    return arc


@pytest.mark.skipif(os.name == "nt", reason="the Linux installer")
def test_linux_run_installer_installs_starts_updates_and_removes(tmp_path):
    import build_installer_linux as bil
    run = bil.build(str(_fake_portable(tmp_path)), str(tmp_path / "cim.run"))
    with tarfile.open(fileobj=__import__("io").BytesIO(open(run, "rb").read().split(bil.MARK, 1)[1])) as t:
        assert any(n.endswith("/customimagemanager.png") for n in t.getnames())
    home, prefix = tmp_path / "home", tmp_path / "inst"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), CIM_INSTALL_BIN=str(home / "bin"),
               CIM_INSTALL_APPS=str(home / "apps"), CIM_INSTALL_ICONS=str(home / "icons"),
               PATH="/usr/bin:/bin:" + os.environ.get("PATH", ""))
    env.pop("SUDO_USER", None)
    port = _free_port()

    def install(*extra):
        r = subprocess.run(["sh", run, "--yes", "--prefix", str(prefix), *extra], env=env, capture_output=True,
                           text=True, timeout=120, stdin=subprocess.DEVNULL)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    out = install("--mode", "none", "--port", str(port))
    assert "start mode: none" in out
    cmd = home / "bin" / "customimagemanager"
    desk = (home / "apps" / "customimagemanager.desktop").read_text()
    assert f'Exec="{cmd}" launch' in desk and "Icon=customimagemanager" in desk
    assert (home / "icons" / "customimagemanager.png").is_file()
    assert (prefix / ".installed-by-installer").is_file() and (prefix / "uninstall.sh").is_file()
    assert json.load(open(prefix / "data" / "service.json")) == {"mode": "none", "port": port}
    # the menu entry's command starts it, hidden, and stops it
    r = subprocess.run([str(cmd), "launch", "--no-browser"], env=env, timeout=90, capture_output=True, text=True)
    try:
        assert r.returncode == 0, r.stderr
        assert service.is_up(port)
    finally:
        subprocess.run([str(cmd), "stop"], env=env, timeout=60)
    for _ in range(40):
        if not service.is_up(port, timeout=0.5):
            break
        time.sleep(0.25)
    assert not service.is_up(port, timeout=0.5)
    # running it again updates: the library, settings and start mode stay
    (prefix / "media" / "photo.jpg").write_bytes(b"mine")
    (prefix / "app_config.json").write_text("{}")
    out = install()
    assert "updating" in out and "start mode: none" in out
    assert (prefix / "media" / "photo.jpg").read_bytes() == b"mine" and (prefix / "app_config.json").exists()
    assert json.load(open(prefix / "data" / "service.json"))["port"] == port
    # uninstall: the app goes, your files stay
    r = subprocess.run(["sh", str(prefix / "uninstall.sh")], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not cmd.exists() and not (home / "apps" / "customimagemanager.desktop").exists()
    assert not (prefix / "service.py").exists() and (prefix / "media" / "photo.jpg").exists()
    assert (prefix / "app_config.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="the Linux installer")
def test_linux_run_installer_sign_in_mode(tmp_path):
    """--mode logon without a systemd user session: an XDG autostart entry."""
    import build_installer_linux as bil
    run = bil.build(str(_fake_portable(tmp_path)), str(tmp_path / "cim.run"))
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), CIM_INSTALL_BIN=str(home / "bin"), CIM_INSTALL_APPS=str(home / "apps"),
               CIM_INSTALL_ICONS=str(home / "icons"), XDG_RUNTIME_DIR=str(tmp_path / "nouser"))
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    r = subprocess.run(["sh", run, "--yes", "--prefix", str(tmp_path / "inst"), "--mode", "logon"], env=env,
                       capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    st = json.load(open(tmp_path / "inst" / "data" / "service.json"))
    if st.get("scope") == "autostart":
        assert "launch --no-browser" in (home / ".config" / "autostart" / "customimagemanager.desktop").read_text()
    else:                                   # a machine with a real systemd user session
        assert st["scope"] == "user"
        subprocess.run(["sh", str(tmp_path / "inst" / "uninstall.sh")], env=env, timeout=60)
