"""Guard the reviewed single-runtime snapshot; not a live registry approval check.

Changing this pin requires the cold-cache acquisition and compatibility gates in
`docs/homebrew.md`, not just updating the expected values below.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "@earendil-works/pi-coding-agent"
VERIFIED_PI = "1.8.0"
# Cold npm ci --ignore-scripts from registry.npmjs.org at 2026-12-21T04:48Z:
# macOS arm64, Node 26.15.1, npm 11.21.3. All 130 locked packages installed,
# no omissions or mismatches. Resolved with --before=2026-12-04T00:00:00Z.
VERIFIED_LOCK_SHA256 = "d52b9f3515b93100a5219cf58dcc833fc70dd009b6346a6981aa717fe83abcef"


def test_runtime_manifest_pins_one_verified_version():
    manifest = json.loads((ROOT / "runtime/package.json").read_text())
    assert manifest["private"] is True
    assert manifest["dependencies"] == {PACKAGE: VERIFIED_PI}


def test_runtime_lock_matches_verified_dependency_snapshot():
    content = (ROOT / "runtime/package-lock.json").read_bytes()
    lock = json.loads(content)
    assert lock["lockfileVersion"] == 3
    assert lock["packages"][""]["dependencies"] == {PACKAGE: VERIFIED_PI}
    assert lock["packages"][f"node_modules/{PACKAGE}"]["version"] == VERIFIED_PI
    assert lock["packages"]["node_modules/@earendil-works/pi-ai"]["version"] == VERIFIED_PI
    assert hashlib.sha256(content).hexdigest() == VERIFIED_LOCK_SHA256
