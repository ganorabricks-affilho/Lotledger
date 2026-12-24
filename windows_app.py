"""Open Ganorabricks in a native Windows window. Entry point for Ganorabricks.exe."""

from __future__ import annotations

import sys

from paths import data_dir


def main() -> None:
    # A windowed .exe has no console, so output and errors go to a log file.
    if sys.stdout is None or sys.stderr is None:
        log = open(data_dir() / "app.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log

    import webview

    import mac_app  # The window and local server code is the same on both systems.

    # Place parts offers its XML as a download, which pywebview blocks by default.
    webview.settings["ALLOW_DOWNLOADS"] = True
    mac_app.main()


if __name__ == "__main__":
    main()
