"""Installer journeys in disposable homes; no real installs, probes or services."""
import json
import os
from pathlib import Path
import sys

import pytest

from test_cli import cli, isolated, options
from test_update import saved


update_freeflow = cli.freeflow_setup.update_freeflow


@pytest.fixture(autouse=True)
def mac(monkeypatch, isolated):
    monkeypatch.setattr(cli.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(cli.platform, "mac_ver", lambda: ("15.0", (), ""))
    monkeypatch.setattr(cli.freeflow_setup, "app_info", lambda *a, **kw: {
        "present": False, "version": None, "build": None, "legacy": False, "cliPresent": False,
        "bundleId": None, "cliPath": "/fake/freeflow"})
    monkeypatch.setattr(cli.freeflow_setup, "fetch_manifest", lambda: pytest.fail("unexpected download"))
    monkeypatch.setattr(cli.freeflow_setup, "probe_status", lambda *_: pytest.fail("unexpected desktop probe"))
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("PI_SHARED_NO_SUGGESTIONS", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)


def main(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["pi-shared", *args])
    return cli.main()


def inventory(data=None, **kw):
    return {entry["id"]: entry for entry in cli.features.inventory(data, **kw)}


def select(monkeypatch, *answers):
    prompts = []
    replies = iter(answers)

    def choose(title, choices, **kw):
        prompts.append((title, choices, kw))
        key = next(replies)
        assert key is None or key in choices, (title, key, choices)
        return key

    monkeypatch.setattr(cli.setup_menu, "select", choose)
    return prompts


def test_empty_home_read_only(monkeypatch, isolated, capsys):
    home, calls = isolated
    assert main(monkeypatch, "features", "--json") == 0
    result = json.loads(capsys.readouterr().out)
    assert result["schemaVersion"] == 1 and not any(row["isNew"] for row in result["features"])
    assert [r["id"] for r in result["features"]] == list(cli.features.BY_ID)
    assert str(home) not in str(result)
    assert not calls and not list(home.iterdir())


def test_catalog_is_profile_specific_redacted_and_offline(saved, monkeypatch, capsys):
    home, calls, data = saved
    profile = home / "different"
    profile.mkdir()
    (profile / "mcp.json").write_text(json.dumps({"mcpServers": {"freeflow": {"enabled": False},
                                            "private": {"command": "not-part-of-inventory"}}}))
    before = cli.state_path().read_bytes()
    assert inventory(data)["freeflow"]["isNew"]
    assert main(monkeypatch, "features", "--json", "--agent-dir", str(profile)) == 0
    result = capsys.readouterr().out
    assert str(home) not in result and "not-part-of-inventory" not in result
    row = json.loads(result)["features"][0]
    assert row["status"] == "Disabled" and row["isNew"] is False
    assert not calls and cli.state_path().read_bytes() == before
    assert not (cli.state_path().parent / "update.lock").exists()


def test_incompatible_and_conflicting_features(saved, monkeypatch):
    _, _, data = saved
    data["model_access"] = ["existing-gateway"]
    assert inventory(data)["omlx"]["status"] == "Requires local gateway"
    agent = Path(data["agent_dir"])
    agent.mkdir()
    (agent / "mcp.json").write_text('{"mcpServers":{"freeflow":{},"peekaboo":{}}}')
    assert inventory(data)["freeflow"]["status"] == "Conflict"
    assert not inventory(data)["freeflow"]["isNew"]
    (agent / "mcp.json").write_text('bad')
    assert inventory(data)["freeflow"]["status"] == "Needs attention"
    (agent / "mcp.json").unlink()
    monkeypatch.setattr(cli.platform, "machine", lambda: "x86_64")
    assert "freeflow" not in inventory(data) and "peekaboo" not in inventory(data)
    monkeypatch.setattr(cli.platform, "system", lambda: "Linux")
    assert "freeflow" not in inventory(data)


@pytest.mark.parametrize("selection", [{"kind": "skip"}, {"kind": "existing"}, {"kind": "managed"}])
def test_explicit_selection_never_suggested(saved, selection):
    data = saved[2]
    data["freeflow"] = selection
    assert not inventory(data)["freeflow"]["isNew"]


def test_home_features_and_escape_never_reconfigure(saved, monkeypatch):
    before = cli.state_path().read_bytes()
    prompts = select(monkeypatch, "features", "freeflow", None, None, "connections", None, "exit")
    assert main(monkeypatch) == 0
    assert "1 new" in prompts[0][1]["features"]
    assert "New" in prompts[1][1]["freeflow"]
    assert "apply" in prompts[2][1]
    assert set(prompts[5][1]) == {"models", "model-gateway", "omlx"}
    select(monkeypatch, None)
    assert main(monkeypatch, "setup") == 0
    assert cli.state_path().read_bytes() == before and not saved[1]


def test_default_install_only_asks_for_selected_features(isolated, monkeypatch):
    home, calls = isolated
    reviews = []
    monkeypatch.setattr(cli.setup_menu, "choose", lambda *_: pytest.fail("unrequested questionnaire"))
    monkeypatch.setattr(cli.setup_menu, "confirm", lambda plan: reviews.append(plan) or False)

    def defaults(title, choices, *, selected):
        assert set(selected) == {"freeflow", "models"}
        return selected

    monkeypatch.setattr(cli.setup_menu, "choose_many", defaults)
    assert main(monkeypatch, "setup") == 0
    assert "Accessibility" in reviews[0] and "Screen Recording" in reviews[0] and "Input Monitoring" in reviews[0]
    assert "Native providers" in reviews[0] and "Command:" not in reviews[0]
    assert not calls and not list(home.iterdir())


def test_reviewed_opt_out_survives_unrelated_repair(isolated, monkeypatch):
    monkeypatch.setattr(cli.setup_menu, "choose_many", lambda *a, **kw: [])
    monkeypatch.setattr(cli.setup_menu, "confirm", lambda plan: True)
    assert main(monkeypatch, "setup") == 0
    data = cli.read_state()
    assert data["mode"] == "later" and data["freeflow"]["kind"] == "skip"
    assert data["feature_preferences"] == {"freeflow": 0}
    assert cli.setup(options(mode=None)) == 0
    assert cli.read_state()["feature_preferences"] == data["feature_preferences"]


def test_feature_specific_configuration_preserves_old_receipt_and_dismissal(saved, monkeypatch):
    data = saved[2]
    data.update(mode="later", feature_preferences={"freeflow": 0}, bootstrap_launchers=False)
    monkeypatch.setenv("PI_SHARED_AGENT_DIR", "/wrong/profile")
    monkeypatch.setenv("PI_SETUP_CODE_ROOT", "/wrong/root")
    monkeypatch.setenv("PI_SHARED_LAUNCHERS_OUT", "/wrong/launcher")
    monkeypatch.setenv("MCP_TAILNET_HOST", "wrong")
    cli.write_state(data)
    select(monkeypatch, "setup")
    prompts = []
    monkeypatch.setattr(cli.setup_menu, "choose", lambda title, _: prompts.append(title) or "own")
    monkeypatch.setattr(cli.setup_menu, "confirm", lambda plan: True)
    monkeypatch.setattr(cli.freeflow_setup, "apply_setup", lambda *_: pytest.fail("unrelated desktop reconfiguration"))
    assert main(monkeypatch, "features", "search") == 0
    result = cli.read_state()
    assert result["search"]["kind"] == "own" and result["feature_preferences"] == {"freeflow": 0}
    assert result["agent_dir"] == data["agent_dir"] and result["code_root"] == data["code_root"]
    assert not result["bootstrap_launchers"] and result["launchers_file"] == data["launchers_file"]
    assert saved[1][0][1]["env"]["MCP_TAILNET_HOST"] == ""
    assert len(prompts) == 1 and "Web search" in prompts[0]


def test_update_snooze_then_dismiss_after_reexec(saved, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    now = [1_800_000_000]
    monkeypatch.setattr(cli.features.time, "time", lambda: now[0])
    prompts = select(monkeypatch, "later", "dismiss")
    with cli.update_lock() as lock:
        monkeypatch.setenv("PI_SHARED_UPDATE_LOCK_FD", str(os.dup(lock)))
        # A duplicated lock from the parent is deliberately still held here.
        # Test the real release/reacquire path by closing the parent first.
    assert main(monkeypatch, "update", "--modules-only") == 0
    out = capsys.readouterr().out
    assert "Update complete" in out and "Update plan" not in out and "Modules\n" not in out
    assert "<" not in out and len(out.splitlines()) <= 6
    assert not inventory(cli.read_state())["freeflow"]["isNew"], out
    assert main(monkeypatch, "update", "--modules-only") == 0 and len(prompts) == 1
    now[0] += 7 * 86400
    assert main(monkeypatch, "update", "--modules-only") == 0 and len(prompts) == 2
    now[0] += 400 * 86400
    assert main(monkeypatch, "update", "--modules-only") == 0 and len(prompts) == 2
    assert cli.read_state()["feature_preferences"] == {"freeflow": 0}
    assert "apply" in cli.feature_menu.actions(inventory(cli.read_state())["freeflow"], cli.read_state())


@pytest.mark.parametrize("mode", ["plan", "CI", "stdout", "stdin", "dumb", "flag", "env", "failed"])
def test_no_offers_on_unattended_preview_or_failure(mode, saved, monkeypatch):
    monkeypatch.setattr(cli.feature_menu, "offer", lambda *_: pytest.fail("unexpected suggestion"))
    args = ["update", "--modules-only"]
    if mode == "plan":
        args.append("--plan")
    elif mode in {"stdout", "stdin"}:
        monkeypatch.setattr(getattr(sys, mode), "isatty", lambda: False)
    elif mode == "flag":
        args.append("--no-suggestions")
    elif mode == "dumb":
        monkeypatch.setenv("TERM", "dumb")
    elif mode == "failed":
        def fail(*a, **kw):
            raise RuntimeError("simulated installer failure")
        monkeypatch.setattr(cli, "run", fail)
    else:
        monkeypatch.setenv("CI" if mode == "CI" else "PI_SHARED_NO_SUGGESTIONS", "1")
    assert main(monkeypatch, *args) == (1 if mode == "failed" else 0)
    assert "feature_preferences" not in cli.read_state(allow_incomplete=True)


def test_update_cancel_and_stale_decision(saved, monkeypatch):
    select(monkeypatch, None)
    assert main(monkeypatch, "update", "--modules-only") == 0
    assert "feature_preferences" not in cli.read_state()
    with pytest.raises(RuntimeError, match="changed"):
        cli.features.remember(saved[2], "freeflow", "dismiss", cli.read_state, cli.write_state, cli.update_lock)
    assert cli.read_state()["status"] == "module-checks-passed"


def test_freeflow_install_is_focused_and_plan_bound(saved, monkeypatch):
    home, calls, data = saved
    agent = Path(data["agent_dir"])
    agent.mkdir()
    mcp = agent / "mcp.json"
    mcp.write_text('{"mcpServers":{"peekaboo":{"enabled":true},"other":{"enabled":true}}}')
    before = mcp.read_bytes()
    select(monkeypatch, "apply")
    reviews = []
    monkeypatch.setattr(cli.setup_menu, "confirm", lambda plan: reviews.append(plan) or False)
    assert main(monkeypatch, "features", "freeflow") == 0
    assert "peekaboo" in reviews[0] and "Input Monitoring" in reviews[0] and str(agent) in reviews[0]
    assert mcp.read_bytes() == before and not calls
    monkeypatch.setattr(cli.setup_menu, "confirm", lambda plan: True)
    monkeypatch.setattr(cli.freeflow_setup, "fetch_manifest", lambda: {})
    installs = []
    monkeypatch.setattr(cli.freeflow_setup, "install_or_upgrade_app", lambda *a, **k: installs.append(a) or {"version": "1.0.0"})
    select(monkeypatch, "apply")
    assert main(monkeypatch, "update", "--modules-only") == 0
    servers = json.loads(mcp.read_text())["mcpServers"]
    assert servers["freeflow"]["enabled"] and not servers["peekaboo"]["enabled"] and servers["other"]["enabled"]
    assert len(installs) == len(calls) == 1 and "--update-changed" in calls[0][0]
    assert cli.read_state()["modules"] == data["modules"] and not inventory(cli.read_state())["freeflow"]["isNew"]


def test_stale_freeflow_plan_aborts_before_download(saved, monkeypatch):
    agent = Path(saved[2]["agent_dir"])
    agent.mkdir()
    select(monkeypatch, "apply")

    def switch(plan):
        (agent / "mcp.json").write_text('{"mcpServers":{"peekaboo":{"enabled":true}}}')
        return True

    monkeypatch.setattr(cli.setup_menu, "confirm", switch)
    assert main(monkeypatch, "features", "freeflow") == 1
    assert cli.freeflow_setup.has_active_peekaboo(agent)


def test_no_default_install_during_unrelated_legacy_setup(saved):
    data = saved[2]
    selection = cli.freeflow_setup.collect(None, False, data, Path(data["agent_dir"]))
    assert selection["kind"] == "skip"
    assert inventory({**data, "freeflow": selection})["freeflow"]["isNew"]


def test_released_app_is_not_re_adopted(saved, monkeypatch):
    monkeypatch.setattr(cli.freeflow_setup, "ownership", lambda *a: "independent")
    update_freeflow({"freeflow": {"kind": "managed"}}, app_path=saved[0] / "Freeflow.app")


@pytest.mark.parametrize("args", [("features", "search"), ("setup",), ()])
def test_repair_routes_preserve_incomplete_update(saved, monkeypatch, args):
    data = dict(saved[2], status="incomplete", phase="package", operation="update")
    cli.write_state(data)
    prompts = select(monkeypatch, "exit")
    assert main(monkeypatch, *args) == 0
    assert set(prompts[0][1]) == {"update", "exit"}
    assert not saved[1] and cli.read_state(allow_incomplete=True) == data


def test_optional_failure_is_not_update_failure(saved, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    select(monkeypatch, "apply")
    monkeypatch.setattr(cli.feature_menu, "desktop_action", lambda *a: 1)
    assert main(monkeypatch, "update", "--modules-only") == 0
    assert "optional Freeflow setup failed" in capsys.readouterr().out
    assert cli.read_state()["status"] == "module-checks-passed"


@pytest.mark.parametrize("args", [("setup",), ("setup", "--with", "existing-gateway"), ("setup", "--no-freeflow")])
def test_no_plain_input_for_ci_or_redirection(isolated, monkeypatch, args):
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("unexpected prompt"))
    monkeypatch.setenv("CI", "1")
    assert main(monkeypatch, *args) == 1
    monkeypatch.delenv("CI")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert main(monkeypatch, *args) == 1
    assert not list(isolated[0].iterdir())


def test_no_implicit_gateway_takeover(saved, monkeypatch):
    path = saved[0] / "Library/LaunchAgents/com.local.model-gateway.plist"
    path.parent.mkdir(parents=True)
    path.touch()
    rows = inventory(saved[2])
    assert rows["model-gateway"]["status"] == "Independent"
    assert rows["omlx"]["status"] == "Requires local gateway"
    prompts = select(monkeypatch, None)
    assert main(monkeypatch, "features", "omlx") == 0
    assert "setup" not in prompts[0][1] and not saved[1]


def test_disabled_without_receipt_is_not_implicitly_enabled(isolated):
    agent = isolated[0] / "agent"
    agent.mkdir()
    (agent / "mcp.json").write_text('{"mcpServers":{"freeflow":{"enabled":false}}}')
    assert cli.freeflow_setup.collect(None, False, None, agent)["kind"] == "skip"


def test_custom_mcp_settings_survive_switch_and_stale_approval(isolated, monkeypatch):
    ff = cli.freeflow_setup
    agent = isolated[0] / "agent"
    agent.mkdir()
    config = agent / "mcp.json"
    entry = {**ff.mcp_entry(), "timeout": 123, "enabled": False, "custom": "retained"}
    config.write_text(json.dumps({"mcpServers": {"freeflow": entry}}))
    plan = cli.feature_menu._plan(ff.main, ["--agent-dir", str(agent)], cli.update_lock)
    entry["timeout"] = 456
    config.write_text(json.dumps({"mcpServers": {"freeflow": entry}}))
    for action in ("apply", "adopt", "release"):
        assert ff.main([action, "--agent-dir", str(agent), "--expected-plan", plan["planId"], "--yes"], cli.update_lock) == 1
    ff.configure_mcp(agent)
    assert json.loads(config.read_text())["mcpServers"]["freeflow"] == {**entry, "enabled": True}
    config.write_text('{"mcpServers":{"freeflow":{"command":"custom"}}}')
    with pytest.raises(ff.SetupError, match="Custom Freeflow"):
        ff.configure_mcp(agent)


@pytest.mark.parametrize("bad", [[], {"freeflow": -1}, {"freeflow": True}, {"freeflow": "never"}])
def test_invalid_preference_is_rejected(saved, bad):
    cli.write_state({**saved[2], "feature_preferences": bad})
    with pytest.raises(RuntimeError, match="feature preferences"):
        cli.read_state()
