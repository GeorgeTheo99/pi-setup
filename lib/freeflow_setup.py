"""Freeflow.app installation, stable-channel updates, ownership management, and MCP wiring.

Freeflow (com.gtlabs.freeflow, GeorgeTheo99/freeflow) is an independent macOS product.
When installed or adopted by pi-shared, pi-shared owns its update lifecycle via
~/Library/Application Support/Freeflow/management.json (owner: "pi-shared"), which
suppresses Freeflow's standalone updater. When installed independently or released via
`pi-shared freeflow release` / `pi-shared uninstall`, Freeflow's own updater takes over.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

BUNDLE_ID = "com.gtlabs.freeflow"
LEGACY_BUNDLE_ID = "org.desktop-engine.DesktopLive"
CLI_IDENTIFIER = "com.gtlabs.freeflow.cli"
TEAM_ID = "UU7DA9UM9D"
GITHUB_REPO = "GeorgeTheo99/freeflow"
MANIFEST_URL = f"https://github.com/{GITHUB_REPO}/releases/latest/download/manifest.json"
API_VERSION = 1
MINIMUM_VERSION = "1.0.0"
MANAGEMENT_OWNER = "pi-shared"
APP = Path("/Applications/Freeflow.app")
CLI_REL = Path("Contents/MacOS/freeflow")
MAX_CONFIG = 1024 * 1024
MAX_MANIFEST = 65_536
MAX_ARCHIVE = 150 * 1024 * 1024
LAUNCH_WAIT = 12
QUIT_WAIT = 8
ALLOWED_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
_VERSION_RE = re.compile(r"^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class SetupError(RuntimeError):
    """Fixed, safe diagnostics surfaced to callers."""


def management_receipt_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library/Application Support/Freeflow/management.json"


def desktop_policy_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".config/pi-shared/desktop.json"


def default_agent_dir(home: Path | None = None) -> Path:
    raw = os.environ.get("PI_CODING_AGENT_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    return (home or Path.home()) / ".pi/agent"


def supported() -> bool:
    major = platform.mac_ver()[0].split(".")[0]
    return platform.system() == "Darwin" and platform.machine() == "arm64" and major.isdigit() and int(major) >= 15


def compare_versions(lhs: str, rhs: str) -> int:
    a = [int(p) for p in lhs.split(".")]
    b = [int(p) for p in rhs.split(".")]
    n = max(len(a), len(b))
    a += [0] * (n - len(a))
    b += [0] * (n - len(b))
    return -1 if a < b else (1 if a > b else 0)


def _directory_info(info: os.stat_result) -> None:
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in {0, os.getuid()} or
            (info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX))):
        raise SetupError("Unsafe directory ownership or permissions.")


@contextmanager
def safe_directory(path: Path, create: bool = False):
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            _directory_info(os.fstat(fd))
        yield fd
    finally:
        os.close(fd)


def _write_atomic_json(path: Path, data: dict) -> None:
    payload = (json.dumps(data, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
    if len(payload) > MAX_CONFIG:
        raise SetupError("Configuration exceeds size limit.")
    with safe_directory(path.parent, create=True) as dir_fd:
        temp_name = f".{path.name}.{uuid.uuid4().hex}.tmp"
        fd = os.open(temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            os.fsync(dir_fd)
        finally:
            try:
                os.unlink(temp_name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass


def _read_private_json(path: Path, limit: int = MAX_CONFIG) -> dict | None:
    try:
        with safe_directory(path.parent) as dir_fd:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                info.st_uid != os.getuid() or info.st_mode & 0o022 or info.st_size > limit):
            raise SetupError(f"Unsafe JSON file ownership or permissions: {path}")
        raw = os.read(fd, limit + 1)
        if len(raw) > limit:
            raise SetupError(f"File exceeds size limit: {path}")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise SetupError(f"Expected JSON object in {path}")
        return data
    except (ValueError, UnicodeError) as exc:
        raise SetupError(f"Invalid JSON in {path}") from exc
    finally:
        os.close(fd)


def read_management_receipt(home: Path | None = None) -> dict | None:
    path = management_receipt_path(home)
    try:
        data = _read_private_json(path, limit=4096)
    except SetupError:
        return {"invalid": True, "path": str(path)}
    if data is None:
        return None
    if data.get("schemaVersion") != 1 or not isinstance(data.get("owner"), str) or not data["owner"]:
        return {"invalid": True, "path": str(path)}
    return data


def write_management_receipt(version: str, *, channel: str = "stable", app_path: Path = APP, home: Path | None = None) -> Path:
    path = management_receipt_path(home)
    _write_atomic_json(path, {
        "schemaVersion": 1,
        "owner": MANAGEMENT_OWNER,
        "channel": channel,
        "applicationPath": str(app_path),
        "installedVersion": version,
    })
    return path


def remove_management_receipt(home: Path | None = None) -> bool:
    path = management_receipt_path(home)
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def app_info(app_path: Path = APP) -> dict:
    info = {
        "present": False,
        "appPath": str(app_path),
        "bundleId": None,
        "version": None,
        "build": None,
        "cliPath": str(app_path / CLI_REL),
        "cliPresent": False,
        "legacy": False,
    }
    try:
        st = app_path.lstat()
        if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode):
            return info
        plist_path = app_path / "Contents/Info.plist"
        pst = plist_path.lstat()
        if not stat.S_ISREG(pst.st_mode) or stat.S_ISLNK(pst.st_mode) or pst.st_size > 262_144:
            return info
        plist = plistlib.loads(plist_path.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return info
    if not isinstance(plist, dict):
        return info
    bundle_id = plist.get("CFBundleIdentifier")
    version = plist.get("CFBundleShortVersionString")
    build_raw = plist.get("CFBundleVersion")
    build = int(build_raw) if isinstance(build_raw, str) and build_raw.isdigit() else (
        build_raw if isinstance(build_raw, int) else None
    )
    cli = app_path / CLI_REL
    cli_present = False
    try:
        cst = cli.lstat()
        cli_present = stat.S_ISREG(cst.st_mode) and bool(cst.st_mode & 0o111) and not (cst.st_mode & 0o002)
    except OSError:
        cli_present = False
    info.update(
        present=True,
        bundleId=bundle_id if isinstance(bundle_id, str) else None,
        version=version if isinstance(version, str) else None,
        build=build,
        cliPresent=cli_present,
        legacy=bundle_id == LEGACY_BUNDLE_ID,
    )
    return info


def ownership(app_path: Path = APP, home: Path | None = None) -> str:
    app = app_info(app_path)
    if not app["present"]:
        return "missing"
    if app["legacy"]:
        return "legacy"
    if app["bundleId"] != BUNDLE_ID:
        return "unknown"
    receipt = read_management_receipt(home)
    if receipt and not receipt.get("invalid") and receipt.get("owner") == MANAGEMENT_OWNER:
        return "managed"
    return "independent"


def run_bounded(command: list[str | Path], *, timeout: int = 30, label: str = "command") -> tuple[int, bytes, bytes]:
    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"}
    process = subprocess.Popen(
        [str(c) for c in command],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    output = {"stdout": bytearray(), "stderr": bytearray()}
    deadline = time.monotonic() + timeout
    size = 0
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, "stdout")
            selector.register(process.stderr, selectors.EVENT_READ, "stderr")
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SetupError(f"{label} timed out.")
                for key, _ in selector.select(min(remaining, 0.2)):
                    chunk = os.read(key.fileobj.fileno(), 65_536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    size += len(chunk)
                    if size > MAX_CONFIG:
                        raise SetupError(f"{label} exceeded output limit.")
                    output[key.data].extend(chunk)
            code = process.wait(timeout=max(0.05, deadline - time.monotonic()))
        return code, bytes(output["stdout"]), bytes(output["stderr"])
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        process.stdout.close()
        process.stderr.close()


def verify_bundle_signature(app_path: Path) -> None:
    app_req = (
        f'=anchor apple generic and identifier "{BUNDLE_ID}" and '
        f'certificate leaf[subject.OU] = "{TEAM_ID}" and '
        'certificate 1[field.1.2.840.113635.100.6.2.6] exists and '
        'certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
    )
    code, _, _ = run_bounded(["/usr/bin/codesign", "--verify", "--deep", "--strict", "-R", app_req, app_path], timeout=60, label="codesign app")
    if code:
        raise SetupError("Freeflow.app Developer ID signature/bundle verification failed.")
    cli = app_path / CLI_REL
    cli_req = (
        f'=anchor apple generic and identifier "{CLI_IDENTIFIER}" and '
        f'certificate leaf[subject.OU] = "{TEAM_ID}" and '
        'certificate 1[field.1.2.840.113635.100.6.2.6] exists and '
        'certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
    )
    code, _, _ = run_bounded(["/usr/bin/codesign", "--verify", "--strict", "-R", cli_req, cli], timeout=15, label="codesign cli")
    if code:
        raise SetupError("Freeflow embedded CLI Developer ID signature verification failed.")


def verify_cli_version(cli_path: Path, expected_version: str | None = None) -> str:
    code, out, _ = run_bounded([cli_path, "--version"], timeout=10, label="freeflow --version")
    if code:
        raise SetupError("Freeflow CLI failed to start.")
    line = out.decode("utf-8", errors="replace").strip()
    m = re.fullmatch(r"Freeflow\s+([0-9]+\.[0-9]+\.[0-9]+)\s+\(build\s+([0-9]+),\s+api\s+([0-9]+)\)", line)
    if not m:
        raise SetupError("Freeflow CLI returned an unexpected version string.")
    version, _, api = m.groups()
    if int(api) != API_VERSION:
        raise SetupError(f"Freeflow CLI apiVersion {api} is incompatible with supported apiVersion {API_VERSION}.")
    if expected_version and version != expected_version:
        raise SetupError(f"Freeflow CLI version {version} does not match manifest {expected_version}.")
    return version


def probe_status(cli_path: Path = APP / CLI_REL) -> dict | None:
    if not cli_path.exists():
        return None
    code, out, _ = run_bounded([cli_path, "status"], timeout=6, label="freeflow status")
    try:
        data = json.loads(out.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


class _OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or
                parsed.username or parsed.password or parsed.port not in {None, 443}):
            raise SetupError("Release download redirected outside official GitHub asset hosts.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_manifest(data: object) -> dict:
    if not isinstance(data, dict):
        raise SetupError("Release manifest must be a JSON object.")
    version = data.get("version")
    build = data.get("build")
    api_version = data.get("apiVersion")
    bundle_id = data.get("bundleId")
    team_id = data.get("teamId")
    url = data.get("url")
    sha256 = data.get("sha256")
    if (data.get("schemaVersion") != 1 or not isinstance(version, str) or not _VERSION_RE.fullmatch(version)
            or not isinstance(build, int) or isinstance(build, bool) or build < 1
            or api_version != API_VERSION
            or bundle_id != BUNDLE_ID or team_id != TEAM_ID
            or not isinstance(url, str) or not isinstance(sha256, str) or not _SHA256_RE.fullmatch(sha256)):
        raise SetupError("Freeflow release manifest failed contract validation.")
    if compare_versions(version, MINIMUM_VERSION) < 0:
        raise SetupError(f"Freeflow release {version} is below minimum supported version {MINIMUM_VERSION}.")
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or
            parsed.username or parsed.password or parsed.port not in {None, 443}):
        raise SetupError("Freeflow release URL is outside official GitHub hosts.")
    return data


def fetch_manifest(url: str = MANIFEST_URL) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OfficialRedirect())
    try:
        with opener.open(url, timeout=15) as response:
            if response.status != 200:
                raise SetupError(f"Freeflow manifest returned HTTP {response.status}.")
            raw = response.read(MAX_MANIFEST + 1)
    except (OSError, urllib.error.URLError, http.client.HTTPException) as exc:
        raise SetupError("Could not fetch Freeflow release manifest from GitHub.") from exc
    if len(raw) > MAX_MANIFEST:
        raise SetupError("Freeflow release manifest exceeds size limit.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise SetupError("Invalid JSON in Freeflow release manifest.") from exc
    return validate_manifest(data)


def download_verified(url: str, expected_sha256: str, destination: Path) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OfficialRedirect())
    digest = hashlib.sha256()
    size = 0
    started = time.monotonic()
    with opener.open(url, timeout=20) as response, destination.open("xb") as target:
        if response.status != 200:
            raise SetupError("Freeflow release archive download failed.")
        while True:
            if time.monotonic() - started > 180:
                raise SetupError("Freeflow release download timed out.")
            block = response.read(65_536)
            if not block:
                break
            size += len(block)
            if size > MAX_ARCHIVE:
                raise SetupError("Freeflow release archive exceeds size limit.")
            target.write(block)
            digest.update(block)
            delay = size / 25_000_000 - (time.monotonic() - started)
            if delay > 0:
                time.sleep(delay)
    if digest.hexdigest() != expected_sha256:
        raise SetupError("Freeflow release archive SHA-256 mismatch; nothing was installed.")


def _quit_running_freeflow() -> bool:
    """Cleanly ask running Freeflow.app (com.gtlabs.freeflow) for the current UID to quit."""
    uid = str(os.getuid())
    code, out, _ = run_bounded(["/usr/bin/pgrep", "-u", uid, "-x", "DesktopLive"], timeout=5, label="check Freeflow process")
    if code == 1 or (code == 0 and not out.strip()):
        return False
    if code != 0:
        raise SetupError("Unable to check whether Freeflow.app is running.")
    for bundle_id in (BUNDLE_ID, LEGACY_BUNDLE_ID):
        run_bounded(["/usr/bin/osascript", "-e", f'if application id "{bundle_id}" is running then tell application id "{bundle_id}" to quit'], timeout=5, label="quit Freeflow")
    deadline = time.monotonic() + QUIT_WAIT
    while time.monotonic() < deadline:
        code, out, _ = run_bounded(["/usr/bin/pgrep", "-u", uid, "-x", "DesktopLive"], timeout=5, label="wait Freeflow quit")
        if code == 1 or (code == 0 and not out.strip()):
            return True
        if code != 0:
            raise SetupError("Unable to verify Freeflow.app exited cleanly.")
        time.sleep(0.25)
    raise SetupError("Freeflow.app did not quit cleanly in time; close it and retry update.")


def _launch_background(app_path: Path = APP) -> None:
    code, _, _ = run_bounded(["/usr/bin/open", "-g", "-a", app_path, "--args", "--background"], timeout=10, label="launch Freeflow")
    if code != 0:
        raise SetupError("Could not launch Freeflow.app in background mode.")


def _wait_for_healthy_status(cli_path: Path, timeout: int = LAUNCH_WAIT) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st = probe_status(cli_path)
        if st and st.get("status") == "ok" and st.get("apiVersion") == API_VERSION:
            return st
        time.sleep(0.3)
    return None


def install_or_upgrade_app(
    manifest: dict,
    *,
    app_path: Path = APP,
    home: Path | None = None,
    is_upgrade: bool = False,
) -> dict:
    """Download, verify, atomically swap (with rollback on failure), and record management receipt."""
    manifest = validate_manifest(manifest)
    current = app_info(app_path)
    if is_upgrade and current["present"] and current["version"]:
        if (compare_versions(manifest["version"], current["version"]) < 0 or
                (compare_versions(manifest["version"], current["version"]) == 0 and
                 current["build"] is not None and manifest["build"] <= current["build"])):
            return {"changed": False, "version": current["version"], "build": current["build"]}

    # Defer if an active delegated run or direct operation is in progress.
    if current["present"] and current["cliPresent"]:
        live = probe_status(app_path / CLI_REL)
        if live and (live.get("activeTaskId") or live.get("access") == "busy"):
            raise SetupError("Freeflow has an active task in progress; finish or stop it before updating.")

    stage_parent = app_path.parent
    try:
        stage_dir = Path(tempfile.mkdtemp(prefix=".freeflow-stage-", dir=stage_parent))
    except OSError as exc:
        raise SetupError(f"Cannot write to {stage_parent}; check /Applications permissions.") from exc

    backup_path: Path | None = None
    try:
        archive = stage_dir / "Freeflow.zip"
        download_verified(manifest["url"], manifest["sha256"], archive)
        payload = stage_dir / "payload"
        payload.mkdir(mode=0o700)
        code, _, _ = run_bounded(["/usr/bin/ditto", "-x", "-k", archive, payload], timeout=120, label="extract Freeflow")
        staged = payload / "Freeflow.app"
        if code != 0 or [c.name for c in payload.iterdir()] != ["Freeflow.app"] or staged.is_symlink():
            raise SetupError("Freeflow archive had unexpected contents; nothing was installed.")
        verify_bundle_signature(staged)
        staged_info = app_info(staged)
        if staged_info["bundleId"] != BUNDLE_ID or staged_info["version"] != manifest["version"] or staged_info["build"] != manifest["build"]:
            raise SetupError("Staged Freeflow.app Info.plist did not match release manifest.")
        verify_cli_version(staged / CLI_REL, expected_version=manifest["version"])

        # Recheck busy state immediately before quitting in case a task started during download.
        if current["present"] and current["cliPresent"]:
            live_now = probe_status(app_path / CLI_REL)
            if live_now and (live_now.get("activeTaskId") or live_now.get("access") == "busy"):
                raise SetupError("Freeflow started a task during download; deferring update.")
        was_running = _quit_running_freeflow()
        if app_path.exists():
            backup_path = stage_parent / f".Freeflow.app.prev-{uuid.uuid4().hex[:8]}"
            os.rename(app_path, backup_path)
        try:
            os.rename(staged, app_path)
            _launch_background(app_path)
            healthy = _wait_for_healthy_status(app_path / CLI_REL)
            if is_upgrade and healthy is None and backup_path is not None:
                raise SetupError("Updated Freeflow.app failed post-upgrade health check; rolling back.")
        except Exception:
            # Roll back to previous verified bundle if available.
            if backup_path is not None and backup_path.exists():
                if app_path.exists():
                    shutil.rmtree(app_path, ignore_errors=True)
                os.rename(backup_path, app_path)
                if was_running:
                    try:
                        _launch_background(app_path)
                    except SetupError:
                        pass
            raise
        if backup_path is not None and backup_path.exists():
            shutil.rmtree(backup_path, ignore_errors=True)
        write_management_receipt(manifest["version"], channel="stable", app_path=app_path, home=home)
        return {"changed": True, "version": manifest["version"], "build": manifest["build"]}
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def mcp_entry(cli_path: Path = APP / CLI_REL) -> dict:
    return {
        "command": str(cli_path),
        "args": ["mcp"],
        "timeout": 630,
        "enabled": True,
        "exposure": "codemode",
    }


def _load_mcp(agent_dir: Path) -> tuple[Path, dict]:
    path = agent_dir / "mcp.json"
    doc = _read_private_json(path)
    if doc is None:
        return path, {"mcpServers": {}}
    if not isinstance(doc.get("mcpServers", {}), dict):
        raise SetupError(f"Invalid mcpServers object in {path}")
    doc.setdefault("mcpServers", {})
    return path, doc


def has_active_peekaboo(agent_dir: Path) -> bool:
    try:
        _, doc = _load_mcp(agent_dir)
    except SetupError:
        return False
    entry = doc.get("mcpServers", {}).get("peekaboo")
    return isinstance(entry, dict) and entry.get("enabled", True) is not False


def _enabled_entry(servers, cli_path):
    """Preserve custom timeouts, tool exposure, and other user preferences."""
    if "freeflow" not in servers:
        return mcp_entry(cli_path)
    entry = servers["freeflow"]
    if not isinstance(entry, dict) or entry.get("command") != str(cli_path) or entry.get("args") != ["mcp"]:
        raise SetupError("Custom Freeflow MCP command; review mcp.json before enabling it. No entry was replaced.")
    return {**entry, "enabled": True}


def desktop_snapshot(agent_dir):
    _, doc = _load_mcp(agent_dir)
    servers = doc["mcpServers"]
    # Bind only the affected records. The digest is never used to reconstruct
    # values or show private configuration in a report.
    entries = {k: servers[k] for k in ("freeflow", "peekaboo") if k in servers}
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def configure_mcp(agent_dir: Path, *, cli_path: Path = APP / CLI_REL, disable_peekaboo: bool = True,
                  home: Path | None = None, expected=None) -> dict:
    if expected is not None and desktop_snapshot(agent_dir) != expected:
        raise SetupError("Desktop settings changed; review the Freeflow plan again.")
    path, doc = _load_mcp(agent_dir)
    servers = doc["mcpServers"]
    peekaboo_disabled = False
    if disable_peekaboo and isinstance(servers.get("peekaboo"), dict) and servers["peekaboo"].get("enabled", True) is not False:
        servers["peekaboo"] = {**servers["peekaboo"], "enabled": False}
        peekaboo_disabled = True
    servers["freeflow"] = _enabled_entry(servers, cli_path)
    _write_atomic_json(path, doc)
    _write_atomic_json(desktop_policy_path(home), {"schemaVersion": 1, "controller": "freeflow"})
    return {"configPath": str(path), "peekabooDisabled": peekaboo_disabled}


def set_desktop_controller(agent_dir: Path, controller: str, *, cli_path: Path = APP / CLI_REL, home: Path | None = None) -> dict:
    if controller not in {"freeflow", "peekaboo", "none"}:
        raise SetupError("Controller must be freeflow, peekaboo, or none.")
    path, doc = _load_mcp(agent_dir)
    servers = doc["mcpServers"]
    if controller == "freeflow":
        if not cli_path.exists():
            raise SetupError(f"Freeflow CLI not found at {cli_path}. Install Freeflow first.")
        servers["freeflow"] = _enabled_entry(servers, cli_path)
        if isinstance(servers.get("peekaboo"), dict):
            servers["peekaboo"] = {**servers["peekaboo"], "enabled": False}
    elif controller == "peekaboo":
        if not isinstance(servers.get("peekaboo"), dict):
            raise SetupError("Peekaboo is not configured in mcp.json. Run /setup peekaboo first.")
        servers["peekaboo"] = {**servers["peekaboo"], "enabled": True}
        if isinstance(servers.get("freeflow"), dict):
            servers["freeflow"] = {**servers["freeflow"], "enabled": False}
    else:
        for name in ("freeflow", "peekaboo"):
            if isinstance(servers.get(name), dict):
                servers[name] = {**servers[name], "enabled": False}
    _write_atomic_json(path, doc)
    _write_atomic_json(desktop_policy_path(home), {"schemaVersion": 1, "controller": controller})
    return {"controller": controller, "configPath": str(path)}


def detach_mcp(agent_dir: Path) -> bool:
    try:
        path, doc = _load_mcp(agent_dir)
    except SetupError:
        return False
    servers = doc.get("mcpServers", {})
    if "freeflow" not in servers:
        return False
    del servers["freeflow"]
    _write_atomic_json(path, doc)
    return True


def active_controller(agent_dir: Path, home: Path | None = None) -> str:
    try:
        _, doc = _load_mcp(agent_dir)
        servers = doc.get("mcpServers", {})
        ff = isinstance(servers.get("freeflow"), dict) and servers["freeflow"].get("enabled", True) is not False
        pk = isinstance(servers.get("peekaboo"), dict) and servers["peekaboo"].get("enabled", True) is not False
        if ff and pk:
            return "conflict"
        if ff:
            return "freeflow"
        if pk:
            return "peekaboo"
    except SetupError:
        pass
    try:
        policy = _read_private_json(desktop_policy_path(home))
        if policy and policy.get("controller") in {"freeflow", "peekaboo", "none"}:
            return policy["controller"]
    except SetupError:
        pass
    return "none"


def validate_saved(selection: object) -> None:
    if not isinstance(selection, dict) or selection.get("kind") not in {"managed", "existing", "skip"}:
        raise RuntimeError("Invalid saved Freeflow selection; rerun setup.")


def collect(
    requested: str | None,
    no_freeflow: bool,
    previous: dict | None,
    agent_dir: Path,
    *,
    is_macos: bool | None = None,
    app_path: Path = APP,
    home: Path | None = None,
) -> dict:
    """Resolve Freeflow setup choice: default-on for fresh macOS installs, non-disruptive for existing Peekaboo users."""
    macos = (platform.system() == "Darwin") if is_macos is None else is_macos
    if not macos:
        return {"kind": "skip"}
    if no_freeflow or requested == "skip":
        return {"kind": "skip"}
    if requested == "adopt":
        return {"kind": "managed", "channel": "stable", "adopt": True}
    if requested == "managed":
        if is_macos is None and not supported():
            raise SetupError("Freeflow requires Apple Silicon and macOS 15 or newer.")
        return {"kind": "managed", "channel": "stable"}
    if requested == "existing":
        return {"kind": "existing"}

    # Only a fresh setup gets defaults. A repair or unrelated feature addition
    # must not undo a desktop switch, adopt an independent app, or opt in an
    # older profile that has never been offered Freeflow.
    if requested == "enable":
        return {"kind": "existing"} if ownership(app_path, home) == "independent" else {"kind": "managed", "channel": "stable"}
    if has_active_peekaboo(agent_dir):
        return {"kind": "skip", "reason": "peekaboo-preserved"}
    _, doc = _load_mcp(agent_dir)
    entry = doc["mcpServers"].get("freeflow")
    if isinstance(entry, dict) and entry.get("enabled") is False:
        return {"kind": "skip"}
    if previous:
        saved = previous.get("freeflow")
        if not saved:
            return {"kind": "skip", "reason": "not-selected"}
        if saved.get("kind") == "skip":
            return dict(saved)
    if is_macos is None and not supported():
        return {"kind": "skip", "reason": "not-selected"}
    own = ownership(app_path, home)
    if previous and own == "missing" and previous.get("status") != "incomplete":
        return {"kind": "skip"}
    if own == "independent":
        # Respect existing standalone app; wire MCP without hijacking its updater unless user opts into adopt.
        return {"kind": "existing"}
    return {"kind": "managed", "channel": "stable"}


def describe(selection: dict, *, app_path: Path = APP, home: Path | None = None) -> None:
    kind = (selection or {}).get("kind", "skip")
    if kind == "managed":
        own = ownership(app_path, home)
        if selection.get("adopt"):
            print("  Desktop control (Freeflow): adopt existing Freeflow.app into pi-shared updates + wire MCP.")
        elif own == "managed":
            info = app_info(app_path)
            print(f"  Desktop control (Freeflow): managed by pi-shared (installed {info.get('version') or 'unknown'}) + MCP wired.")
        else:
            print("  Desktop control (Freeflow): install Freeflow.app (default on macOS), manage updates via pi-shared, wire MCP.")
    elif kind == "existing":
        print("  Desktop control (Freeflow): wire existing standalone Freeflow.app to MCP (keeps standalone updater).")
    elif selection.get("reason") == "peekaboo-preserved":
        print("  Desktop control: preserving existing Peekaboo setup (switch anytime with `pi-shared desktop use freeflow`).")


def apply_setup(selection: dict, agent_dir: Path, *, app_path: Path = APP, home: Path | None = None, expected=None) -> None:
    kind = (selection or {}).get("kind", "skip")
    if kind == "skip":
        return
    if expected is not None and desktop_snapshot(agent_dir) != expected:
        raise SetupError("Desktop settings changed; review the Freeflow plan again.")
    _enabled_entry(_load_mcp(agent_dir)[1]["mcpServers"], app_path / CLI_REL)
    if kind == "managed":
        own = ownership(app_path, home)
        if own == "unknown":
            raise SetupError("Unexpected app at /Applications/Freeflow.app; inspect it before continuing.")
        if selection.get("adopt"):
            info = app_info(app_path)
            if not info["present"] or info["bundleId"] != BUNDLE_ID or not info["cliPresent"]:
                raise SetupError("Cannot adopt Freeflow: /Applications/Freeflow.app (com.gtlabs.freeflow) with embedded CLI not found.")
            verify_bundle_signature(app_path)
            version = verify_cli_version(app_path / CLI_REL)
            write_management_receipt(version, channel="stable", app_path=app_path, home=home)
        elif own in {"missing", "legacy"}:
            manifest = fetch_manifest()
            install_or_upgrade_app(manifest, app_path=app_path, home=home, is_upgrade=False)
        elif own == "independent":
            raise SetupError("Freeflow has its own updater. Choose --freeflow existing or explicitly adopt it.")
        else:
            verify_bundle_signature(app_path)
    elif kind == "existing":
        info = app_info(app_path)
        if not info["present"] or not info["cliPresent"]:
            raise SetupError("Freeflow.app with embedded CLI not found in /Applications; install Freeflow first or use --freeflow managed.")
        verify_bundle_signature(app_path)
    configure_mcp(agent_dir, cli_path=app_path / CLI_REL, home=home, expected=expected)


def update_freeflow(data: dict, *, plan: bool = False, app_path: Path = APP, home: Path | None = None) -> None:
    if platform.system() != "Darwin":
        return
    own = ownership(app_path, home)
    info = app_info(app_path)

    # A later explicit release overrides even a legacy 'managed' setup receipt.
    if own == "managed":
        if plan:
            print(f"  Freeflow (managed): installed {info.get('version') or 'missing'}; checks {GITHUB_REPO} stable release on update.")
            return
        try:
            manifest = fetch_manifest()
            outcome = install_or_upgrade_app(manifest, app_path=app_path, home=home, is_upgrade=True)
            if outcome["changed"]:
                print(f"  Freeflow updated -> {outcome['version']} (build {outcome['build']}).")
            else:
                print(f"  Freeflow {outcome['version']} is current.")
        except (SetupError, OSError, ValueError, http.client.HTTPException) as exc:
            if not isinstance(exc, SetupError):
                exc = "check network and app permissions"
            # Advisory isolation: never abort unrelated module updates when Freeflow has
            # no published release yet, is offline, or is busy with an active task.
            print(f"  ! Freeflow (managed): skipped update ({exc}); existing installation preserved.")
        return

    if own == "independent":
        print(f"  Freeflow (independently installed): {info.get('version') or 'unknown'}; not updated by pi-shared.")
        if plan:
            print("  Use pi-shared features freeflow to review updater ownership.")
    elif own == "legacy":
        print("  Freeflow: legacy dev bundle (org.desktop-engine.DesktopLive) detected; run `pi-shared freeflow apply` to install com.gtlabs.freeflow.")


def _report(action: str) -> dict:
    return {
        "schemaVersion": 1,
        "component": "freeflow",
        "action": action,
        "ok": False,
        "summary": "Freeflow operation not completed.",
        "actions": [],
        "warnings": [],
        "errors": [],
        "nextSteps": [],
        "evidence": {
            "appPath": str(APP),
            "installed": False,
            "version": None,
            "build": None,
            "bundleId": None,
            "cliPath": str(APP / CLI_REL),
            "cliPresent": False,
            "ownership": "missing",
            "controller": "none",
            "mcpConfigured": False,
            "running": "not-tested",
            "access": "not-tested",
            "permissions": {"accessibility": "unknown", "screenRecording": "unknown", "inputMonitoring": "unknown"},
            "desktop": "not-tested",
        },
    }


def _populate_inventory(rep: dict, agent_dir: Path, *, app_path: Path = APP, home: Path | None = None) -> dict:
    info = app_info(app_path)
    own = ownership(app_path, home)
    ctrl = active_controller(agent_dir, home)
    _, doc = _load_mcp(agent_dir)
    ff_entry = doc.get("mcpServers", {}).get("freeflow")
    configured = isinstance(ff_entry, dict) and ff_entry.get("enabled", True) is not False
    rep["evidence"].update(
        appPath=str(app_path),
        installed=info["present"],
        version=info["version"],
        build=info["build"],
        bundleId=info["bundleId"],
        cliPath=info["cliPath"],
        cliPresent=info["cliPresent"],
        ownership=own,
        controller=ctrl,
        mcpConfigured=configured,
    )
    return info


def _plan_id(rep, agent_dir):
    payload = json.dumps(["apply", str(agent_dir), rep["evidence"], desktop_snapshot(agent_dir)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def main(argv: list[str], lock) -> int:
    action = argv[0] if argv and argv[0] in {"plan", "status", "apply", "check", "adopt", "release"} else "unknown"
    rep = _report(action)
    parser = argparse.ArgumentParser(prog="pi-shared freeflow", description="Manage Freeflow.app desktop integration and updater ownership.")
    parser.add_argument("action", choices=["plan", "status", "apply", "check", "adopt", "release"])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--agent-dir", help="Profile directory (default PI_CODING_AGENT_DIR or ~/.pi/agent)")
    parser.add_argument("--yes", action="store_true", help="Approve apply/adopt/release")
    parser.add_argument("--expected-plan", help="Plan ID returned by plan")
    try:
        args = parser.parse_args(argv)
        agent_dir = Path(args.agent_dir).expanduser().resolve() if args.agent_dir else default_agent_dir()
        info = _populate_inventory(rep, agent_dir)
        def reviewed_snapshot():
            _populate_inventory(rep, agent_dir)
            if args.expected_plan and args.expected_plan != _plan_id(rep, agent_dir):
                raise SetupError("Freeflow plan is stale. Review it again.")
            return desktop_snapshot(agent_dir)

        if args.action in {"plan", "status"}:
            rep["planId"] = _plan_id(rep, agent_dir)
            if not info["present"] or info["legacy"]:
                rep["actions"].append(f"Download, verify (Team {TEAM_ID}, {BUNDLE_ID}), and install Freeflow.app into {APP}.")
                rep["actions"].append("Record pi-shared updater ownership in ~/Library/Application Support/Freeflow/management.json.")
            elif rep["evidence"]["ownership"] == "independent":
                rep["warnings"].append("Freeflow.app is independently installed; run `pi-shared freeflow adopt` if you want pi-shared to manage its updates.")
            if not rep["evidence"]["mcpConfigured"]:
                rep["actions"].append(f"Configure `freeflow` MCP server ({APP / CLI_REL} mcp) in {agent_dir / 'mcp.json'}.")
            if has_active_peekaboo(agent_dir):
                rep["actions"].append("Disable `peekaboo` in mcp.json so only one desktop controller runs (Peekaboo.app is kept).")
            rep["summary"] = "Offline Freeflow inventory; permissions and desktop actions not tested."
            rep["ok"] = True
        elif args.action == "apply":
            if not args.yes:
                raise SetupError("Apply requires --yes approval.")
            with lock():
                expected = reviewed_snapshot()
                info = app_info()
                _enabled_entry(_load_mcp(agent_dir)[1]["mcpServers"], APP / CLI_REL)
                if not info["present"] or info["legacy"]:
                    if not supported():
                        raise SetupError("Freeflow requires Apple Silicon and macOS 15 or newer.")
                    manifest = fetch_manifest()
                    outcome = install_or_upgrade_app(manifest)
                    rep["actions"].append(f"Installed verified Freeflow.app {outcome['version']} into {APP} (managed by pi-shared).")
                else:
                    verify_bundle_signature(APP)
                res = configure_mcp(agent_dir, expected=expected)
                rep["actions"].append(f"Configured Freeflow MCP in {res['configPath']}.")
                if res["peekabooDisabled"]:
                    rep["actions"].append("Disabled Peekaboo MCP entry so only Freeflow is active.")
            _populate_inventory(rep, agent_dir)
            rep["summary"] = "Freeflow installed and configured for Pi MCP."
            rep["nextSteps"].extend([
                "Grant Accessibility, Screen Recording, and Input Monitoring to Freeflow.app in System Settings if prompted.",
                "Run /reload or restart Pi, then run `/setup freeflow` check to verify.",
            ])
            rep["ok"] = True
        elif args.action == "adopt":
            if not args.yes:
                raise SetupError("Adopt requires --yes approval.")
            with lock():
                apply_setup({"kind": "managed", "adopt": True}, agent_dir, expected=reviewed_snapshot())
            _populate_inventory(rep, agent_dir)
            rep["actions"].append("Adopted existing Freeflow.app into pi-shared managed updates and wired MCP.")
            rep["summary"] = "Freeflow adopted into pi-shared updates."
            rep["ok"] = True
        elif args.action == "release":
            if not args.yes:
                raise SetupError("Release requires --yes approval.")
            with lock():
                reviewed_snapshot()
                removed = remove_management_receipt()
            _populate_inventory(rep, agent_dir)
            rep["actions"].append("Removed pi-shared management receipt; Freeflow's standalone updater is re-enabled." if removed else "No pi-shared management receipt was present.")
            rep["summary"] = "Released Freeflow updater ownership to standalone Freeflow."
            rep["ok"] = True
        elif args.action == "check":
            if not info["present"] or not info["cliPresent"]:
                raise SetupError("Freeflow.app or embedded CLI is missing.")
            verify_bundle_signature(APP)
            verify_cli_version(APP / CLI_REL)
            st = probe_status(APP / CLI_REL)
            if not st or st.get("status") != "ok":
                rep["evidence"]["running"] = "no"
                rep["nextSteps"].append("Open Freeflow.app (or run `open -ga Freeflow --args --background`) and recheck.")
                raise SetupError("Freeflow.app is installed and verified, but its local resident is not running.")
            rep["evidence"]["running"] = "yes"
            rep["evidence"]["access"] = str(st.get("access", "unknown"))
            perms = st.get("permissions") or {}
            rep["evidence"]["permissions"] = {
                "accessibility": "granted" if perms.get("accessibility") else "denied",
                "screenRecording": "granted" if perms.get("screenRecording") else "denied",
                "inputMonitoring": "granted" if perms.get("inputMonitoring") else "denied",
            }
            rep["summary"] = f"Freeflow {info.get('version')} verified; local resident is {rep['evidence']['access']}."
            rep["ok"] = True
        code = 0
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as exc:
        rep["errors"].append(str(exc) if isinstance(exc, RuntimeError) else
                             "Freeflow setup failed. Check network and local permissions, then retry.")
        code = 1
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    if "--json" in argv:
        print(json.dumps(rep, sort_keys=True))
    else:
        print(rep["summary"])
        if action == "check" and rep["ok"]:
            print("  Permissions: " + ", ".join(f"{k}: {v}" for k, v in rep["evidence"]["permissions"].items()))
        for k in ("actions", "warnings", "errors", "nextSteps"):
            for item in rep[k]:
                print(f"  {k}: {item}")
    return code


def desktop_main(argv: list[str], lock) -> int:
    parser = argparse.ArgumentParser(prog="pi-shared desktop", description="Select the active macOS desktop controller (freeflow, peekaboo, or none).")
    sub = parser.add_subparsers(dest="sub", required=True)
    p_status = sub.add_parser("status", help="Show active desktop controller")
    p_status.add_argument("--agent-dir")
    p_status.add_argument("--json", action="store_true")
    p_use = sub.add_parser("use", help="Switch active desktop controller without removing apps")
    p_use.add_argument("controller", choices=["freeflow", "peekaboo", "none"])
    p_use.add_argument("--agent-dir")
    p_use.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    agent_dir = Path(args.agent_dir).expanduser().resolve() if args.agent_dir else default_agent_dir()
    try:
        if args.sub == "status":
            ctrl = active_controller(agent_dir)
            out = {"ok": True, "controller": ctrl, "freeflowOwnership": ownership()}
        else:
            with lock():
                res = set_desktop_controller(agent_dir, args.controller)
            out = {"ok": True, **res, "nextStep": "Run /reload or restart Pi for the controller change to take effect."}
        if args.json:
            print(json.dumps(out, sort_keys=True))
        else:
            print(f"Active desktop controller: {out['controller']}")
            if "nextStep" in out:
                print(f"Next: {out['nextStep']}")
        return 0
    except SetupError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        else:
            print(f"pi-shared desktop: {exc}", file=sys.stderr)
        return 1
