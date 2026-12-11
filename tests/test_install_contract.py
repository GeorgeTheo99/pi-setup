"""Installer contract tests: legacy shell-wiring cleanup and truthful exit status.

Fresh setups write no ~/.zshrc: the unified `pi` CLI needs no shell startup. The
installer only removes recognized obsolete launcher lines it previously wrote,
keeping a private backup, and never sources or executes a shell rc.

install.sh is exercised with a temporary HOME, local Git repositories, a stub
`pi` on PATH, and a stub doctor. Git transport is file-only; no network is used.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SETUP_ROOT = Path(__file__).resolve().parents[1]

# The exact legacy wiring the installer recognizes and removes (it no longer
# writes this block; the unified CLI needs no shell startup).
RC_BLOCK = (
    "# >>> pi-setup generated launchers >>>\n"
    '[ -f "$HOME/.pi/generated/pi-launchers.zsh" ] && source "$HOME/.pi/generated/pi-launchers.zsh"\n'
    "# <<< pi-setup generated launchers <<<\n"
)


def _exe(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def setup(tmp_path):
    """A copy of pi-setup with a real local module and a controllable doctor."""
    root = tmp_path / "pi-setup"
    (root / "bin").mkdir(parents=True)
    shutil.copy(SETUP_ROOT / "install.sh", root / "install.sh")
    _exe(root / "bin" / "doctor", '#!/bin/sh\nprintf "%s\\n" "$*" > "$HOME/doctor-args"\nexit "${FAKE_DOCTOR_RC:-0}"\n')
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    _exe(fakebin / "pi", "#!/bin/sh\necho 0.0.0\n")
    for name in ("bash", "git", "python3", "dirname", "basename", "mkdir", "grep",
                 "date", "cp", "chmod", "tail", "od", "tr"):
        (fakebin / name).symlink_to(shutil.which(name))
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "HOME": str(home),
        "PATH": str(fakebin),
        "PI_SETUP_CODE_ROOT": str(tmp_path / "code"),
        "PI_SHARED_CLI_OUT": str(home / ".pi/launcher.json"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": os.devnull, "GIT_ALLOW_PROTOCOL": "file",
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Installer Test",
        "GIT_AUTHOR_EMAIL": "installer@example.test", "GIT_COMMITTER_NAME": "Installer Test",
        "GIT_COMMITTER_EMAIL": "installer@example.test",
    }
    fx = {"root": root, "home": home, "env": env}
    origin = tmp_path / "shared-origin"
    origin.mkdir()
    _exe(origin / "install.sh", "#!/bin/sh\nexit 0\n")
    (origin / "bin").mkdir()
    _exe(origin / "bin/pi-launch", '#!/bin/sh\necho refreshed > "$HOME/refreshed"\n')
    _git(fx, origin, "init", "-q", "-b", "main")
    _git(fx, origin, "add", ".")
    _git(fx, origin, "commit", "-qm", "fixture")
    (root / "manifest.yaml").write_text(
        f"modules:\n  pi-shared:\n    repo: {origin}\n    ref: main\n    tier: required\n")
    return fx


def _git(fx, repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], env=fx["env"], text=True).strip()


def _install(fx, *args, **extra) -> subprocess.CompletedProcess:
    env = {**fx["env"], **{k: str(v) for k, v in extra.items()}}
    return subprocess.run([str(fx["root"] / "install.sh"), *map(str, args)], env=env, capture_output=True, text=True, timeout=30)


def test_fresh_setup_does_not_create_zshrc(setup):
    r = _install(setup)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (setup["home"] / ".zshrc").exists()


def test_legacy_wiring_removed_and_user_content_preserved_with_backup(setup):
    rc = setup["home"] / ".zshrc"
    original = RC_BLOCK + "export FOO=1\nalias ll='ls -l'"
    rc.write_text(original)  # no trailing newline on purpose
    r = _install(setup)
    assert r.returncode == 0, r.stderr
    assert rc.read_text() == "export FOO=1\nalias ll='ls -l'"
    backups = list(setup["home"].glob(".zshrc.bak-*"))
    assert len(backups) == 1 and backups[0].read_text() == original
    assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600


def test_recognized_multiline_source_removed_idempotently(setup):
    rc = setup["home"] / ".zshrc"
    legacy = '[ -f "$HOME/.pi/generated/pi-launchers.zsh" ] && ' + chr(92) + '\n  source "$HOME/.pi/generated/pi-launchers.zsh"\n'
    original = 'export KEEP=yes\n' + legacy + 'alias mine="true"\n'
    rc.write_text(original)
    assert _install(setup).returncode == 0
    assert rc.read_text() == 'export KEEP=yes\nalias mine="true"\n'
    assert _install(setup).returncode == 0
    backups = list(setup["home"].glob(".zshrc.bak-*"))
    assert len(backups) == 1 and backups[0].read_text() == original


@pytest.mark.parametrize("path", ["~/.pi/generated/pi-launchers.zsh", "~/.pi/model-gateway/pi-launchers.zsh"])
@pytest.mark.parametrize("conditional", [False, True])
def test_unquoted_tilde_source_removed_idempotently(setup, path, conditional):
    rc = setup["home"] / ".zshrc"
    source = f'[ -f {path} ] && source {path}' if conditional else f'source {path}'
    original = 'export KEEP=yes\n' + source + '\n' + 'alias mine="true"\n'
    rc.write_text(original)
    result = _install(setup)
    assert result.returncode == 0, result.stderr
    assert rc.read_text() == 'export KEEP=yes\nalias mine="true"\n'
    assert _install(setup).returncode == 0
    backups = list(setup["home"].glob(".zshrc.bak-*"))
    assert len(backups) == 1 and backups[0].read_text() == original
    assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600


@pytest.mark.parametrize("line", [
    '# source ~/.pi/generated/pi-launchers.zsh',
    'source ~/.pi/generated/pi-launchers.zsh # custom',
    '[ -f ~/.pi/generated/pi-launchers.zsh ] && echo custom && source ~/.pi/generated/pi-launchers.zsh',
    RC_BLOCK.splitlines()[0] + '\n# custom block\nsource ~/.pi/generated/pi-launchers.zsh\n' + RC_BLOCK.splitlines()[-1],
])
def test_custom_tilde_source_content_preserved(setup, line):
    rc = setup["home"] / ".zshrc"
    original = line + '\n'
    rc.write_text(original)
    result = _install(setup)
    assert result.returncode == 0, result.stderr
    assert rc.read_text() == original
    assert not list(setup["home"].glob(".zshrc.bak-*"))


def test_legacy_source_only_install_keeps_existing_wiring(setup):
    rc = setup["home"] / ".zshrc"
    rc.write_text(RC_BLOCK)
    assert _install(setup, PI_SHARED_CLI_OUT="").returncode == 0
    assert rc.read_text() == RC_BLOCK


def test_modified_managed_block_preserved(setup):
    rc = setup["home"] / ".zshrc"
    original = RC_BLOCK.replace('&& source', '&& echo custom && source')
    rc.write_text(original)
    assert _install(setup).returncode == 0
    assert rc.read_text() == original
    assert not list(setup["home"].glob(".zshrc.bak-*"))


def test_repeated_fresh_install_never_writes_or_backs_up_zshrc(setup):
    assert _install(setup).returncode == 0
    assert _install(setup).returncode == 0
    assert not (setup["home"] / ".zshrc").exists()
    assert not list(setup["home"].glob(".zshrc.bak-*"))  # nothing pre-existing to back up


def test_unmanaged_existing_source_line_is_left_alone(setup):
    rc = setup["home"] / ".zshrc"
    line = 'source "$HOME/custom/pi-launchers.zsh" # personal\n'
    rc.write_text(line)
    assert _install(setup).returncode == 0
    assert rc.read_text() == line


def test_opt_out_leaves_zshrc_untouched(setup):
    rc = setup["home"] / ".zshrc"
    rc.write_text("x=1\n")
    assert _install(setup, PI_SETUP_NO_SHELL_RC=1).returncode == 0
    assert rc.read_text() == "x=1\n"
    assert not list(setup["home"].glob(".zshrc.bak-*"))


def test_doctor_failure_fails_install_and_never_prints_done(setup):
    r = _install(setup, FAKE_DOCTOR_RC=1)
    assert r.returncode != 0
    assert "Install complete" not in r.stdout and "Done." not in r.stdout
    assert "install did not complete" in r.stderr


def test_success_message_points_at_unified_cli(setup):
    gen = setup["home"] / ".pi" / "generated"
    gen.mkdir(parents=True)
    (gen / "pi-launchers.zsh").write_text("pi-list() { :; }\n")
    r = _install(setup)
    assert r.returncode == 0
    assert "pi --launcher-list" in r.stdout and "pi-sonnet" not in r.stdout
    assert "Restart older shells" in r.stdout


def test_compact_mode_hides_successful_steps_and_replays_failures(setup, tmp_path):
    fakebin = Path(setup["env"]["PATH"])
    for name in ("mktemp", "cat", "rm"):
        (fakebin / name).symlink_to(shutil.which(name))
    origin = tmp_path / "shared-origin"
    _exe(origin / "install.sh", '#!/bin/sh\necho INSTALLER_DETAIL\necho "! INSTALLER_WARNING" >&2\n'
         'exit "${FAKE_INSTALL_RC:-0}"\n')
    _git(setup, origin, "commit", "-qam", "noisy installer")
    verbose = _install(setup)
    assert verbose.returncode == 0 and "INSTALLER_DETAIL" in verbose.stdout
    temp, notes = tmp_path / "tmp", tmp_path / "notes"
    temp.mkdir()
    notes.touch()
    compact = {"PI_SETUP_VERBOSE": "0", "PI_SETUP_NOTES_FILE": notes, "TMPDIR": temp}
    result = _install(setup, "--with-omnigent", **compact)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "INSTALLER_DETAIL" not in result.stdout + result.stderr
    assert "! INSTALLER_WARNING" in result.stderr
    assert "Installing pi-shared..." in result.stdout and "Modules root" not in result.stdout
    assert "Restart older shells" not in result.stdout  # pi-shared prints the closing guidance
    assert "native launch and inference were not tested" in notes.read_text()
    failed = _install(setup, FAKE_INSTALL_RC=3, **compact)
    assert failed.returncode != 0
    assert "INSTALLER_DETAIL" in failed.stderr and "pi-shared installer failed" in failed.stderr
    assert list(temp.iterdir()) == []


def test_omnigent_flag_only_adds_prerequisite_check(setup):
    result = _install(setup, "--with-omnigent")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared --require-omnigent"
    assert "native launch and inference were not tested" in result.stdout
    assert "harness is ready" not in result.stdout


def test_source_omnigent_custom_profile_fails_before_installation(setup):
    result = _install(setup, "--with-omnigent", PI_SHARED_AGENT_DIR=setup["home"] / "alternate")
    assert result.returncode != 0
    assert "standard ~/.pi/agent" in result.stderr
    assert not Path(setup["env"]["PI_SETUP_CODE_ROOT"]).exists()
    assert not (setup["home"] / ".zshrc").exists()
    assert not (setup["home"] / "doctor-args").exists()


def test_normal_install_does_not_add_omnigent_requirement(setup):
    result = _install(setup)
    assert result.returncode == 0
    assert "omnigent" not in (setup["home"] / "doctor-args").read_text()
    assert "Omnigent" not in result.stdout


def test_missing_pi_cli_stops_before_any_work(setup):
    env = dict(setup["env"])
    (Path(env["PATH"]) / "pi").unlink()
    r = subprocess.run([str(setup["root"] / "install.sh")], env=env, capture_output=True, text=True)
    assert r.returncode != 0
    assert "Pi CLI is not on PATH" in r.stderr
    assert not (setup["home"] / ".zshrc").exists()


def test_failing_overlay_hook_fails_install(setup, tmp_path):
    overlay = tmp_path / "overlay"
    (overlay / "setup.d").mkdir(parents=True)
    _exe(overlay / "setup.d" / "10-boom.sh", "#!/bin/sh\necho 'INCOMPLETE: boom' >&2\nexit 3\n")
    r = subprocess.run([str(setup["root"] / "install.sh"), "--overlay", str(overlay)],
                       env=setup["env"], capture_output=True, text=True)
    assert r.returncode != 0
    assert "Overlay hook failed" in r.stderr
    assert "Install complete" not in r.stdout


def _service_module(fx, name="model-gateway"):
    service = Path(fx["env"]["PI_SETUP_CODE_ROOT"]) / name
    service.mkdir(parents=True)
    _exe(service / "install.sh", '''#!/bin/sh
[ "${SERVICE_INSTALL_FAIL:-0}" != 1 ] || exit 7
echo installed > "$HOME/service-installed"
''')
    _git(fx, service, "init", "-q", "-b", "main")
    _git(fx, service, "add", ".")
    _git(fx, service, "commit", "-qm", "service fixture")
    origin = fx["root"].parent / f"{name}-origin.git"
    _git(fx, service, "clone", "-q", "--bare", str(service), str(origin))
    _git(fx, service, "remote", "add", "origin", str(origin))
    _git(fx, service, "fetch", "-q", "origin")
    manifest = fx["root"] / "manifest.yaml"
    manifest.write_text(manifest.read_text() +
                        f"  {name}:\n    repo: {origin}\n    ref: main\n    tier: recommended\n")
    return service


def test_minimal_does_not_install_recommended_service(setup):
    _service_module(setup)
    result = _install(setup, "--minimal")
    assert result.returncode == 0, result.stderr
    assert not (setup["home"] / "service-installed").exists()


def test_service_install_failure_never_reports_success(setup):
    _service_module(setup)
    result = _install(setup, SERVICE_INSTALL_FAIL="1")
    assert result.returncode != 0
    assert "model-gateway installer failed" in result.stderr
    assert "Install complete" not in result.stdout


def test_existing_checkout_requires_explicit_update_to_reconcile_exact_pin(setup):
    service = _service_module(setup)
    def git(*args):
        return _git(setup, service, *args)
    old = git("rev-parse", "HEAD")
    (service / "version").write_text("new")
    git("add", ".")
    git("commit", "-qm", "new")
    pin = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", old)
    manifest = setup["root"] / "manifest.yaml"
    manifest.write_text(manifest.read_text().replace(
        f"repo: {git('remote', 'get-url', 'origin')}\n    ref: main",
        f"repo: {git('remote', 'get-url', 'origin')}\n    ref: {pin}"))
    result = _install(setup)
    assert result.returncode != 0
    assert "does not match" in result.stderr and "--update" in result.stderr
    assert git("rev-parse", "HEAD") == old
    assert not (setup["home"] / "service-installed").exists()
    result = _install(setup, "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    assert git("rev-parse", "HEAD") == pin
    assert git("branch", "--show-current") == ""
    # A matching exact pin also works on a normal no-fetch rerun.
    assert _install(setup).returncode == 0


def test_doctor_selection_tracks_only_successfully_installed_modules(setup):
    _service_module(setup)
    assert _install(setup, "--minimal").returncode == 0
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared"
    assert _install(setup, "--minimal", "--with-model-gateway").returncode == 0
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared --module model-gateway"


def test_checkout_local_work_is_protected(setup):
    service = _service_module(setup)
    private = service / "untracked-local-work"
    private.write_text("preserve me")
    result = _install(setup, "--update")
    assert result.returncode != 0 and "local changes" in result.stderr
    assert private.read_text() == "preserve me"
    assert not (setup["home"] / "service-installed").exists()


def test_unchanged_service_is_verified_without_reinstall_or_restart(setup):
    service = _service_module(setup)
    assert _install(setup).returncode == 0
    (setup["home"] / "service-installed").unlink()
    revision = _git(setup, service, "rev-parse", "HEAD")
    result = _install(setup, "--update-changed", "--only", "pi-shared,model-gateway",
                      PI_SETUP_INSTALLED_REVISIONS=json.dumps({"model-gateway": revision}))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "not restarting" in result.stdout
    assert not (setup["home"] / "service-installed").exists()
    assert (setup["home"] / "refreshed").exists()
    assert "--module model-gateway" in (setup["home"] / "doctor-args").read_text()


def test_exclusive_updates_do_not_select_recommended_modules(setup):
    _service_module(setup)
    result = _install(setup, "--update-changed", "--only", "pi-shared")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (setup["home"] / "service-installed").exists()
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared"


def test_failed_apply_is_retried_even_when_checkout_already_advanced(setup):
    service = _service_module(setup)
    old = _git(setup, service, "rev-parse", "HEAD")
    (service / "new-code").write_text("changed")
    _git(setup, service, "add", ".")
    _git(setup, service, "commit", "-qm", "next")
    _git(setup, service, "push", "-q", "origin", "main")
    flags = ["--update-changed", "--only", "pi-shared,model-gateway"]
    receipt = json.dumps({"model-gateway": old})
    assert _install(setup, *flags, PI_SETUP_INSTALLED_REVISIONS=receipt, SERVICE_INSTALL_FAIL="1").returncode != 0
    result = _install(setup, *flags, PI_SETUP_INSTALLED_REVISIONS=receipt)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (setup["home"] / "service-installed").exists()


def test_bad_exclusive_selection_fails_before_module_installation(setup):
    result = _install(setup, "--update-changed", "--only", "pi-shared,typo")
    assert result.returncode != 0
    assert not (setup["home"] / "doctor-args").exists()


def test_shell_override_and_commented_source_do_not_execute_rc(setup):
    rc = setup["home"] / "custom rc.zsh"
    original = '# source "$HOME/.pi/generated/pi-launchers.zsh"\nexit 91\n'
    rc.write_text(original)
    result = _install(setup, PI_SETUP_ZSHRC=rc)
    assert result.returncode == 0, result.stdout + result.stderr
    assert rc.read_text() == original
    assert not (setup["home"] / ".zshrc").exists()


@pytest.mark.parametrize("text", ["modules: {}\n", "modules:\n", "not a manifest\n"])
def test_empty_or_malformed_manifest_never_reports_installation_success(setup, text):
    (setup["root"] / "manifest.yaml").write_text(text)
    result = _install(setup)
    assert result.returncode != 0 and "Invalid module manifest" in result.stderr
    assert not (setup["home"] / "doctor-args").exists()
    assert not (setup["home"] / ".zshrc").exists()
