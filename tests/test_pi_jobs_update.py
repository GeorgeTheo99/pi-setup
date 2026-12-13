"""Offline pi-jobs stable delegation: real Git, local transport and a fake Node updater."""
import hashlib
import json
import plistlib
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from test_install_contract import SETUP_ROOT, _exe, _git, _install, setup

REPO = "https://github.com/GeorgeTheo99/pi-jobs.git"


@pytest.fixture
def jobs(setup, tmp_path):
    env = setup["env"]
    tools = Path(env["PATH"])
    for name in ("mktemp", "rm", "cat"):
        (tools / name).symlink_to(shutil.which(name))
    origin = tmp_path / "jobs-origin"
    src = origin / "src"
    src.mkdir(parents=True)
    _git(setup, origin, "init", "-q", "-b", "main")
    _exe(origin / "install.sh", "#!/bin/sh\nexit 99\n")  # never use the generic installer
    for key, code in (("OLD", None), ("BOOTSTRAP", "trusted bootstrap"), ("LATEST", "installed updater")):
        if code:
            (src / "update.ts").write_text(code)
        _git(setup, origin, "add", ".")
        _git(setup, origin, "commit", "-qm", key)
        env[key] = _git(setup, origin, "rev-parse", "HEAD")
    # Rewrite only fetches, not `remote get-url` during checkout validation.
    git = tools / "git"
    env.update(REAL_GIT=str(git.resolve()), FIXTURE=str(origin), REPO=REPO,
               TMPDIR=str(tmp_path), PI_SETUP_REFRESH_LAUNCHERS="0")
    git.unlink()
    _exe(git, '''#!/bin/sh
if [ "${3:-}" = fetch ]; then
    exec "$REAL_GIT" -c "url.file://$FIXTURE.insteadOf=$REPO" "$@"
fi
exec "$REAL_GIT" "$@"
''')
    _exe(tools / "node", '''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
if sys.argv[1] == "--input-type=module":
    assert sys.argv[-4] == ""  # updater's CLI checks process.argv[1] on import
    assert Path(sys.argv[-3]).read_text() == "trusted bootstrap"
    print("0.33.0", os.environ["LATEST"])
    sys.exit(0)
updater, action, dest, *args = sys.argv[1:]
code = Path(updater).read_text()
Path(os.environ["HOME"], "node-call").write_text(json.dumps([code, *sys.argv[1:]]))
if action == "plan":
    print("pi-jobs: stable is current")
    sys.exit(0)
if os.getenv("FAIL_MANAGE"):
    sys.exit(7)
if code == "trusted bootstrap":
    if not Path(dest).exists():
        subprocess.run(["git", "clone", "-q", os.environ["FIXTURE"], dest], check=True)
        subprocess.run(["git", "-C", dest, "remote", "set-url", "origin", os.environ["REPO"]], check=True)
    subprocess.run(["git", "-C", dest, "checkout", "-q", "--detach", os.environ["LATEST"]], check=True)
''')
    manifest = setup["root"] / "manifest.yaml"
    stanza = (SETUP_ROOT / "manifest.yaml").read_text().split("  pi-jobs:\n")[1]
    stanza = re.sub(r"bootstrap_revision: .+", "bootstrap_revision: " + env["BOOTSTRAP"], stanza)
    manifest.write_text(manifest.read_text() + "  pi-jobs:\n" + stanza)
    setup.update(dest=Path(env["PI_SETUP_CODE_ROOT"]) / "pi-jobs", call=setup["home"] / "node-call",
                 manifest=manifest)
    return setup


def clone(jobs, version="LATEST"):
    dest, env = jobs["dest"], jobs["env"]
    _git(jobs, jobs["home"], "clone", "-q", env["FIXTURE"], str(dest))
    _git(jobs, dest, "remote", "set-url", "origin", REPO)
    _git(jobs, dest, "checkout", "-q", "--detach", env[version])
    return dest


