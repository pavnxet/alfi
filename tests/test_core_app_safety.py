#!/usr/bin/env python3
"""
tests/test_core_app_safety.py - Regression for issue #1.

A Galaxy A36 user ran an aggressive profile and lost Phone, Messages, Clock and
Contacts: Samsung's own core apps sat in the debloat category at tier
"Advanced", so the mode engine and the profile optimiser both disabled them.

Three things must stay true:
1. the database never tags a core app as disableable
2. no plan disables the user's only dialer / SMS / clock / contacts app
3. a second app for the same role makes the OEM one safe to remove again
4. manifests live outside the install directory, so a reinstall cannot lose them
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import modes
import optimize
import paths

CORE_APPS = {
    "com.samsung.android.dialer": "dialer",
    "com.samsung.android.messaging": "sms",
    "com.sec.android.app.clockpackage": "clock",
    "com.samsung.android.app.contacts": "contacts",
}


def db_with_core_apps_back_in_the_debloat_list():
    """The upstream UAD merge can re-tag a core app as Advanced; the guard must still hold."""
    db = copy.deepcopy(modes.load_database())
    for pkg in CORE_APPS:
        db["categories"]["samsung"]["packages"][pkg]["tier"] = "Advanced"
    return db


def blocked_reasons(plan):
    return {item["package"]: item["reason"] for item in plan["blocked_packages"]}


class TestDatabaseTiers(unittest.TestCase):

    def test_core_apps_are_not_disableable(self):
        db = modes.load_database()
        packages = db["categories"]["samsung"]["packages"]
        for pkg, role in CORE_APPS.items():
            with self.subTest(pkg=pkg):
                meta = packages[pkg]
                self.assertEqual(meta["tier"], "Unsafe", f"{pkg} must never be a debloat target")
                self.assertEqual(meta["core_role"], role)

    def test_role_guard_covers_every_database_core_role(self):
        db = modes.load_database()
        for category in db["categories"].values():
            for pkg, meta in (category.get("packages") or {}).items():
                role = meta.get("core_role")
                if role:
                    with self.subTest(pkg=pkg):
                        self.assertIn(pkg, modes.CORE_ROLE_PACKAGES.get(role, set()),
                                      "core_role in the database must match CORE_ROLE_PACKAGES")


class TestRoleGuard(unittest.TestCase):
    """One app per essential role must always survive a plan."""

    def test_samsung_phone_with_only_stock_apps_keeps_all_four(self):
        installed = set(CORE_APPS) | {"com.sec.android.app.launcher",
                                      "com.samsung.android.honeyboard",
                                      "com.samsung.android.scloud.backup"}
        plan = modes.plan_mode_optimization("high", installed, manufacturer="samsung",
                                            db=db_with_core_apps_back_in_the_debloat_list())
        reasons = blocked_reasons(plan)

        for pkg, role in CORE_APPS.items():
            with self.subTest(pkg=pkg):
                self.assertNotIn(pkg, plan["approved_packages"])
                self.assertIn(pkg, reasons)
                self.assertIn(f"no {role} app", reasons[pkg])

    def test_backup_app_is_still_a_normal_target(self):
        """Samsung Cloud backup is bloat-adjacent, not a core role - keep it disableable."""
        installed = set(CORE_APPS) | {"com.samsung.android.scloud.backup"}
        plan = modes.plan_mode_optimization("high", installed, manufacturer="samsung")
        self.assertNotIn("com.samsung.android.scloud.backup", blocked_reasons(plan))

    def test_second_dialer_makes_the_oem_one_removable(self):
        installed = set(CORE_APPS) | {"com.google.android.dialer"}
        plan = modes.plan_mode_optimization("high", installed, manufacturer="samsung",
                                            db=db_with_core_apps_back_in_the_debloat_list())
        reasons = blocked_reasons(plan)

        self.assertNotIn("com.samsung.android.dialer", reasons)
        self.assertIn("com.samsung.android.dialer", plan["approved_packages"])
        # SMS, clock and contacts still have no alternative installed
        self.assertIn("com.samsung.android.messaging", reasons)


class TestOptimizeUsesTheSameGates(unittest.TestCase):
    """The profile optimiser used to bypass every safety check."""

    def test_select_packages_blocks_core_apps(self):
        db = db_with_core_apps_back_in_the_debloat_list()
        installed = set(CORE_APPS)
        to_disable, blocked = optimize.select_packages(installed, ["samsung"], db)
        disabled = {pkg for pkg, _, _, _ in to_disable}
        blocked_pkgs = {item["package"] for item in blocked}

        for pkg in CORE_APPS:
            with self.subTest(pkg=pkg):
                self.assertNotIn(pkg, disabled)
                self.assertIn(pkg, blocked_pkgs)

    def test_select_packages_keeps_real_bloat(self):
        db = modes.load_database()
        installed = set(CORE_APPS) | {"com.samsung.android.scloud.backup"}
        to_disable, _ = optimize.select_packages(installed, ["samsung"], db)
        disabled = {pkg for pkg, _, _, _ in to_disable}
        self.assertIn("com.samsung.android.scloud.backup", disabled)


class TestManifestLocation(unittest.TestCase):

    def test_manifests_live_outside_the_install_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"ALFI_BACKUPS_DIR": tmp}):
                self.assertEqual(os.path.realpath(paths.backups_dir()), os.path.realpath(tmp))
                install_tree = os.path.dirname(os.path.abspath(paths.__file__))
                self.assertFalse(paths.backups_dir().startswith(install_tree))

    def test_legacy_manifests_are_migrated(self):
        with tempfile.TemporaryDirectory() as legacy_parent, \
             tempfile.TemporaryDirectory() as target:
            legacy = os.path.join(legacy_parent, "backups")
            os.makedirs(legacy)
            with open(os.path.join(legacy, "mode_low_20260101_000000.json"), "w") as f:
                f.write('{"packages": {}}')
            with patch.object(paths, "__file__", os.path.join(legacy_parent, "scripts", "paths.py")), \
                 patch.dict(os.environ, {"ALFI_BACKUPS_DIR": target}):
                paths.backups_dir()
            self.assertTrue(os.path.exists(os.path.join(target, "mode_low_20260101_000000.json")))


if __name__ == "__main__":
    unittest.main()
