"""A private working copy of the website repository, used only to publish.

Every update starts from the latest version on GitHub and is thrown away if it
fails, so nothing here touches the website folder you edit by hand.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

DEFAULT_URL = "https://github.com/ganorabricks-affilho/Store.git"
PUBLISH_VERSION = 1
GIT_COMMANDS = {"clone", "remote", "rev-parse", "fetch", "checkout", "clean", "add", "diff", "config", "commit", "push"}
PUBLISHED_PATHS = (
    "docs/highlights.json",
    "docs/highlights",
    "docs/part-highlights.html",
    "docs/assets/parts/highlights",
)


class PushRejected(ValueError):
    """The website changed on GitHub while an update was being prepared."""


def _git(args: list, cwd: Path | None = None, timeout: int = 900) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
    options = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **options,
        )
    except FileNotFoundError as exc:
        raise ValueError("Git is not installed on this computer, so the website cannot be updated.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("GitHub took too long to answer. Try again.") from exc
    if done.returncode:
        raise _explain(next((a for a in args if a in GIT_COMMANDS), args[0]), done.stderr.strip())
    return done.stdout.strip()


def _explain(command: str, detail: str) -> ValueError:
    text = detail.lower()
    if command == "push" and ("[rejected]" in text or "fetch first" in text):
        return PushRejected("The website changed on GitHub during the update. Try again.")
    if any(
        sign in text
        for sign in ("could not read username", "authentication failed", "permission denied", "error: 403", "denied to")
    ):
        return ValueError(
            "GitHub did not accept this computer's sign-in, so nothing was published. "
            "Sign in to Git on this computer with an account that can change the website, then try again."
        )
    if "could not resolve host" in text or "unable to access" in text:
        return ValueError("Could not reach GitHub. Check the internet connection and try again.")
    lines = [line for line in detail.splitlines() if line.startswith(("fatal:", "error:"))]
    reason = (lines or detail.splitlines() or ["no details"])[0]
    return ValueError(f"Git {command} failed: {reason}")


def _remove_tree(folder: Path) -> None:
    def make_writable(retry, path, _error):
        # Git marks its objects read-only, which stops deletion on Windows.
        os.chmod(path, stat.S_IWRITE)
        retry(path)

    if folder.exists():
        shutil.rmtree(folder, onerror=make_writable)


class SiteRepo:
    def __init__(self, folder: Path, url: str):
        self.folder = folder
        self.url = url
        self.docs = folder / "docs"
        self.photo_dir = self.docs / "assets" / "parts" / "highlights"
        self.branch = ""

    def refresh(self) -> None:
        """Match the latest published version, discarding anything unfinished."""
        if (self.folder / ".git").is_dir():
            (self.folder / ".git" / "index.lock").unlink(missing_ok=True)
            if _git(["remote", "get-url", "origin"], self.folder) != self.url:
                _remove_tree(self.folder)
        if not (self.folder / ".git").is_dir():
            partial = self.folder.with_name(self.folder.name + ".partial")
            _remove_tree(partial)
            _remove_tree(self.folder)
            partial.parent.mkdir(parents=True, exist_ok=True)
            _git(["clone", "--depth", "1", "-c", "core.autocrlf=false", "--", self.url, str(partial)])
            partial.rename(self.folder)
        self.branch = _git(["rev-parse", "--abbrev-ref", "origin/HEAD"], self.folder).split("/", 1)[1]
        _git(["fetch", "--depth", "1", "origin", self.branch], self.folder)
        _git(["checkout", "--force", "-B", self.branch, "FETCH_HEAD"], self.folder)
        _git(["clean", "-fd"], self.folder)

    def renderer(self):
        """The page builder kept in the website repository, so layout lives in one place."""
        script = self.folder / "scripts" / "build_highlights.py"
        module = None
        if script.is_file():
            spec = importlib.util.spec_from_file_location("website_build_highlights", script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        if getattr(module, "PUBLISH_VERSION", None) != PUBLISH_VERSION:
            raise ValueError(
                "The website repository does not have the matching page builder. "
                "Merge its Lotledger publishing change on GitHub, then try again."
            )
        return module

    def push(self, message: str) -> bool:
        """Commit and push the part pages. False when nothing changed."""
        _git(["add", "-A", "--", *PUBLISHED_PATHS], self.folder)
        if not _git(["diff", "--cached", "--name-only"], self.folder):
            return False
        identity = []
        try:
            _git(["config", "user.email"], self.folder)
        except ValueError:
            identity = ["-c", "user.name=Lotledger", "-c", "user.email=lotledger@localhost"]
        _git([*identity, "commit", "-m", message], self.folder)
        _git(["push", "origin", f"HEAD:refs/heads/{self.branch}"], self.folder)
        return True