@pytest.mark.parametrize("fresh", [True, False])
def test_fresh_setup_and_legacy_update_bootstrap_exact_commit_then_use_installed(jobs, fresh):
    dest, env = jobs["dest"], jobs["env"]
    if not fresh:
        clone(jobs, "OLD")
    flags = ["--minimal", "--with-pi-jobs"] if fresh else ["--update-changed", "--only", "pi-jobs"]
    result = _install(jobs, *flags, PI_SETUP_VERBOSE="0")
    assert result.returncode == 0, result.stderr
    code, path, *args = json.loads(jobs["call"].read_text())
    assert code == "trusted bootstrap" and not Path(path).parent.exists()
    assert args == ["manage", str(dest), "0.32.0", "1"] + (["--setup"] if fresh else [])
    assert "--module pi-jobs" in (jobs["home"] / "doctor-args").read_text()
    # Even at the recorded revision, ask the installed updater about new releases.
    # A setup rerun with --update is still setup; modules-only is never setup.
    jobs["call"].unlink()
    if fresh:
        flags.append("--update")
    result = _install(jobs, *flags, PI_SETUP_PI_JOBS_AUTHORIZED="1",
                      PI_SETUP_INSTALLED_REVISIONS=json.dumps({"pi-jobs": env["LATEST"]}))
    assert result.returncode == 0, result.stderr
    assert json.loads(jobs["call"].read_text()) == ["installed updater", str(dest / "src/update.ts"), *args]
    assert _git(jobs, dest, "rev-parse", "HEAD") == env["LATEST"]


def test_advisory_uses_pinned_selector_not_existing_code(jobs):
    dest = clone(jobs)
    (dest / "src/update.ts").write_text("untrusted")
    result = _install(jobs, "--latest-pi-jobs")
    assert result.returncode == 0 and result.stdout.strip() == "0.33.0", result
    assert not jobs["call"].exists()


def test_adoption_passes_the_approved_directory_to_the_selected_stable_release(jobs):
    old = str(jobs["home"] / "old installation")
    result = _install(jobs, "--only", "pi-jobs", PI_SETUP_PI_JOBS_AUTHORIZED=1, PI_SETUP_PI_JOBS_ADOPT=old)
    assert result.returncode == 0, result.stderr
    code, path, *args = json.loads(jobs["call"].read_text())
    assert code == "installed updater" and not Path(path).parent.exists()
    assert args == ["manage", str(jobs["dest"]), "0.32.0", "1", "--adopt", old]


def test_existing_service_needs_approved_setup_for_reinstall(jobs):
    dest = clone(jobs)
    plist = jobs["home"] / "Library/LaunchAgents/com.local.pi-jobs.plist"
    plist.parent.mkdir(parents=True)
    plist.touch()
    for approved in (False, True):
        result = _install(jobs, "--only", "pi-jobs", PI_SETUP_PI_JOBS_AUTHORIZED=int(approved))
        assert result.returncode == 0, result.stderr
        assert ("--setup" in json.loads(jobs["call"].read_text())) == approved
        assert _git(jobs, dest, "rev-parse", "HEAD") == jobs["env"]["LATEST"]


