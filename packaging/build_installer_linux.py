#!/usr/bin/env python3
"""! @file
@brief Build the Linux installer (.run) from the portable build.

    python packaging/build_portable.py              # dist/CustomImageManager-v<v>-linux-<arch>.tar.gz
    python packaging/build_installer_linux.py       # -> dist/CustomImageManager-v<v>-linux-<arch>.run

The .run is packaging/linux/installer.sh with the portable archive appended (and the
app icon added to it); `sh file.run --help` says what it does.
"""

import argparse
import io
import os
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portable  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
SCRIPT = os.path.join(ROOT, "packaging", "linux", "installer.sh")
ICON = os.path.join(ROOT, "packaging", "linux", "customimagemanager.png")
MARK = b"__PAYLOAD_BELOW__\n"


def with_icon(archive):
    """! @brief The archive's bytes with customimagemanager.png added in its top folder
    (packaging/ is not part of the app tree)."""
    out = io.BytesIO()
    with tarfile.open(archive) as src, tarfile.open(fileobj=out, mode="w:gz") as dst:
        top = None
        for m in src.getmembers():
            top = top or m.name.split("/", 1)[0]
            dst.addfile(m, src.extractfile(m) if m.isfile() else None)
        if top and os.path.isfile(ICON):
            dst.add(ICON, arcname=top + "/customimagemanager.png")
    return out.getvalue()


def build(archive, out):
    with open(SCRIPT, "rb") as fh:
        head = fh.read().replace(b"\r\n", b"\n")
    if not head.endswith(MARK):
        raise SystemExit("installer.sh must end with the __PAYLOAD_BELOW__ line")
    with open(out, "wb") as fh:
        fh.write(head)
        fh.write(with_icon(archive))
    os.chmod(out, 0o755)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--archive", help="the portable .tar.gz (default: this platform's in dist/)")
    ap.add_argument("--out")
    a = ap.parse_args()
    version = portable.installed_version(ROOT)
    archive = a.archive or os.path.join(DIST, portable.archive_name(version))
    if not os.path.isfile(archive):
        raise SystemExit(archive + " not found: run packaging/build_portable.py first")
    name = os.path.basename(archive)
    out = a.out or os.path.join(DIST, name[:-len(".tar.gz")] + ".run")
    build(archive, out)
    print("==> {} ({:.0f} MB)".format(out, os.path.getsize(out) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
