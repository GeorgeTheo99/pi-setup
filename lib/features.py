"""Offline feature inventory shared by the terminal and Pi's /setup.

Only display metadata crosses the JSON boundary. Never emit receipt contents,
profile paths, endpoints, command lines or credentials.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import platform
import time

import freeflow_setup as desktop
import model_access
import pi_jobs_setup


@dataclass(frozen=True)
class Feature:
    id: str
    label: str
    description: str
    since: str
    backend: str = "setup"
    suggest: bool = False
    default: bool = False
    conflicts: tuple[str, ...] = ()


CATALOG = (
    Feature("freeflow", "Freeflow", "Let Pi see and control your Mac.", "0.1.83",
            backend="desktop", suggest=True, default=True, conflicts=("peekaboo",)),
    Feature("search", "Web search", "Search and read web pages.", "0.1.16"),
    Feature("pi-jobs", "Scheduled jobs", "Run Pi tasks on a schedule.", "0.1.42"),
    Feature("models", "Native providers", "Use subscriptions or API keys in Pi.", "0.1.8", default=True),
    Feature("model-gateway", "Model Gateway", "Connect to a server or run one here.", "0.1.0"),
    Feature("omlx", "Local models (oMLX)", "Run models through a local gateway.", "0.1.0",
            conflicts=("existing-gateway",)),
    Feature("peekaboo", "Peekaboo", "Use the alternative Mac desktop controller.", "0.1.21",
            backend="desktop", conflicts=("freeflow",)),
)
BY_ID = {item.id: item for item in CATALOG}
REMINDER_SECONDS = 7 * 24 * 60 * 60


def validate_preferences(prefs):
    # Future IDs may survive a rollback. Zero means dismissed, otherwise the
    # value is the first time we may offer the feature again (Unix seconds).
    if not isinstance(prefs, dict) or any(not isinstance(key, str) or type(value) is not int or value < 0
                                          for key, value in prefs.items()):
        raise RuntimeError("Invalid feature preferences in setup receipt.")


def profile(data):
    return Path(data["agent_dir"]) if data else desktop.default_agent_dir()


def independent_gateway(data):
    if "model-gateway" in (data or {}).get("modules", ()):
        return False
    settings = (data or {}).get("settings", {})
    parent = Path(settings.get("MODEL_GATEWAY_PLIST_DIR", Path.home() / "Library/LaunchAgents"))
    label = settings.get("MODEL_GATEWAY_LAUNCHD_LABEL", "com.local.model-gateway")
    path = parent / (label + ".plist")
    return path.exists() or path.is_symlink()


def _desktop_status(agent):
    servers = desktop._load_mcp(agent)[1]["mcpServers"]
    enabled = {key for key in ("freeflow", "peekaboo") if isinstance(servers.get(key), dict)
               and servers[key].get("enabled", True) is not False}
    info = desktop.app_info()
    result = {}
    for key in ("freeflow", "peekaboo"):
        if key in servers and not isinstance(servers[key], dict):
            status = "Needs attention"
        elif key in enabled and len(enabled) > 1:
            status = "Conflict"
        elif key == "freeflow" and info["present"] and (not info["cliPresent"] or info["bundleId"] != desktop.BUNDLE_ID):
            status = "Needs attention"
        elif key in enabled:
            status = "App missing" if key == "freeflow" and not info["present"] else "Enabled"
        elif key in servers:
            status = "Disabled"
        elif key == "freeflow" and info["present"]:
            status = "Installed"
        else:
            status = "Available"
        result[key] = status
    return result


def inventory(data=None, agent=None, *, now=None):
    """Report configuration, not runtime health. No probes or service starts."""
    now = time.time() if now is None else now
    data = data or {}
    modules = data.get("modules", ())
    access = model_access.saved(data)
    search = data.get("search", {}).get("kind")
    jobs = data.get("pi_jobs", {}).get("kind")
    status = {
        "models": "Configured" if "direct" in access else "Available",
        "model-gateway": ("Remote" if "existing-gateway" in access else "Local" if "model-gateway" in access else "Available"),
        "omlx": {"install": "Managed", "existing": "Configured", "guide": "Not configured"}.get(data.get("omlx"), "Available"),
        "search": {"local": "Local", "existing": "Remote", "own": "Disabled"}.get(
            search, "Installed" if "local_web_search" in modules else "Available"),
        "pi-jobs": {"local": "Local", "remote": "Remote"}.get(jobs, "Available"),
    }
    if platform.system() == "Darwin":
        agents = Path.home() / "Library/LaunchAgents"
        if jobs in (None, "skip") and pi_jobs_setup.plist_path().exists():
            status["pi-jobs"] = "Independent"
        if status["model-gateway"] == "Available" and independent_gateway(data):
            status["model-gateway"] = "Independent"
        if status["model-gateway"] == "Independent":
            status["omlx"] = "Requires local gateway"
        elif status["omlx"] == "Available" and (agents / "homebrew.mxcl.omlx.plist").exists():
            status["omlx"] = "Independent"
        try:
            status.update(_desktop_status(agent or profile(data)))
        except (OSError, ValueError, desktop.SetupError):
            status.update(freeflow="Needs attention", peekaboo="Needs attention")
        if not desktop.supported() and status["freeflow"] in {"Available", "Installed"}:
            del status["freeflow"]
        if platform.machine() != "arm64" and status["peekaboo"] == "Available":
            del status["peekaboo"]
    else:
        for key in ("pi-jobs", "model-gateway", "omlx"):
            if status[key] == "Available":
                del status[key]
    prefs = data.get("feature_preferences", {})
    considered = set()
    # A legacy receipt with no Freeflow field means 'not asked', not 'no'.
    if data.get("freeflow") and data["freeflow"].get("reason") not in ("not-selected", "peekaboo-preserved"):
        considered.add("freeflow")
    rows = []
    for item in CATALOG:
        if item.id not in status:
            continue
        blocked = set(item.conflicts) & access
        current = "Requires local gateway" if blocked else status[item.id]
        until = prefs.get(item.id)
        # A separately installed app is a deliberate ownership choice. Offer
        # to connect it, never to take over its updater without a second choice.
        new = (item.suggest and data.get("status") == "module-checks-passed" and data.get("version") == 2
               and current in {"Available", "Installed"} and item.id not in considered
               and (until is None or 0 < until <= now))
        rows.append(dict(id=item.id, label=item.label, description=item.description, status=current,
                         isNew=new, since=item.since, conflicts=list(item.conflicts)))
    return rows


def remember(data, key, choice, read_state, write_state, lock):
    """Persist only an explicit decision, never the act of opening a menu."""
    if key not in BY_ID or choice not in {"dismiss", "later"}:
        raise ValueError("Unknown feature decision")
    with lock():
        if read_state() != data:
            raise RuntimeError("Setup changed; reopen Manage features.")
        updated = dict(data.get("feature_preferences", {}))
        updated[key] = 0 if choice == "dismiss" else int(time.time()) + REMINDER_SECONDS
        write_state({**data, "feature_preferences": updated})