@pytest.mark.parametrize("problem", ["dirty", "origin", "nested", "ignored", "invalid-sha", "wrong-repo"])
def test_never_execute_untrusted_updater(jobs, problem):
    manifest = jobs["manifest"]
    if problem == "invalid-sha":
        manifest.write_text(manifest.read_text().replace(jobs["env"]["BOOTSTRAP"], "main"))
    elif problem == "wrong-repo":
        manifest.write_text(manifest.read_text().replace(REPO, jobs["env"]["FIXTURE"]))
    else:
        dest = clone(jobs, "OLD" if problem == "ignored" else "LATEST")
        if problem == "dirty":
            (dest / "untracked").touch()
        elif problem == "origin":
            _git(jobs, dest, "remote", "set-url", "origin", jobs["env"]["FIXTURE"])
        elif problem == "nested":
            jobs["env"]["PI_SETUP_CODE_ROOT"] = str(dest)
            (dest / "pi-jobs/src").mkdir(parents=True)
            (dest / "pi-jobs/src/update.ts").touch()
        else:
            (dest / ".git/info/exclude").write_text("src/update.ts\n")
            (dest / "src").mkdir()
            (dest / "src/update.ts").touch()
    result = _install(jobs, "--only", "pi-jobs")
    assert result.returncode != 0 and not jobs["call"].exists()
    if problem == "invalid-sha":
        assert "Invalid pi-jobs bootstrap_revision" in result.stderr
    else:
        assert _install(jobs, "--plan-pi-jobs").returncode != 0 and not jobs["call"].exists()
    assert not (jobs["home"] / "doctor-args").exists()


def test_manage_failure_stops_install_without_fallback_or_doctor(jobs):
    result = _install(jobs, "--only", "pi-jobs", FAIL_MANAGE="1")
    assert result.returncode != 0 and "pi-jobs stable update failed" in result.stderr
    assert not Path(json.loads(jobs["call"].read_text())[1]).parent.exists()
    assert not (jobs["home"] / "doctor-args").exists()


@pytest.mark.parametrize("version", [None, "OLD", "LATEST", "remote", "wrong-owner"])
def test_cli_update_plan_only_uses_installed_local_updater(jobs, version):
    dest, home = jobs["dest"], jobs["home"]
    remote = version == "remote"
    if version:
        clone(jobs, "OLD" if version == "OLD" else "LATEST")
    services = {}
    if not remote:
        path = home / "Library/LaunchAgents/com.local.pi-jobs.plist"
        path.parent.mkdir(parents=True)
        service = {"Label": "com.local.pi-jobs", "WorkingDirectory": str(dest),
                   "ProgramArguments": ["/node", "src/main.ts"]}
        path.write_bytes(plistlib.dumps(service))
        path.chmod(0o600)
        identity = hashlib.sha256(json.dumps(service, sort_keys=True).encode()).hexdigest()
        services["pi-jobs"] = {"path": str(path), "identity": "0" * 64 if version == "wrong-owner" else identity}
    receipt = home / ".config/pi-shared/setup.json"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps({
        "version": 2, "status": "module-checks-passed", "settings": {}, "agent_dir": str(home / "agent"),
        "cli_file": str(home / "cli"), "code_root": str(dest.parent),
        "services": services,
        "modules": ["pi-shared"] if remote else ["pi-shared", "pi-jobs"],
        "pi_jobs": {"kind": "remote", "url": "https://jobs.example.org"} if remote else
                   {"kind": "local", "url": "http://127.0.0.1:8790"},
    }))
    receipt.chmod(0o600)
    before = receipt.read_bytes()
    result = subprocess.run([SETUP_ROOT / "bin/pi-shared", "update", "--plan"], text=True, capture_output=True,
                            env={**jobs["env"], "PI_SETUP_CODE_ROOT": "/wrong"}, timeout=10)
    assert result.returncode == 0, result.stderr
    assert receipt.read_bytes() == before and not (receipt.parent / "update.lock").exists()
    if version == "LATEST":
        assert "stable is current" in result.stdout
        assert json.loads(jobs["call"].read_text()) == ["installed updater", str(dest / "src/update.ts"),
                                                        "plan", str(dest), "0.32.0", "1"]
    else:
        assert not jobs["call"].exists()
        assert ("bootstrap needed" in result.stdout) == (version in (None, "OLD"))
        assert ("ownership differ" in result.stdout) == (version == "wrong-owner")
    if not version:
        assert not dest.parent.exists()
    elif version == "OLD":
        assert _git(jobs, dest, "rev-parse", "HEAD") == jobs["env"]["OLD"]
