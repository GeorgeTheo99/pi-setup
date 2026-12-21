"""Local update receipts and service ownership. Never stores credential values."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess

SETTINGS = (
    "PI_SHARED_AGENT_DIR", "PI_SHARED_OMLX_AGENT_DIR", "PI_SHARED_CATALOG_PI_AGENT_DIR",
    "PI_SHARED_ALIASES", "PI_SHARED_MODELS_OUT", "PI_SHARED_LAUNCHERS_OUT", "PI_SHARED_CLI_OUT", "PI_SHARED_BIN_DIR",
    "PI_SHARED_DIRECT_ONLY", "PI_SHARED_DIRECT_ENABLED", "PI_SHARED_ENABLE_GATEWAY", "PI_SHARED_DIRECT_LAUNCHERS", "PI_SHARED_LS99_EXTRAS",
    "PI_SETUP_ZSHRC", "PI_SETUP_NO_SHELL_RC", "LOCAL_SEARCH_INSTALL_CONFIG",
    "MODEL_GATEWAY_LAUNCHD_LABEL", "MODEL_GATEWAY_PLIST_DIR", "MODEL_GATEWAY_BIN_DIR",
)
GATEWAY_ENV = set("MODEL_GATEWAY_HOST MODEL_GATEWAY_PORT MODEL_GATEWAY_ADMIN_WRITES MODEL_GATEWAY_CONFIG MODEL_GATEWAY_MODEL_INFO MODEL_GATEWAY_MODEL_INFO_SOURCE MODEL_GATEWAY_LEDGER_PATH GATEWAY_VISION_FALLBACK GATEWAY_VISION_FALLBACK_LOCAL GATEWAY_VISION_FALLBACK_CLOUD GATEWAY_VISION_FALLBACK_MODE GATEWAY_VISION_FALLBACK_MAX_IMAGES GATEWAY_VISION_OBSERVATION_CACHE_TTL_SECONDS GATEWAY_VISION_EXTRACTION_TOTAL_TIMEOUT_SECONDS MODEL_GATEWAY_LOG_DIR MODEL_GATEWAY_BACKUP_DIR MODEL_GATEWAY_LEGACY_BACKUP_DIRS".split())
TAILNET_SERVICE = "local_web_search_tailnet"
TAILNET_LABEL = "com.local.mcp-websearch-tailnet"
SEARCH_ENV = set("MCP_PORT WEBSEARCH_PROVIDER_STACK WEBSEARCH_SEARCH_MODE WEBSEARCH_TOTAL_TIMEOUT WEBSEARCH_BRAVE_TIMEOUT LOCAL_SEARCH_DATA_DIR LOCAL_SEARCH_TELEMETRY_ENABLED DECODO_FALLBACK_ENABLED DECODO_TIMEOUT DECODO_RESPONSE_MAX_BYTES WEBSEARCH_FETCH_OPERATION_TIMEOUT FASTMCP_SHOW_SERVER_BANNER".split())


def remember_settings(env):
    result = {}
    for key in SETTINGS:
        if key not in env:
            continue
        value = env[key]
        if any(c in value for c in "\r\n\0"):
            raise RuntimeError(f"Invalid remembered setting: {key}")
        if key == "MODEL_GATEWAY_LAUNCHD_LABEL" and not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
            raise RuntimeError("Invalid gateway service label")
        if key in {"PI_SHARED_DIRECT_ONLY", "PI_SHARED_DIRECT_ENABLED", "PI_SHARED_ENABLE_GATEWAY", "PI_SHARED_DIRECT_LAUNCHERS", "PI_SHARED_LS99_EXTRAS", "PI_SETUP_NO_SHELL_RC"} and value not in {"0", "1"}:
            raise RuntimeError(f"Invalid boolean setting: {key}")
        if key not in {"MODEL_GATEWAY_LAUNCHD_LABEL", "PI_SETUP_NO_SHELL_RC", "PI_SHARED_DIRECT_ONLY", "PI_SHARED_DIRECT_ENABLED", "PI_SHARED_ENABLE_GATEWAY", "PI_SHARED_DIRECT_LAUNCHERS", "PI_SHARED_LS99_EXTRAS"}:
            if key == "PI_SHARED_CATALOG_PI_AGENT_DIR" and not value:
                result[key] = value
                continue
            path = Path(value).expanduser()
            if not value or not path.is_absolute():
                raise RuntimeError(f"Use an absolute path for remembered setting {key}")
            value = str(path)
        result[key] = value
    return result


def omlx_url():
    path = Path.home() / ".omlx/settings.json"
    document = {}
    if path.exists() or path.is_symlink():
        target = path.resolve(strict=True)
        info = target.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022 or info.st_size > 1048576:
            raise RuntimeError("Unsafe oMLX settings file")
        document = json.loads(target.read_text())
    server = document.get("server", {}) if isinstance(document, dict) else None
    if not isinstance(server, dict):
        raise RuntimeError("Invalid oMLX server settings")
    port = server.get("port", 8000)
    host = server.get("host", "127.0.0.1")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise RuntimeError("Invalid oMLX port")
    if host in ("127.0.0.1", "localhost", "0.0.0.0"):
        host = "127.0.0.1"
    elif host in ("::1", "::"):
        host = "[::1]"
    else:
        raise RuntimeError("Custom oMLX binding needs manual verification; no remote discovery attempted")
    return f"http://{host}:{port}/v1"


def private_plist(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise RuntimeError(f"Unsafe installed service metadata: {path}")
    if info.st_size > 65536:
        raise RuntimeError("Installed service metadata exceeds size limit")
    data = plistlib.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise RuntimeError("Invalid installed service metadata")
    return data


# pi-jobs' install.sh writes exactly these and recovers the last three from its plist.
PI_JOBS_ENV = {"PATH", "PI_JOBS_PORT", "PI_JOBS_STATE_DIR", "PI_JOBS_ALLOWED_HOSTS"}


def identity(data):
    values = {k: data.get(k) for k in ("Label", "WorkingDirectory", "ProgramArguments")}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def service_snapshot(modules, settings, omlx=None):
    home = Path.home()
    agents = home / "Library/LaunchAgents"
    gateway_dir = Path(settings.get("MODEL_GATEWAY_PLIST_DIR", str(agents))).expanduser()
    label = settings.get("MODEL_GATEWAY_LAUNCHD_LABEL", "com.local.model-gateway")
    if not label or any(c in label for c in "/\\\r\n"):
        raise RuntimeError("Invalid gateway service label")
    paths = {"model-gateway": gateway_dir / (label + ".plist"),
             "local_web_search": agents / "com.local.mcp-websearch.plist",
             "pi-jobs": agents / "com.local.pi-jobs.plist"}
    selected = list(modules)
    if omlx == "install":
        paths["omlx"] = agents / "homebrew.mxcl.omlx.plist"
        selected.append("omlx")
    result = {}
    for name in selected:
        path = paths.get(name)
        if path and (path.exists() or path.is_symlink()):
            # Homebrew service plists may be owner-only writable but world readable.
            data = read_service(path, name)
            result[name] = {"path": str(path), "identity": identity(data)}
    if "local_web_search" in modules:
        path = agents / (TAILNET_LABEL + ".plist")
        if path.exists() or path.is_symlink():
            primary = read_service(paths["local_web_search"], "local_web_search")
            ingress = read_service(path, TAILNET_SERVICE)
            tailnet_environment(primary, ingress)
            result[TAILNET_SERVICE] = {"path": str(path), "identity": identity(ingress)}
    return result


def tailnet_path():
    return Path.home() / "Library/LaunchAgents" / (TAILNET_LABEL + ".plist")


def validate_tailnet_settings(host, port):
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if (host and (len(host) > 253 or not re.fullmatch(rf"{label}\.{label}\.ts\.net", host))
            or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535):
        raise RuntimeError("Invalid tailnet ingress hostname/port")


def tailnet_environment(primary, ingress):
    """Validate the optional ingress belongs to this exact broker installation."""
    args = primary.get("ProgramArguments")
    if (not isinstance(args, list) or not args
            or ingress.get("Label") != TAILNET_LABEL
            or ingress.get("WorkingDirectory") != primary.get("WorkingDirectory")
            or ingress.get("ProgramArguments") != [*args, "--tailnet"]):
        raise RuntimeError("Tailnet ingress ownership does not match the local search broker")
    env = ingress.get("EnvironmentVariables", {})
    if (not isinstance(env, dict)
            or any(not isinstance(k, str) or not isinstance(v, str) for k, v in env.items())
            or set(env) - (SEARCH_ENV | {"MCP_TAILNET_HOST"})):
        raise RuntimeError("Unsupported tailnet ingress environment")
    host, port = env.get("MCP_TAILNET_HOST", ""), env.get("MCP_PORT", "")
    validate_tailnet_settings(host, port)
    if not host:
        raise RuntimeError("Tailnet ingress hostname is missing")
    local_env = primary.get("EnvironmentVariables", {})
    if (int(port) == int(local_env.get("MCP_PORT", "8889"))
            or {k: v for k, v in env.items() if k not in {"MCP_PORT", "MCP_TAILNET_HOST"}}
            != {k: v for k, v in local_env.items() if k != "MCP_PORT"}):
        raise RuntimeError("Tailnet ingress settings do not match the local search broker")
    return {"MCP_TAILNET_HOST": host, "MCP_TAILNET_PORT": port}


def check_tailnet_ownership(data):
    """Never silently adopt or forget an independently configured ingress."""
    if "local_web_search" not in data["modules"]:
        return None
    saved = data.get("services", {}).get(TAILNET_SERVICE)
    path = tailnet_path()
    if saved is None:
        if path.exists() or path.is_symlink():
            raise RuntimeError("Unrecorded tailnet ingress; disable it with the search operator, then re-enable through approved pi-shared setup")
        return None
    if not isinstance(saved, dict) or saved.get("path") != str(path):
        raise RuntimeError("Invalid saved tailnet ingress path")
    if path.exists() or path.is_symlink():
        ingress = read_service(path, TAILNET_SERVICE)
        if identity(ingress) != saved.get("identity"):
            raise RuntimeError("Tailnet ingress service ownership changed; refusing automatic adoption")
    return saved


def read_service(path, name):
    if name != "omlx":
        return private_plist(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o022 or info.st_size > 65536:
        raise RuntimeError("Unsafe oMLX service metadata")
    data = plistlib.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise RuntimeError("Invalid oMLX service metadata")
    return data


def service_environment(data):
    """Recover current component settings, not stale copies or secrets in receipts."""
    # Absence of recorded ingress means disabled, never 'inherit install.env'.
    result = {"MCP_TAILNET_HOST": ""} if "local_web_search" in data["modules"] else {}
    names = [m for m in data["modules"] if m != "pi-shared"]
    if data.get("omlx") == "install":
        names.append("omlx")
    for name in names:
        saved = data.get("services", {}).get(name)
        if not isinstance(saved, dict) or not isinstance(saved.get("path"), str):
            raise RuntimeError(f"No saved ownership for {name}; rerun setup to establish it")
        current = read_service(Path(saved["path"]), name)
        if identity(current) != saved.get("identity"):
            raise RuntimeError(f"{name} service ownership changed; refusing automatic adoption")
        env = current.get("EnvironmentVariables", {})
        if not isinstance(env, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in env.items()):
            raise RuntimeError(f"Invalid {name} service environment")
        if name == "pi-jobs" and (set(env) - PI_JOBS_ENV or env.get("PI_JOBS_PORT", "8790") != "8790"):
            # Its installer rewrites only these settings; never drop others silently.
            raise RuntimeError("pi-jobs has unsupported custom environment entries or port; refusing to discard them")
        if name in {"model-gateway", "local_web_search"}:
            allowed = GATEWAY_ENV if name == "model-gateway" else SEARCH_ENV
            if set(env) - allowed:
                raise RuntimeError(f"{name} has unsupported custom environment entries; refusing to discard them")
            result.update(env)
            log = current.get("StandardOutPath")
            if not isinstance(log, str) or not Path(log).is_absolute() or current.get("StandardErrorPath") != log:
                raise RuntimeError(f"Invalid {name} log path")
            if name == "model-gateway":
                result["MODEL_GATEWAY_LOG_FILE"] = log
            else:
                result["LOCAL_SEARCH_LOG_DIR"] = str(Path(log).parent)
        # oMLX remains managed through Homebrew; its environment is not copied here.
    saved = check_tailnet_ownership(data)
    if saved:
        primary = read_service(Path(data["services"]["local_web_search"]["path"]), "local_web_search")
        ingress = read_service(Path(saved["path"]), TAILNET_SERVICE)
        result.update(tailnet_environment(primary, ingress))
    return result


def omlx_version():
    # The active opt link, not every retained keg reported by brew list.
    prefix = subprocess.check_output(["brew", "--prefix", "jundot/omlx/omlx"], text=True, timeout=15).strip()
    return Path(prefix).resolve(strict=True).name


def node_failure():
    """None when `node` starts, else its first error line (such as a dyld library mismatch)."""
    try:
        result = subprocess.run(["node", "-e", ""], capture_output=True, text=True, errors="replace", timeout=30)
    except FileNotFoundError:
        return "node is not on PATH"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return type(exc).__name__
    if result.returncode == 0:
        return None
    return next((line.strip() for line in result.stderr.splitlines() if line.strip()),
                f"exit status {result.returncode}")[:300]


def repair_node(run):
    """Homebrew can upgrade a shared library (simdjson, icu4c, ...) before the Node
    keg rebuilt against it, leaving node unable to start. Upgrade that keg once."""
    failure = node_failure()
    if failure is None:
        return None
    if not any(sign in failure for sign in ("dyld", "Library not loaded", "Symbol not found")):
        # A timeout or bad NODE_OPTIONS is not fixed by moving Node to a newer release.
        raise RuntimeError(f"Node fails to start ({failure}); fix that, then retry the update")
    path = shutil.which("node")
    parts = Path(path).resolve().parts if path else ()
    if "Cellar" not in parts[:-3]:
        raise RuntimeError(f"Node fails to start ({failure}) and is not Homebrew-managed; reinstall it, then retry")
    formula = parts[parts.index("Cellar") + 1]
    run(["brew", "upgrade", formula])
    if node_failure() is not None:
        raise RuntimeError(f"Node ({formula}) still fails to start after brew upgrade {formula}: {failure}. "
                           f"A rebuilt bottle may not be published yet: retry later, or run "
                           f"brew reinstall --build-from-source {formula}")
    return formula


def runtime_versions():
    versions = {name: subprocess.check_output([name, "--version"], text=True, timeout=10).strip()
                for name in ("node", "python3", "uv")}
    root = Path(__file__).resolve().parents[1]
    if (root / "homebrew.json").is_file():
        # Verify the owned runtime, never a personal pi wrapper on PATH.
        expected = json.loads((root / "runtime/package.json").read_text())["dependencies"]["@earendil-works/pi-coding-agent"]
        actual = subprocess.check_output([str(root.parent / "bin/pi-upstream"), "--version"],
                                         text=True, timeout=10).strip()
        if actual != expected:
            raise RuntimeError(f"Packaged Pi version does not match {expected}; run brew reinstall pi-shared")
        versions["pi"] = actual
    return versions


def revisions(root, modules):
    return {m: subprocess.check_output(["git", "-C", str(root / m), "rev-parse", "HEAD"], text=True).strip()
            for m in modules if (root / m / ".git").exists()}
