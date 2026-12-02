#!/usr/bin/env python3
"""! @file
@brief The portable release: its name per platform and its update (standard library only).

A portable release is a source install that brings its own Python (`python/`, a
relocatable build) and tools (`tools/`: cjxl, ffmpeg, the Tailwind CLI), so it
needs nothing installed and runs with run.sh / run.bat like any install. Modules
pip-install their deps into `python/` when enabled; `install.sh cuda` (or
install.bat) makes a venv from it for the ML backends. packaging/build_portable.py
builds one per platform; the portable workflow attaches them to each release.

    python portable.py update     # update.sh / update.bat run this when there is no .git

Update: download the newest release's archive for this platform and unpack it
over this folder. The library and settings (KEEP) are never touched; the new
Python goes to python.new/, which update.sh / update.bat swap in once this
process (which runs from python/) has exited. Deps that modules installed come
back on the next start (run.sh / run.bat install the enabled modules' deps).
"""

import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

try:
    import winreg                     # Windows: where the MSI recorded its install
except ImportError:
    winreg = None
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = "yggdrasil75/customimagemanager"
NAME = "CustomImageManager"
## @brief Never written by an update: the library, settings and what the user installed.
KEEP = ("media", "data", "models", "logs", "imports", "venv", "app_config.json", "tiers_config.json",
        "python.new")


def platform_tag(system=None, machine=None):
    """! @brief "linux-x86_64", "linux-aarch64", "windows-x86_64", ..."""
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    if machine in ("amd64", "x64"):
        machine = "x86_64"
    elif machine in ("arm64", "aarch64"):
        machine = "aarch64"
    return "{}-{}".format(system, machine)


def archive_name(version, tag=None):
    """! @brief The release asset of a version for a platform: CustomImageManager-v0.9.0-linux-x86_64.tar.gz."""
    tag = tag or platform_tag()
    ext = ".zip" if tag.startswith("windows") else ".tar.gz"
    return "{}-v{}-{}{}".format(NAME, str(version).lstrip("v"), tag, ext)


def installer_name(version, tag=None):
    """! @brief The installer asset of a version: CustomImageManager-v0.9.0-windows-x86_64.msi / -linux-x86_64.run."""
    tag = tag or platform_tag()
    return "{}-v{}-{}{}".format(NAME, str(version).lstrip("v"), tag, ".msi" if tag.startswith("windows") else ".run")


## @brief Written by the Linux installer (packaging/linux/installer.sh) into the folder it installs.
INSTALLED_MARK = ".installed-by-installer"


def installed_by(root=ROOT):
    """! @brief "msi" / "run" when an installer put this folder here (then an update is a
    new installer run, never an unpack over it), else None."""
    if os.path.isfile(os.path.join(root, INSTALLED_MARK)):
        return "run"
    if winreg is not None:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"Software\CustomImageManager") as k:
                kind = winreg.QueryValueEx(k, "Installer")[0]
                where = winreg.QueryValueEx(k, "InstallDir")[0]
            if kind == "msi" and os.path.normcase(os.path.abspath(where)) == os.path.normcase(os.path.abspath(root)):
                return "msi"
        except OSError:
            pass
    return None


def is_portable(root=ROOT):
    """! @brief True for a portable release: its own python/ and no git checkout."""
    return os.path.isdir(os.path.join(root, "python")) and not os.path.isdir(os.path.join(root, ".git"))


def _kept(rel):
    """! @brief Whether an archive path (without its top folder) belongs to KEEP."""
    first = rel.replace("\\", "/").split("/", 1)[0]
    return first in KEEP


def _target(root, rel):
    """! @brief Where an archive member goes: python/... into python.new/...; None for KEEP or unsafe paths."""
    rel = rel.replace("\\", "/").lstrip("/")
    if not rel or _kept(rel) or ".." in rel.split("/"):
        return None
    if rel == "python" or rel.startswith("python/"):
        rel = "python.new" + rel[len("python"):]
    return os.path.join(root, *rel.split("/"))


def unpack_over(archive, root=ROOT):
    """! @brief Unpack a release archive over `root`, stripping its top folder.
    @return the number of files written.
    """
    n = 0
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                rel = info.filename.split("/", 1)[1] if "/" in info.filename else ""
                out = _target(root, rel)
                if out is None or info.is_dir():
                    continue
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                n += 1
        return n
    with tarfile.open(archive) as t:
        for m in t.getmembers():
            rel = m.name.split("/", 1)[1] if "/" in m.name else ""
            out = _target(root, rel)
            if out is None or m.isdir():
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if os.path.lexists(out):
                os.remove(out)
            if m.issym():
                os.symlink(m.linkname, out)
            elif m.isfile():
                with t.extractfile(m) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.chmod(out, m.mode & 0o777)
                n += 1
    return n


def latest_release(repo=REPO):
    """! @brief (tag, {asset name: download url}) of the newest release on GitHub."""
    req = urllib.request.Request("https://api.github.com/repos/{}/releases/latest".format(repo),
                                 headers={"User-Agent": "customimagemanager-update",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rel = json.load(r)
    return rel["tag_name"], {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}


def installed_version(root=ROOT):
    try:
        with open(os.path.join(root, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def update(root=ROOT):
    """! @brief Fetch and unpack the newest release for this platform. @return an exit code."""
    if not is_portable(root):
        print("not a portable release (it has a .git checkout or no python/): use update.sh / update.bat")
        return 2
    tag, assets = latest_release()
    have = installed_version(root)
    if tag.lstrip("v") == have.lstrip("v"):
        print("already up to date (v{})".format(have))
        return 0
    by = installed_by(root)
    name = installer_name(tag) if by else archive_name(tag)
    if name not in assets:
        print("release {} has no build for this platform ({})".format(tag, platform_tag()))
        return 1
    print("==> v{} -> {}: downloading {}".format(have, tag, name))
    fd, tmp = tempfile.mkstemp(suffix=name[name.index("."):])
    os.close(fd)
    try:
        req = urllib.request.Request(assets[name], headers={"User-Agent": "customimagemanager-update"})
        with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        if by:
            return run_installer(by, tmp, root)
        shutil.rmtree(os.path.join(root, "python.new"), ignore_errors=True)
        n = unpack_over(tmp, root)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    print("==> {} files updated; media, data, models and settings kept".format(n))
    return 0


def run_installer(by, path, root=ROOT):
    """! @brief Update an installed copy with the new installer: the MSI (it asks for
    admin rights, keeps the start mode, the folder and your files), or the .run
    installer over the same folder."""
    if by == "msi":
        # this updater runs on the install's own python.exe, which the MSI replaces: start
        # it on its own and leave (the .msi stays in the temp folder for it)
        keep = os.path.join(tempfile.gettempdir(), os.path.basename(path) + ".msi")
        shutil.move(path, keep)
        print("==> starting the installer; it stops the app, updates it and starts it again")
        subprocess.Popen(["msiexec", "/i", keep, "/passive", "/norestart"], close_fds=True,
                         creationflags=0x00000008 | 0x00000200)      # DETACHED_PROCESS | NEW_PROCESS_GROUP
        return 0
    return subprocess.call(["sh", path, "--yes", "--prefix", root])


def main(argv):
    if argv[1:2] == ["update"]:
        return update()
    if argv[1:2] == ["name"]:
        print(archive_name(installed_version()))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))