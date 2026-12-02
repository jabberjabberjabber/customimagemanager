#!/usr/bin/env python3
"""! @file
@brief Build the Windows installer (.msi) from the portable build (Windows only).

    python packaging/build_portable.py --no-archive     # dist/CustomImageManager-v<v>-windows-x86_64/
    python packaging/build_msi.py                       # -> dist/CustomImageManager-v<v>-windows-x86_64.msi

Needs the .NET SDK (the GitHub Windows runners have it). WiX v5 (MS-RL, no fee) is
installed as a dotnet tool on first use; packaging/windows/cim.wxs says what the
installer does. --check only prints the wix command (any OS: the tests use it).
"""

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portable  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
WXS = os.path.join(ROOT, "packaging", "windows", "cim.wxs")
WIX = "5.0.2"
EXTS = ("WixToolset.UI.wixext", "WixToolset.Util.wixext")


def msi_version(v):
    """! @brief An MSI ProductVersion: up to three numbers, each in range ("0.9.0-dev" -> "0.9.0")."""
    nums = [int(x) for x in re.findall(r"\d+", str(v))[:3]] or [0]
    while len(nums) < 3:
        nums.append(0)
    return "{}.{}.{}".format(min(nums[0], 255), min(nums[1], 255), min(nums[2], 65535))


def app_dir(version):
    """! @brief The unpacked portable build this installer is made from."""
    name = portable.archive_name(version, "windows-x86_64")
    d = os.path.join(DIST, name[:-len(".zip")])
    if os.path.isdir(d):
        return d
    found = sorted(glob.glob(os.path.join(DIST, "CustomImageManager-*-windows-*")))
    found = [f for f in found if os.path.isdir(f)]
    if not found:
        raise SystemExit("no portable build in dist/: run packaging/build_portable.py first")
    return found[-1]


def wix_command(app, version, out, wix="wix"):
    cmd = [wix, "build", WXS, "-arch", "x64", "-d", "AppDir=" + app, "-d", "Version=" + msi_version(version),
           "-o", out]
    for e in EXTS:
        cmd += ["-ext", e]
    return cmd


def ensure_wix():
    """! @brief The wix tool (a global dotnet tool) with the two extensions the .wxs uses."""
    tools = os.path.join(os.path.expanduser("~"), ".dotnet", "tools")
    os.environ["PATH"] = tools + os.pathsep + os.environ.get("PATH", "")
    wix = shutil.which("wix")
    have = subprocess.run([wix, "--version"], capture_output=True, text=True).stdout.strip() if wix else ""
    if not have.startswith(WIX):
        if wix:
            subprocess.call(["dotnet", "tool", "uninstall", "--global", "wix"])
        subprocess.check_call(["dotnet", "tool", "install", "--global", "wix", "--version", WIX])
        wix = shutil.which("wix") or os.path.join(tools, "wix.exe")
    for e in EXTS:
        subprocess.check_call([wix, "extension", "add", "--global", "{}/{}".format(e, WIX)])
    return wix


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="print the wix command, build nothing")
    a = ap.parse_args()
    version = portable.installed_version(ROOT)
    out = os.path.join(DIST, portable.installer_name(version, "windows-x86_64"))
    if a.check:
        print(" ".join(wix_command("<app>", version, out)))
        return 0
    if os.name != "nt":
        raise SystemExit("an .msi is built on Windows (see --check)")
    app = app_dir(version)
    for stray in ("app_config.json", "tiers_config.json"):
        if os.path.exists(os.path.join(app, stray)):
            raise SystemExit("{} has {}: build from a clean portable folder".format(app, stray))
    wix = ensure_wix()
    cmd = wix_command(app, version, out, wix)
    print("+ " + " ".join(cmd), flush=True)
    subprocess.check_call(cmd)
    print("==> {} ({:.0f} MB)".format(out, os.path.getsize(out) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
