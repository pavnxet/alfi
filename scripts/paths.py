#!/usr/bin/env python3
"""
scripts/paths.py - Where restore manifests live.

Manifests used to be written to <install>/backups, which under `pipx install`
sits inside the venv: a reinstall or upgrade deleted the only copy of the
rollback plan. They now live in the user's data directory.
"""

import os
import glob
import shutil

LEGACY_SUBDIR = "backups"


def backups_dir() -> str:
    """User data directory for restore manifests (created on demand).

    Override with ALFI_BACKUPS_DIR or XDG_DATA_HOME. Manifests left in the old
    install-relative backups/ folder are copied across once, so an upgrade
    cannot orphan an existing rollback plan.
    """
    override = os.environ.get("ALFI_BACKUPS_DIR")
    if override:
        base = override
    else:
        data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share")
        base = os.path.join(data_home, "alfi", LEGACY_SUBDIR)
    os.makedirs(base, exist_ok=True)
    _migrate_legacy(base)
    return base


def _migrate_legacy(target: str) -> None:
    legacy = os.path.normpath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", LEGACY_SUBDIR))
    if os.path.abspath(legacy) == os.path.abspath(target) or not os.path.isdir(legacy):
        return
    for path in glob.glob(os.path.join(legacy, "*.json")):
        dest = os.path.join(target, os.path.basename(path))
        if not os.path.exists(dest):
            try:
                shutil.copy2(path, dest)
            except OSError:
                pass
