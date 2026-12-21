"""Keyboard flows. All mutations go through the same validated CLI backends."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path

import features
import freeflow_setup as desktop
import model_access
import peekaboo_setup
import setup_menu as menu


PERMISSIONS = "Requires Accessibility, Screen Recording and Input Monitoring in macOS."


def checklist(args):
    """Select once, then collect only the requested connection details."""
    agent = Path(os.environ.get("PI_SHARED_AGENT_DIR", Path.home() / ".pi/agent")).expanduser().resolve()
    rows = features.inventory(agent=agent)
    statuses = {r["id"]: r["status"] for r in rows}
    choices = {r["id"]: f"{r['label']:<20}  {r['description']}" for r in rows
               if r["id"] != "peekaboo" and r["status"] not in ("Conflict", "Needs attention", "Requires local gateway")}
    defaults = [key for key in choices if features.BY_ID[key].default]
    if "freeflow" in defaults and (statuses.get("peekaboo") == "Enabled" or statuses["freeflow"] == "Disabled"):
        defaults.remove("freeflow")
    selected = menu.choose_many("Set up Pi Shared   /   Pi is included", choices, selected=defaults)
    args.no_freeflow = "freeflow" not in selected
    if not args.no_freeflow:
        args.freeflow = "enable"
    args.mode = "direct" if "models" in selected else "later"
    return set(selected)


def prepare(args, previous):
    target = args.feature
    selected = checklist(args) if target == "fresh" else {target}
    saved = model_access.saved(previous)
    if "omlx" in selected:
        if "existing-gateway" in saved or features.independent_gateway(previous):
            raise RuntimeError("oMLX needs a setup-managed local gateway. Your existing gateway was not changed.")
        args.access.append("omlx")
        if previous and previous.get("omlx") == "guide":
            args.omlx = menu.choose("Local models (oMLX)", {
                "existing": "Connect to an existing local server", "install": "Install oMLX with Homebrew"})
    elif "model-gateway" in selected:
        if "existing-gateway" in saved:
            args.gateway_url = input("Gateway base URL (HTTPS, no credentials): ").strip()
            args.gateway_key_file = input("Absolute path to private gateway key file (not the key): ").strip()
            if not args.gateway_url or not args.gateway_key_file or "cancel" in (args.gateway_url, args.gateway_key_file):
                raise KeyboardInterrupt
        elif features.independent_gateway(previous):
            args.access.append("existing-gateway")
        elif "model-gateway" not in saved:
            args.access.append(menu.choose("Model Gateway", {
                "existing-gateway": "Connect to an existing gateway", "model-gateway": "Install a local gateway"}))
    if target == "models":
        args.access.append("direct")
    args.recovery = (previous or {}).get("recovery") or "skip"
    return selected


def review(args, modules, agent, gateway, previous):
    """Short approval; never hide permission, endpoint or service changes."""
    names = {"pi-shared": "Pi Shared", "model-gateway": "Model Gateway", "pi-jobs": "Scheduled jobs",
             "local_web_search": "Web search"}
    print("Set up " + ", ".join(names[m] for m in modules))
    print(f"Profile: {agent}")
    if "direct" in args.model_access:
        print("Native providers: sign in separately in Pi.")
    if args.freeflow_selection["kind"] != "skip" and not previous:
        print("Freeflow: " + ("connect the existing app; keep its updater." if args.freeflow_selection["kind"] == "existing"
                              else "install or connect the app; update it with Pi Shared."))
        print(PERMISSIONS)
        if desktop.has_active_peekaboo(agent):
            print("Switch from Peekaboo. Both apps are kept.")
    if gateway:
        print(f"Gateway: {gateway['url']} (read model catalog using {gateway['key_file']}).")
        if gateway["allow_private_http"]:
            print("Warning: HTTP sends the key without TLS.")
    if args.with_omnigent:
        print("Check Omnigent compatibility (no install).")
    if args.omlx:
        print("oMLX: " + {"guide": "guidance only", "install": "Homebrew service", "existing": args.omlx_url}.get(args.omlx, ""))
    print("Install dependencies, configure Pi and check modules. No model downloads.")
    if len(modules) > 1:
        print("Selected services may start or restart.")
    print("Back up and remove recognized legacy shell hooks, if present.")


def home(data, rows, version):
    if not data:
        return menu.select(f"Pi Shared   {version}", {"setup": "Set up Pi Shared", "plan": "Preview defaults",
                                                     "advanced": "Advanced", "exit": "Exit"})
    if data["status"] == "incomplete":
        key = "update" if data.get("operation") == "update" else "repair"
        return menu.select("Pi Shared   /   Incomplete installation", {key: "Resume " + ("update" if key == "update" else "setup"),
                                                                    "exit": "Exit"})
    count = sum(r["isNew"] for r in rows)
    return menu.select(f"Pi Shared   {version}", {
        "update": "Update", "features": "Manage features" + (f"   ({count} new)" if count else ""),
        "connections": "Model connections", "status": "Check installation", "advanced": "Advanced", "exit": "Exit"})


def select_feature(rows, models=False):
    choices = {}
    for row in rows:
        key = row["id"]
        if not models or key in ("models", "model-gateway", "omlx"):
            choices[key] = f"{row['label']:<20}  " + ("New / " if row["isNew"] else "") + row["status"]
    return menu.select("Model connections" if models else "Manage features", choices)


def actions(row, data):
    key, status = row["id"], row["status"]
    options = {}
    if key == "freeflow":
        if status == "Enabled":
            options.update(check="Check permissions", disable="Disable Freeflow in Pi")
        elif status == "Disabled" or status == "Conflict":
            options["apply"] = "Enable Freeflow"
        elif status != "Needs attention":
            options["apply"] = "Connect Freeflow" if status == "Installed" else "Install Freeflow"
        if desktop.ownership() == "managed":
            options["release"] = "Use Freeflow's own updater"
        elif desktop.ownership() == "independent":
            options["adopt"] = "Manage updates with Pi Shared and enable Freeflow"
        if status == "Needs attention":
            options["check"] = "Check Freeflow"
    elif key == "peekaboo":
        if status == "Enabled":
            options.update(check="Check permissions", disable="Disable Peekaboo in Pi")
        elif status in ("Disabled", "Conflict"):
            options["enable"] = "Switch to Peekaboo"
        else:
            options["apply"] = "Set up Peekaboo CLI"
    elif not data:
        options["setup"] = "Set up Pi Shared first"
    elif key == "model-gateway" and status == "Independent":
        options["setup"] = "Connect to this or another existing gateway"
    elif status == "Requires local gateway":
        options["connections"] = "View model connections"
    else:
        if key == "models" and status == "Configured":
            options["login"] = "How to sign in and select a model"
        elif not (key in ("pi-jobs", "model-gateway", "omlx") and status in ("Local", "Managed")):
            options["setup"] = "Configure " + row["label"]
        if key == "search" and status in ("Local", "Remote", "Installed"):
            options["own"] = "Disable Pi search tools (keep services)"
        if status != "Available":
            options["status"] = "Check installation"
    if row["isNew"]:
        options["dismiss"] = "Don't suggest again"
    return options


def offer(row):
    details = row["description"]
    if row["id"] == "freeflow":
        details += "\n" + PERMISSIONS
    label = "Connect " if row["status"] == "Installed" else "Install "
    return menu.select("Update complete   /   New for your Mac", {
        "apply": label + row["label"], "later": "Remind me in a week", "dismiss": "Don't suggest again"}, details=details)


def _plan(backend, flags, lock):
    output = StringIO()
    with redirect_stdout(output):
        code = backend(["plan", "--json", *flags], lock)
    result = json.loads(output.getvalue())
    if code or not result["ok"]:
        raise RuntimeError(" ".join(result["errors"]) or result["summary"])
    return result


def desktop_action(key, action, agent, lock):
    flags = ["--agent-dir", str(agent)]
    backend = desktop.main if key == "freeflow" else peekaboo_setup.main
    if action == "check":
        return backend(["check", *flags], lock)
    if action in ("enable", "disable"):
        target = key if action == "enable" else "none"
        message = ("Enable Peekaboo and disable Freeflow in Pi." if action == "enable" else
                   "Disable desktop control in Pi. Keep the apps and updater settings.")
        if menu.confirm(f"{message}\nProfile: {agent}"):
            return desktop.desktop_main(["use", target, *flags], lock)
        return 0
    if action in ("adopt", "release"):
        message = ("Enable Freeflow instead of Peekaboo and let Pi Shared manage its updates.\n" + PERMISSIONS
                   if action == "adopt" else "Keep Freeflow installed and return updates to its own updater.")
        plan = _plan(backend, flags, lock)
        if action == "adopt":
            message += "\n" + "\n".join(plan["actions"])
        if not menu.confirm(f"{message}\nProfile: {agent}"):
            return 0
        return backend([action, "--yes", "--expected-plan", plan["planId"], *flags], lock)
    if action != "apply":
        raise ValueError("Unknown desktop action")
    if key == "peekaboo":
        if desktop.active_controller(agent) != "none":
            raise RuntimeError("Disable the current controller in Manage features before setting up Peekaboo.")
        flags.extend(["--backend", "native", "--mode", "direct"])
        if not peekaboo_setup.discover():
            flags.append("--install")
    plan = _plan(backend, flags, lock)
    details = [PERMISSIONS if key == "freeflow" else "Direct mode: the Pi host needs screen and accessibility access.",
               *plan["actions"], *plan["warnings"]]
    if not menu.confirm("\n".join(details)):
        print("Cancelled; no changes made.")
        return 0
    print(f"Setting up {features.BY_ID[key].label}...", flush=True)
    return backend(["apply", "--yes", "--expected-plan", plan["planId"], *flags], lock)
