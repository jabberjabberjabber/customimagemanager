"""! @file
@brief `python -m desktop`: start the desktop app (run_desktop.sh / run_desktop.bat call this)."""

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)          # upload.py lives at the repo root

from desktop.app import Desktop  # noqa: E402


def main(argv=None):
    """! @brief Parse the command line and run the window. @return the exit code."""
    p = argparse.ArgumentParser(prog="python -m desktop",
                                description="customimagemanager desktop app (DearPyGui)")
    p.add_argument("--url", default=os.environ.get("CIM_URL"),
                   help="server to use (default: the last one, else http://127.0.0.1:8000)")
    p.add_argument("--no-local", action="store_true",
                   help="never start a local server; only connect to a running one")
    p.add_argument("--keep-server", action="store_true",
                   help="leave a local server this app started running after the window closes")
    p.add_argument("--username", default=os.environ.get("CIM_USERNAME", ""))
    p.add_argument("--api-key", default=os.environ.get("CIM_API_KEY", ""),
                   help="sign in with an API key (Settings > API keys) instead of a password")
    a = p.parse_args(argv)
    Desktop(url=a.url, start_local=False if a.no_local else None, username=a.username,
            api_key=a.api_key, keep_server=a.keep_server).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())