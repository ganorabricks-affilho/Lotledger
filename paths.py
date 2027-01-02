"""File locations for development and the packaged Mac and Windows apps."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "Ganorabricks"
BRICKSTORE_CATALOG = "database-v12"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    return Path(__file__).resolve().parent


def bundle_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return project_root()


def local_app_data() -> Path:
    """Windows per-user folder, normally C:\\Users\\<name>\\AppData\\Local."""
    configured = os.environ.get("LOCALAPPDATA")
    return Path(configured) if configured else Path.home() / "AppData" / "Local"


def data_dir() -> Path:
    if is_frozen():
        if sys.platform == "win32":
            folder = local_app_data() / APP_NAME
        else:
            folder = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        folder = project_root() / "data"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def database_path() -> Path:
    """Development keeps data/lotledger.db. A Mac app built locally copies that file once.

    The Windows app and downloaded Mac builds carry no copy, so without existing
    data they start with an empty database.
    """
    target = data_dir() / "lotledger.db"
    if is_frozen() and not target.exists():
        seed = bundle_root() / "data" / "lotledger.db"
        if seed.is_file():
            shutil.copy2(seed, target)
    return target


def brickstore_catalog_path() -> Path:
    """BrickStore's catalog file. BRICKSTORE_DATABASE overrides the search."""
    override = os.environ.get("BRICKSTORE_DATABASE")
    if override:
        return Path(override)
    if sys.platform != "win32":
        return Path.home() / "Library" / "Caches" / "BrickStore" / BRICKSTORE_CATALOG
    folder = local_app_data() / "BrickStore"
    found = sorted(folder.rglob(BRICKSTORE_CATALOG)) if folder.is_dir() else []
    return found[0] if found else folder / "cache" / BRICKSTORE_CATALOG
