"""Hermetic tests for Freeflow installation, ownership lifecycle, and Peekaboo coexistence."""
from __future__ import annotations

import json
import plistlib
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import freeflow_setup  # noqa: E402


def _make_fake_app(path: Path, bundle_id: str = freeflow_setup.BUNDLE_ID, version: str = "1.0.0", build: int = 48, with_cli: bool = True) -> None:
    macos = path / "Contents/MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    plist = {
        "CFBundleIdentifier": bundle_id,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": str(build),
    }
    (path / "Contents/Info.plist").write_bytes(plistlib.dumps(plist))
    if with_cli:
        cli = macos / "freeflow"
        cli.write_text("#!/bin/sh\necho 'Freeflow 1.0.0 (build 48, api 1)'\n")
        cli.chmod(0o755)


class FreeflowSetupTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(prefix="ff-setup-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.agent = self.home / ".pi/agent"
        self.agent.mkdir(parents=True, mode=0o700)
        self.app = self.root / "Applications/Freeflow.app"

    def test_fresh_macos_setup_defaults_to_managed_freeflow(self):
        sel = freeflow_setup.collect(None, False, None, self.agent, is_macos=True, app_path=self.app, home=self.home)
        self.assertEqual(sel["kind"], "managed")

    def test_no_freeflow_and_non_macos_skip(self):
        sel = freeflow_setup.collect(None, True, None, self.agent, is_macos=True, app_path=self.app, home=self.home)
        self.assertEqual(sel["kind"], "skip")
        linux_sel = freeflow_setup.collect(None, False, None, self.agent, is_macos=False, app_path=self.app, home=self.home)
        self.assertEqual(linux_sel["kind"], "skip")

    def test_existing_peekaboo_user_is_preserved_by_default(self):
        mcp = self.agent / "mcp.json"
        mcp.write_text(json.dumps({"mcpServers": {"peekaboo": {"command": "/usr/local/bin/peekaboo", "enabled": True}}}))
        mcp.chmod(0o600)
        sel = freeflow_setup.collect(None, False, None, self.agent, is_macos=True, app_path=self.app, home=self.home)
        self.assertEqual(sel["kind"], "skip")
        self.assertEqual(sel.get("reason"), "peekaboo-preserved")

    def test_standalone_freeflow_respects_independence_until_adopted(self):
        _make_fake_app(self.app)
        self.assertEqual(freeflow_setup.ownership(self.app, self.home), "independent")
        sel = freeflow_setup.collect(None, False, None, self.agent, is_macos=True, app_path=self.app, home=self.home)
        self.assertEqual(sel["kind"], "existing")

        # Adopting writes management.json -> managed
        freeflow_setup.write_management_receipt("1.0.0", app_path=self.app, home=self.home)
        self.assertEqual(freeflow_setup.ownership(self.app, self.home), "managed")

        # Releasing removes management.json -> independent again
        self.assertTrue(freeflow_setup.remove_management_receipt(self.home))
        self.assertEqual(freeflow_setup.ownership(self.app, self.home), "independent")

    def test_legacy_bundle_detected(self):
        _make_fake_app(self.app, bundle_id=freeflow_setup.LEGACY_BUNDLE_ID)
        self.assertEqual(freeflow_setup.ownership(self.app, self.home), "legacy")

    def test_configure_mcp_disables_peekaboo_without_deleting_unrelated_servers(self):
        _make_fake_app(self.app)
        mcp = self.agent / "mcp.json"
        mcp.write_text(json.dumps({
            "mcpServers": {
                "peekaboo": {"command": "/opt/peekaboo", "args": ["mcp"], "enabled": True},
                "blender": {"command": "/opt/blender-mcp", "enabled": True},
            }
        }))
        mcp.chmod(0o600)

        res = freeflow_setup.configure_mcp(self.agent, cli_path=self.app / freeflow_setup.CLI_REL, disable_peekaboo=True, home=self.home)
        self.assertTrue(res["peekabooDisabled"])
        updated = json.loads(mcp.read_text())
        self.assertEqual(updated["mcpServers"]["freeflow"]["enabled"], True)
        self.assertEqual(updated["mcpServers"]["freeflow"]["args"], ["mcp"])
        self.assertEqual(updated["mcpServers"]["peekaboo"]["enabled"], False)
        self.assertEqual(updated["mcpServers"]["blender"]["enabled"], True)
        self.assertEqual(freeflow_setup.active_controller(self.agent, self.home), "freeflow")

        # Switching back to peekaboo toggles cleanly
        freeflow_setup.set_desktop_controller(self.agent, "peekaboo", cli_path=self.app / freeflow_setup.CLI_REL, home=self.home)
        self.assertEqual(freeflow_setup.active_controller(self.agent, self.home), "peekaboo")

    def test_manifest_validation_rejects_wrong_team_or_host_or_downgrade(self):
        valid = {
            "schemaVersion": 1,
            "version": "1.0.0",
            "build": 48,
            "apiVersion": 1,
            "minimumMacOS": "15.0",
            "bundleId": freeflow_setup.BUNDLE_ID,
            "teamId": freeflow_setup.TEAM_ID,
            "url": "https://github.com/GeorgeTheo99/freeflow/releases/download/v1.0.0/Freeflow-1.0.0.zip",
            "sha256": "a" * 64,
        }
        self.assertEqual(freeflow_setup.validate_manifest(valid)["version"], "1.0.0")
        with self.assertRaises(freeflow_setup.SetupError):
            freeflow_setup.validate_manifest({**valid, "teamId": "WRONGTEAM1"})
        with self.assertRaises(freeflow_setup.SetupError):
            freeflow_setup.validate_manifest({**valid, "url": "https://evil.example/Freeflow.zip"})
        with self.assertRaises(freeflow_setup.SetupError):
            freeflow_setup.validate_manifest({**valid, "version": "0.9.0"})
        with self.assertRaises(freeflow_setup.SetupError):
            freeflow_setup.validate_manifest({**valid, "apiVersion": 2})

    def test_update_defers_when_active_task_is_running(self):
        _make_fake_app(self.app, version="1.0.0", build=48)
        manifest = {
            "schemaVersion": 1,
            "version": "1.1.0",
            "build": 50,
            "apiVersion": 1,
            "minimumMacOS": "15.0",
            "bundleId": freeflow_setup.BUNDLE_ID,
            "teamId": freeflow_setup.TEAM_ID,
            "url": "https://github.com/GeorgeTheo99/freeflow/releases/download/v1.1.0/Freeflow-1.1.0.zip",
            "sha256": "b" * 64,
        }
        with mock.patch.object(freeflow_setup, "probe_status", return_value={"status": "ok", "access": "busy", "activeTaskId": "job-1"}):
            with self.assertRaisesRegex(freeflow_setup.SetupError, "active task"):
                freeflow_setup.install_or_upgrade_app(manifest, app_path=self.app, home=self.home, is_upgrade=True)

    def test_managed_update_failure_does_not_crash_pi_shared_update(self):
        _make_fake_app(self.app, version="1.0.0", build=48)
        freeflow_setup.write_management_receipt("1.0.0", app_path=self.app, home=self.home)
        with mock.patch.object(freeflow_setup, "fetch_manifest", side_effect=freeflow_setup.SetupError("HTTP 404")):
            # Should print warning and return cleanly without raising.
            freeflow_setup.update_freeflow({"freeflow": {"kind": "managed"}}, plan=False, app_path=self.app, home=self.home)
        self.assertTrue(self.app.exists())


if __name__ == "__main__":
    unittest.main()
