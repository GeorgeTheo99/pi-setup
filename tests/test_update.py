"""Updates use saved choices and owned services; all provisioning is stubbed."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys

import pytest
from test_cli import cli, isolated, _pi_jobs_plist

VERSIONS = {"node": "v25", "python3": "Python 3.12", "uv": "uv 0.11"}


@pytest.fixture
def saved(isolated, monkeypatch):
    home, calls = isolated
    data = {"version": 2, "status": "module-checks-passed", "operation": "setup",
            "modules": ["pi-shared"], "code_root": str(home / "modules"),
            "agent_dir": str(home / "agent"), "settings": {"PI_SETUP_NO_SHELL_RC": "1"},
            "launchers_file": str(home / "custom/launchers.zsh"), "bootstrap_launchers": True,
            "omlx": None, "runtime_versions": VERSIONS,
            "revisions": {"pi-shared": "a" * 40}, "services": {}}
    cli.write_state(data)
    monkeypatch.setattr(cli.update_support, "runtime_versions", lambda: VERSIONS)
    monkeypatch.setattr(cli.update_support, "revisions", lambda root, modules: {m: "b" * 40 for m in modules})
    return home, calls, data


def args(**kw):
    return argparse.Namespace(**({"plan": False, "modules_only": True} | kw))


def service(saved, name="model-gateway", env=None):
    home, _, data = saved
    path = home / "Library/LaunchAgents/com.local.model-gateway.plist"
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"Label": "com.local.model-gateway", "WorkingDirectory": data["code_root"] + "/model-gateway",
                "ProgramArguments": ["/owned/python", "main.py"], "EnvironmentVariables": env or {},
                "StandardOutPath": str(home / "private/custom.log"), "StandardErrorPath": str(home / "private/custom.log")}
    path.write_bytes(plistlib.dumps(document)); path.chmod(0o600)
    data["modules"].append(name)
    data["revisions"][name] = "a" * 40
    data["services"][name] = {"path": str(path), "identity": cli.update_support.identity(document)}
    cli.write_state(data)
    return path, document


def test_plan_is_read_only(saved):
    before = cli.state_path().read_bytes()
    assert cli.update(args(plan=True)) == 0
    assert not saved[1]
    assert cli.state_path().read_bytes() == before
    assert not (cli.state_path().parent / "update.lock").exists()


def test_legacy_receipt_requires_one_time_capture(saved):
    saved[2]["version"] = 1
    cli.write_state(saved[2])
    with pytest.raises(RuntimeError, match="older receipt"):
        cli.update(args())
    assert not saved[1]


def test_update_uses_saved_selection_and_paths_not_calling_environment(saved, monkeypatch):
    monkeypatch.setenv("PI_SETUP_CODE_ROOT", "/unselected")
    monkeypatch.setenv("PI_SHARED_AGENT_DIR", "/wrong")
    monkeypatch.setenv("PI_SHARED_DIRECT_LAUNCHERS", "1")
    monkeypatch.setenv("MODEL_GATEWAY_FORCE", "1")
    assert cli.update(args()) == 0
    command, options = saved[1][0]
    assert command[-3:] == ["--update-changed", "--only", "pi-shared"]
    env = options["env"]
    assert env["PI_SETUP_CODE_ROOT"] == saved[2]["code_root"]
    assert env["PI_SHARED_AGENT_DIR"] == saved[2]["agent_dir"]
    assert env["PI_SHARED_LAUNCHERS_OUT"] == saved[2]["launchers_file"]
    assert env["PI_SETUP_NO_SHELL_RC"] == "1"
    assert "PI_SHARED_DIRECT_LAUNCHERS" not in env and "MODEL_GATEWAY_FORCE" not in env
    assert json.loads(env["PI_SETUP_INSTALLED_REVISIONS"])["pi-shared"] == "a" * 40
    assert cli.read_state()["revisions"]["pi-shared"] == "b" * 40


@pytest.mark.parametrize("plan", [True, False])
def test_unmanaged_server_is_advisory_even_offline(saved, monkeypatch, capsys, plan):
    home, calls, data = saved
    directory = home / "independent"
    directory.mkdir()
    (directory / "package.json").write_text('{"name":"pi-jobs","version":"0.24.0"}')
    path = _pi_jobs_plist(home, str(directory))
    before = path.read_bytes()
    monkeypatch.setattr(cli.pi_jobs_setup, "_running", lambda _: "0.24.0")
    def offline(root):
        raise OSError("private diagnostic")
    monkeypatch.setattr(cli.pi_jobs_setup, "_latest", offline)
    monkeypatch.setenv("PI_SETUP_PI_JOBS_ADOPT", str(directory))
    assert cli.update(args(plan=plan)) == 0
    out = capsys.readouterr().out
    assert "independently installed" in out and "0.24.0" in out and "private diagnostic" not in out
    if plan:
        assert "--pi-jobs-adopt --plan" in out and "Latest compatible stable: unavailable" in out
    else:
        assert "pi-shared update --plan" in out and "Latest compatible stable:" not in out
    assert path.read_bytes() == before and cli.read_state()["modules"] == data["modules"]
    if plan:
        assert not calls
    else:
        command, options = calls[0]
        assert command[-3:] == ["--update-changed", "--only", "pi-shared"]
        assert "PI_SETUP_PI_JOBS_ADOPT" not in options["env"]


def test_local_pi_jobs_modules_only_checks_owner_and_records_revision(saved, monkeypatch):
    home, calls, data = saved
    data["modules"].append("pi-jobs")
    data["pi_jobs"] = {"kind": "local", "url": cli.pi_jobs_setup.LOCAL_URL}
    data["revisions"]["pi-jobs"] = "c" * 40
    _pi_jobs_plist(home)
    data["services"] = cli.update_support.service_snapshot(data["modules"], data["settings"])
    cli.write_state(data)
    _pi_jobs_plist(home, "/replaced")
    with pytest.raises(RuntimeError, match="pi-jobs service ownership changed"):
        cli.update(args())
    assert not calls
    _pi_jobs_plist(home)
    monkeypatch.setenv("PI_SETUP_PI_JOBS_AUTHORIZED", "1")
    assert cli.update(args()) == 0
    command, options = calls[0]
    assert command[-3:] == ["--update-changed", "--only", "pi-shared,pi-jobs"]
    assert "PI_SETUP_PI_JOBS_AUTHORIZED" not in options["env"]
    assert cli.read_state()["revisions"]["pi-jobs"] == "b" * 40
    assert cli.read_state()["services"] == data["services"]


def test_update_preserves_omnigent_opt_in(saved):
    home, calls, data = saved
    data.update(omnigent=True, agent_dir=str(home / ".pi/agent"))
    cli.write_state(data)
    assert cli.update(args()) == 0
    assert calls[0][0][-1] == "--with-omnigent"
    assert cli.read_state()["omnigent"] is True


def test_invalid_omnigent_profile_fails_before_updating(saved):
    saved[2]["omnigent"] = True
    cli.write_state(saved[2])
    with pytest.raises(RuntimeError, match="standard ~/.pi/agent"):
        cli.update(args())
    assert not saved[1]


def test_runtime_change_reapplies_selected_services(saved, monkeypatch):
    monkeypatch.setattr(cli.update_support, "runtime_versions", lambda: {"node": "new"})
    cli.update(args())
    assert json.loads(saved[1][0][1]["env"]["PI_SETUP_INSTALLED_REVISIONS"]) == {}


def test_failed_update_retains_old_applied_revisions_for_retry(saved, monkeypatch):
    real_run = cli.run
    monkeypatch.setattr(cli, "run", lambda *a, **kw: (_ for _ in ()).throw(subprocess.CalledProcessError(8, "installer")))
    with pytest.raises(subprocess.CalledProcessError):
        cli.update(args())
    data = cli.read_state(allow_incomplete=True)
    assert data["status"] == "incomplete" and data["operation"] == "update"
    assert data["revisions"]["pi-shared"] == "a" * 40
    monkeypatch.setattr(cli, "run", real_run)
    cli.update(args())
    assert cli.read_state()["status"] == "module-checks-passed"
    assert json.loads(saved[1][-1][1]["env"]["PI_SETUP_INSTALLED_REVISIONS"]) == {}  # repair after failed apply


def test_custom_gateway_paths_recovered_from_current_owned_plist(saved):
    env = {"MODEL_GATEWAY_CONFIG": "/private/config.yaml", "MODEL_GATEWAY_MODEL_INFO": "/private/models.json",
           "MODEL_GATEWAY_LEDGER_PATH": "/private/ledger.db", "MODEL_GATEWAY_PORT": "19111",
           "MODEL_GATEWAY_BACKUP_DIR": "/private/backups", "MODEL_GATEWAY_ADMIN_WRITES": "true"}
    service(saved, env=env)
    cli.update(args())
    actual = saved[1][0][1]["env"]
    assert all(actual[k] == v for k, v in env.items())
    assert actual["MODEL_GATEWAY_LOG_FILE"].endswith("private/custom.log")
    assert saved[1][0][0][-1] == "pi-shared,model-gateway"


def test_replaced_service_owner_is_rejected_before_update(saved):
    path, doc = service(saved)
    doc["WorkingDirectory"] = "/other/manager"
    path.write_bytes(plistlib.dumps(doc))
    with pytest.raises(RuntimeError, match="ownership changed"):
        cli.update(args())
    assert not saved[1]


def test_unknown_service_environment_is_not_discarded_or_logged(saved):
    service(saved, env={"CUSTOM_CREDENTIAL": "private-value-never-log"})
    with pytest.raises(RuntimeError) as exc:
        cli.update(args())
    assert "private-value" not in str(exc.value)
    assert not saved[1]


def test_simultaneous_update_is_rejected(saved):
    with cli.update_lock():
        with pytest.raises(RuntimeError, match="Another setup/update"):
            cli.update(args())
    assert not saved[1]


def test_homebrew_update_reexecs_stable_opt_launcher_with_lock(saved, monkeypatch, tmp_path):
    prefix = tmp_path / "opt/pi-shared"
    root = prefix / "libexec"
    root.mkdir(parents=True)
    (root / "homebrew.json").write_text(json.dumps({"manager": "homebrew", "formula": cli.FORMULA}))
    monkeypatch.setattr(cli, "ROOT", root)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda command, **kw: str(prefix) + "\n")
    seen = []
    def execute(path, command, env):
        fd = int(env["PI_SHARED_UPDATE_LOCK_FD"])
        assert os.fstat(fd).st_ino == (cli.state_path().parent / "update.lock").stat().st_ino
        assert os.get_inheritable(fd)
        seen.append((str(path), command))
    monkeypatch.setattr(cli.os, "execve", execute)
    assert cli.update(args(modules_only=False)) == 0
    assert [call[0] for call in saved[1]] == [["brew", "update"], ["brew", "upgrade", "--fetch-HEAD", cli.FORMULA]]
    assert seen == [(str(prefix / "bin/pi-shared"), [str(prefix / "bin/pi-shared"), "update", "--modules-only"])]
    assert cli.read_state(allow_incomplete=True)["status"] == "incomplete"


def test_homebrew_update_is_compact_unless_verbose(saved, monkeypatch, tmp_path, capsys):
    prefix = tmp_path / "opt/pi-shared"
    root = prefix / "libexec"
    root.mkdir(parents=True)
    (root / "homebrew.json").write_text(json.dumps({"manager": "homebrew", "formula": cli.FORMULA}))
    monkeypatch.setattr(cli, "ROOT", root)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda command, **kw: str(prefix) + "\n")
    seen = []
    monkeypatch.setattr(cli.os, "execve", lambda path, command, env: seen.append(command))
    for verbose in (False, True):
        saved[1].clear()
        assert cli.update(args(modules_only=False, verbose=verbose)) == 0
        assert [kw.get("quiet") for _, kw in saved[1]] == [not verbose, not verbose]
        assert seen[-1][1:] == ["update", "--modules-only", *(["--verbose"] if verbose else [])]
    assert "pi-shared package pi-shared is current" in capsys.readouterr().out


def test_runtime_versions_verify_owned_pi_not_path(tmp_path, monkeypatch):
    root = tmp_path / "libexec"
    (root / "runtime").mkdir(parents=True)
    (root / "homebrew.json").write_text("{}")
    (root / "runtime/package.json").write_text('{"dependencies":{"@earendil-works/pi-coding-agent":"1.8.0"}}')
    monkeypatch.setattr(cli.update_support, "__file__", str(root / "lib/update_support.py"))
    stock = str(tmp_path / "bin/pi-upstream")
    version = "1.8.0"
    monkeypatch.setattr(cli.subprocess, "check_output",
                        lambda cmd, **kw: version if cmd == [stock, "--version"] else "other")
    assert cli.update_support.runtime_versions()["pi"] == version
    version = "1.5.0"
    with pytest.raises(RuntimeError, match="Packaged Pi version"):
        cli.update_support.runtime_versions()


def test_quiet_run_hides_success_and_replays_failure(capfd):
    cli.run([sys.executable, "-c", "print('DETAIL')"], quiet=True)
    assert "DETAIL" not in capfd.readouterr().out
    with pytest.raises(subprocess.CalledProcessError):
        cli.run([sys.executable, "-c", "import sys; print('BROKEN'); sys.exit(3)"], quiet=True)
    assert "BROKEN" in capfd.readouterr().err


def test_reexec_does_not_repeat_plan_and_plan_flag_stays_read_only(saved, capsys, monkeypatch):
    lock = cli.state_path().parent / "update.lock"
    monkeypatch.setenv("PI_SHARED_UPDATE_LOCK_FD", str(os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)))
    before = cli.state_path().read_bytes()
    assert cli.update(args(plan=True)) == 0
    assert cli.state_path().read_bytes() == before and not saved[1]
    assert "Update plan" in capsys.readouterr().out
    assert cli.update(args()) == 0
    out = capsys.readouterr().out
    assert "Update plan" not in out and "Extensions" in out and "Updated" in out


def test_verbose_update_summarizes_modules_and_prints_one_footer(saved, capsys, monkeypatch):
    calls = saved[1]

    def child(command, **kw):
        calls.append((list(map(str, command)), kw))
        with open(kw["env"]["PI_SETUP_NOTES_FILE"], "a") as notes:
            notes.write("CHILD LIMITATION NOT tested\n")
    monkeypatch.setattr(cli, "run", child)
    assert cli.update(args(verbose=True)) == 0
    out = capsys.readouterr().out
    env = calls[0][1]["env"]
    assert env["PI_SETUP_VERBOSE"] == "1" and not Path(env["PI_SETUP_NOTES_FILE"]).exists()
    assert "Modules\n  pi-shared  aaaaaaa → bbbbbbb  updated\n" in out
    assert "Not verified:\n  - CHILD LIMITATION NOT tested\n" in out and "inference and recovery readiness" in out
    assert out.rstrip().endswith("Restart older shells to discard previously loaded launcher functions.")


def test_module_rows_report_unchanged_reinstalled_and_installed():
    rows = cli.module_rows(["pi-shared", "search", "new"], {"pi-shared": "a" * 40, "search": "c" * 40},
                           {"pi-shared": "a" * 40, "search": "c" * 40, "new": "d" * 40}, unchanged=["search"])
    assert rows == [("pi-shared", "aaaaaaa", "reinstalled"), ("search", "ccccccc", "unchanged; not restarted"),
                    ("new", "ddddddd", "installed")]


def test_source_update_fast_forwards_and_reexecs_new_code(saved, monkeypatch, tmp_path):
    root = tmp_path / "source"; root.mkdir()
    monkeypatch.setattr(cli, "ROOT", root)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda command, **kw: str(root) if command[-1] == "--show-toplevel" else "")
    seen = []
    monkeypatch.setattr(cli.os, "execve", lambda path, command, env: seen.append(command))
    cli.update(args(modules_only=False))
    assert ["git", "-C", str(root), "pull", "--ff-only"] in [row[0] for row in saved[1]]
    assert seen == [[str(root / "bin/pi-shared"), "update", "--modules-only"]]


def owned_omlx(saved):
    home, _, data = saved
    plist = home / "Library/LaunchAgents/homebrew.mxcl.omlx.plist"
    plist.parent.mkdir(parents=True)
    document = {"Label": "homebrew.mxcl.omlx", "ProgramArguments": ["/owned/omlx", "serve"]}
    plist.write_bytes(plistlib.dumps(document)); plist.chmod(0o644)
    data["omlx"] = "install"
    data["omlx_version"] = "omlx 1"
    data["services"]["omlx"] = {"path": str(plist), "identity": cli.update_support.identity(document)}
    cli.write_state(data)
    settings = home / ".omlx/settings.json"; settings.parent.mkdir()
    settings.write_text(json.dumps({"server": {"host": "127.0.0.1", "port": 18000}}))


@pytest.mark.parametrize("changed", [False, True])
def test_owned_omlx_uses_current_port_and_restarts_only_changed_version(saved, monkeypatch, changed):
    owned_omlx(saved)
    calls = saved[1]
    versions = iter(["omlx 1", "omlx 2" if changed else "omlx 1"])
    monkeypatch.setattr(cli.update_support, "omlx_version", lambda: next(versions))
    seen = []
    monkeypatch.setattr(cli, "discover_models", lambda url, **kw: seen.append((url, kw)))
    cli.update(args())
    restarted = any(call[0][:3] == ["brew", "services", "restart"] for call in calls)
    assert restarted is changed
    assert seen == [("http://127.0.0.1:18000/v1", {"allow_auth_required": True})]


def test_failed_omlx_restart_is_retried_after_package_already_upgraded(saved, monkeypatch):
    owned_omlx(saved)
    monkeypatch.setattr(cli.update_support, "omlx_version", lambda: "omlx 2")
    monkeypatch.setattr(cli, "discover_models", lambda *a, **kw: None)
    restarts = []
    def execute(command, **kw):
        if list(map(str, command))[:3] == ["brew", "services", "restart"]:
            restarts.append(command)
            if len(restarts) == 1:
                raise subprocess.CalledProcessError(8, "restart")
    monkeypatch.setattr(cli, "run", execute)
    with pytest.raises(subprocess.CalledProcessError):
        cli.update(args())
    assert cli.read_state(allow_incomplete=True)["omlx_version"] == "omlx 1"
    cli.update(args())
    assert len(restarts) == 2
    assert cli.read_state()["omlx_version"] == "omlx 2"


def test_omlx_waits_for_delayed_start_without_restarting_again(saved, monkeypatch):
    owned_omlx(saved)
    monkeypatch.setattr(cli.update_support, "omlx_version", lambda: "omlx 2")
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    attempts = []
    def delayed(url, **kw):
        attempts.append(url)
        assert cli.read_state(allow_incomplete=True)["omlx_version"] == "omlx 1"
        if len(attempts) < 3:
            raise RuntimeError("connection refused during startup")
    monkeypatch.setattr(cli, "discover_models", delayed)
    cli.update(args())
    assert len(attempts) == 3
    assert sum(call[0][:3] == ["brew", "services", "restart"] for call in saved[1]) == 1
    assert cli.read_state()["omlx_version"] == "omlx 2"


def test_wrong_homebrew_ownership_cannot_upgrade_another_installation(saved, monkeypatch, tmp_path):
    root = tmp_path / "package/libexec"; root.mkdir(parents=True)
    (root / "homebrew.json").write_text(json.dumps({"manager": "homebrew", "formula": cli.FORMULA}))
    monkeypatch.setattr(cli, "ROOT", root)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda *a, **kw: "/different/package\n")
    with pytest.raises(RuntimeError, match="different installation"):
        cli.update(args(modules_only=False))
    assert not saved[1]


def adapter_profile(saved):
    home, _, data = saved
    agent = Path(data["agent_dir"]).resolve()
    agent.mkdir(mode=0o700)
    data["agent_dir"] = str(agent)
    cli.write_state(data)
    (agent / "settings.json").write_text(json.dumps({"packages": ["npm:pi-shared", "npm:pi-mcp-adapter@2.0.0"]}))
    return agent


def test_update_migrates_leftover_mcp_adapter_after_modules(saved, capsys):
    agent = adapter_profile(saved)
    assert cli.update(args(plan=True)) == 0
    assert "Migrate " + str(agent) in capsys.readouterr().out
    assert "+builtin:mcp" not in (agent / "settings.json").read_text()
    assert cli.update(args()) == 0
    assert "MCP: migrated" in capsys.readouterr().out
    settings = json.loads((agent / "settings.json").read_bytes())
    assert settings["extensions"] == ["+builtin:mcp"] and settings["packages"][0] == "npm:pi-shared"
    assert not (agent / "mcp.json").exists()


def test_update_reports_refused_mcp_migration_but_completes(saved, capsys):
    agent = adapter_profile(saved)
    (agent / "settings.json").write_text('{"packages":["npm:pi-mcp-adapter"],"extensions":"invalid"}')
    before = (agent / "settings.json").read_bytes()
    assert cli.update(args()) == 0
    assert "MCP: legacy adapter migration NOT applied" in capsys.readouterr().out
    assert (agent / "settings.json").read_bytes() == before
    assert cli.read_state()["status"] == "module-checks-passed"


def test_update_reports_partial_mcp_migration_and_unexpected_errors(saved, capsys, monkeypatch):
    agent = adapter_profile(saved)
    def interrupted(path, data, expected):
        raise OSError("disk full")
    monkeypatch.setattr(cli_mcp(), "replace_file", interrupted)
    (agent / "settings.json").write_text(json.dumps({"packages": ["npm:pi-mcp-adapter"]}))
    assert cli.update(args()) == 0
    out = capsys.readouterr().out
    assert "PARTIALLY applied" in out and "(OSError)" in out and ".mcp-migration" in out
    assert cli.read_state()["status"] == "module-checks-passed"
    monkeypatch.setattr(cli_mcp(), "update_profile", lambda *a: {}["boom"])
    assert cli.update(args()) == 0
    assert "NOT applied" in capsys.readouterr().out and cli.read_state()["status"] == "module-checks-passed"


def test_update_prints_migration_warnings(saved, capsys):
    agent = adapter_profile(saved)
    source = Path.home() / ".config/mcp/mcp.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps({"mcpServers": {"x": {"command": "x"}}}))
    assert cli.update(args(plan=True)) == 0
    out = capsys.readouterr().out
    assert "(1 server(s))" in out and "    - Migrated servers now start with every Pi session" in out
    assert cli.update(args()) == 0
    out = capsys.readouterr().out
    assert "MCP: migrated" in out and "Private backups contain credentials" in out
    assert set(json.loads((agent / "mcp.json").read_bytes())["mcpServers"]) == {"x"}


def cli_mcp():
    import mcp_setup
    return mcp_setup


def test_repair_node_upgrades_the_owning_homebrew_keg(monkeypatch, tmp_path):
    from update_support import repair_node
    import update_support
    cellar = tmp_path / "Cellar/node@24/24.22.2/bin"
    cellar.mkdir(parents=True)
    (cellar / "node").touch()
    monkeypatch.setattr(update_support.shutil, "which", lambda name: str(cellar / "node"))
    commands, failures = [], ["dyld: Library not loaded: libsimdjson.36.dylib"]
    monkeypatch.setattr(update_support, "node_failure", lambda: failures.pop(0) if failures else None)
    assert repair_node(commands.append) == "node@24"
    assert commands == [["brew", "upgrade", "node@24"]]
    assert repair_node(commands.append) is None and len(commands) == 1  # healthy: no brew call

    failures[:] = ["dyld: missing", "dyld: missing"]
    with pytest.raises(RuntimeError, match="still fails to start.*build-from-source node@24"):
        repair_node(commands.append)
    failures[:] = ["node: bad option: --bogus"]
    with pytest.raises(RuntimeError, match="bad option"):
        repair_node(commands.append)
    assert len(commands) == 2  # only library-load failures trigger an upgrade
    failures[:] = ["dyld: missing"]
    monkeypatch.setattr(update_support.shutil, "which", lambda name: "/usr/local/bin/node")
    with pytest.raises(RuntimeError, match="not Homebrew-managed"):
        repair_node(commands.append)


def test_node_failure_reports_the_loader_error(monkeypatch):
    import update_support
    monkeypatch.setattr(update_support.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        a[0], 134, "", "\ndyld[1]: Library not loaded: /opt/homebrew/opt/simdjson/lib/libsimdjson.36.dylib\n  Referenced from: node\n"))
    assert update_support.node_failure().startswith("dyld[1]: Library not loaded")
    monkeypatch.setattr(update_support.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, "", ""))
    assert update_support.node_failure() is None


@pytest.mark.parametrize("legacy_state", [
    {"unavailable": ["browser-worker"]},
    {"revisions": {"browser-worker": "b" * 40},
     "services": {"browser-worker": {"path": "/Users/test/Library/LaunchAgents/com.local.mcp-browser-worker.plist",
                                     "identity": "c" * 64}},
     "not_updated": ["browser-worker"]},
])
def test_update_migrates_legacy_browser_worker_receipt_without_probing_it(saved, capsys, legacy_state):
    home, calls, data = saved
    data["modules"].append("browser-worker")
    if "revisions" in legacy_state:
        data["revisions"] = {**data.get("revisions", {}), **legacy_state["revisions"]}
    if "services" in legacy_state:
        data["services"] = {**data.get("services", {}), **legacy_state["services"]}
    for key in ("unavailable", "not_updated"):
        if key in legacy_state:
            data[key] = legacy_state[key]
    cli.write_state(data)
    assert cli.update(args(modules_only=False, plan=True)) == 0
    plan_out = capsys.readouterr().out
    assert "browser-worker" not in plan_out
    assert cli.update(args()) == 0
    assert calls[0][0][-2:] == ["--only", "pi-shared"]
    receipt = json.loads(cli.state_path().read_text())
    assert receipt["status"] == "module-checks-passed"
    assert receipt["modules"] == ["pi-shared"]
    assert "browser-worker" not in receipt.get("revisions", {})
    assert "browser-worker" not in receipt.get("services", {})
    assert "unavailable" not in receipt and "not_updated" not in receipt
