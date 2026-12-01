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
    _exe(origin / "bin/pi-launchers-refresh", '#!/bin/sh\necho refreshed > "$HOME/refreshed"\n')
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


def _browser_module(fx):
    worker = Path(fx["env"]["PI_SETUP_CODE_ROOT"]) / "browser-worker"
    (worker / "scripts").mkdir(parents=True)
    _exe(worker / "install.sh", '''#!/bin/sh
[ "${BROWSER_INSTALL_FAIL:-0}" != 1 ] || exit 7
mkdir -p "$HOME/srv/browser-worker/shared/tokens"
printf 'SYNTHETIC_TOKEN' > "$HOME/srv/browser-worker/shared/tokens/pi-production"
chmod 600 "$HOME/srv/browser-worker/shared/tokens/pi-production"
echo installed > "$HOME/browser-installed"
''')
    _exe(worker / "scripts/browser-worker", '''#!/bin/sh
case "$1" in
 verify) exit 0 ;;
 env) printf 'PORT=8890\\nDATA_DIR=%s/srv/browser-worker/shared\\n' "$HOME" ;;
 *) exit 9 ;;
esac
''')
    (fx["root"] / "lib").mkdir()
    shutil.copy(SETUP_ROOT / "lib/configure_browser_worker.py", fx["root"] / "lib/configure_browser_worker.py")
    _git(fx, worker, "init", "-q", "-b", "main")
    _git(fx, worker, "add", ".")
    _git(fx, worker, "commit", "-qm", "worker fixture")
    origin = fx["root"].parent / "worker-origin.git"
    _git(fx, worker, "clone", "-q", "--bare", str(worker), str(origin))
    _git(fx, worker, "remote", "add", "origin", str(origin))
    _git(fx, worker, "fetch", "-q", "origin")
    manifest = fx["root"] / "manifest.yaml"
    manifest.write_text(manifest.read_text() +
                        f"  browser-worker:\n    repo: {origin}\n    ref: main\n    tier: recommended\n")
    return worker


@pytest.mark.parametrize("flags", [[], ["--minimal", "--with-browser-worker"]])
def test_browser_selection_happens_after_overlay_and_preserves_databricks_web(setup, tmp_path, flags):
    _browser_module(setup)
    overlay = tmp_path / "overlay"
    (overlay / "setup.d").mkdir(parents=True)
    _exe(overlay / "setup.d/60-web.sh", '''#!/bin/sh
mkdir -p "$HOME/.pi/research"
printf '{"websearchMcpUrl":"http://127.0.0.1:8891/mcp","browserWorkerEnabled":false}' > "$HOME/.pi/research/config.json"
''')
    result = _install(setup, *flags, "--overlay", overlay)
    assert result.returncode == 0, result.stdout + result.stderr
    config = json.loads((setup["home"] / ".pi/research/config.json").read_text())
    assert config["browserWorkerEnabled"] is True
    assert config["browserWorkerMcpUrl"] == "http://127.0.0.1:8890/mcp"
    assert config["websearchMcpUrl"] == "http://127.0.0.1:8891/mcp"
    assert "mcpUrl" not in config


def test_minimal_does_not_install_or_select_browser_worker(setup):
    _browser_module(setup)
    result = _install(setup, "--minimal")
    assert result.returncode == 0, result.stderr
    assert not (setup["home"] / "browser-installed").exists()
    assert not (setup["home"] / ".pi/research/config.json").exists()


def test_worker_install_failure_never_selects_client_or_reports_success(setup):
    _browser_module(setup)
    result = _install(setup, BROWSER_INSTALL_FAIL="1")
    assert result.returncode != 0
    assert "browser-worker installer failed" in result.stderr
    assert "Install complete" not in result.stdout
    assert not (setup["home"] / ".pi/research/config.json").exists()


def test_existing_checkout_requires_explicit_update_to_reconcile_exact_pin(setup):
    worker = _browser_module(setup)
    def git(*args):
        return _git(setup, worker, *args)
    old = git("rev-parse", "HEAD")
    (worker / "version").write_text("new")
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
    assert not (setup["home"] / "browser-installed").exists()
    assert not (setup["home"] / ".pi/research/config.json").exists()
    result = _install(setup, "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    assert git("rev-parse", "HEAD") == pin
    assert git("branch", "--show-current") == ""
    # A matching exact pin also works on a normal no-fetch rerun.
    assert _install(setup).returncode == 0


def test_browser_doctor_selection_tracks_only_successfully_installed_modules(setup):
    _browser_module(setup)
    assert _install(setup, "--minimal").returncode == 0
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared"
    assert _install(setup, "--minimal", "--with-browser-worker").returncode == 0
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared --module browser-worker"


def test_browser_checkout_local_work_is_protected_before_client_configuration(setup):
    worker = _browser_module(setup)
    private = worker / "untracked-local-work"
    private.write_text("preserve me")
    result = _install(setup, "--update")
    assert result.returncode != 0 and "local changes" in result.stderr
    assert private.read_text() == "preserve me"
    assert not (setup["home"] / "browser-installed").exists()
    assert not (setup["home"] / ".pi/research/config.json").exists()


def test_unchanged_service_is_verified_without_reinstall_or_restart(setup):
    worker = _browser_module(setup)
    assert _install(setup).returncode == 0
    (setup["home"] / "browser-installed").unlink()
    revision = _git(setup, worker, "rev-parse", "HEAD")
    result = _install(setup, "--update-changed", "--only", "pi-shared,browser-worker",
                      PI_SETUP_INSTALLED_REVISIONS=json.dumps({"browser-worker": revision}))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "not restarting" in result.stdout
    assert not (setup["home"] / "browser-installed").exists()
    assert (setup["home"] / "refreshed").exists()
    assert "--module browser-worker" in (setup["home"] / "doctor-args").read_text()


def test_exclusive_updates_do_not_select_recommended_modules(setup):
    _browser_module(setup)
    result = _install(setup, "--update-changed", "--only", "pi-shared")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (setup["home"] / "browser-installed").exists()
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared"


def test_failed_apply_is_retried_even_when_checkout_already_advanced(setup):
    worker = _browser_module(setup)
    old = _git(setup, worker, "rev-parse", "HEAD")
    (worker / "new-code").write_text("changed")
    _git(setup, worker, "add", ".")
    _git(setup, worker, "commit", "-qm", "next")
    _git(setup, worker, "push", "-q", "origin", "main")
    flags = ["--update-changed", "--only", "pi-shared,browser-worker"]
    receipt = json.dumps({"browser-worker": old})
    assert _install(setup, *flags, PI_SETUP_INSTALLED_REVISIONS=receipt, BROWSER_INSTALL_FAIL="1").returncode != 0
    result = _install(setup, *flags, PI_SETUP_INSTALLED_REVISIONS=receipt)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (setup["home"] / "browser-installed").exists()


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


# browser-worker's repository is private. A wrapper around the real git emulates
# the remote's answer and records the environment every remote operation on it
# sees, proving no credential prompt (terminal, askpass, GCM UI, SSH) can appear.
ACCESS_DENIED = {
    "https-401-no-credentials": "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
    "https-401-rejected": "remote: Invalid username or token. Password authentication is not supported for Git operations.\n"
                          "fatal: Authentication failed for 'https://github.com/o/browser-worker.git/'",
    "https-403": "remote: Permission to o/browser-worker.git denied to someone.\n"
                 "fatal: unable to access 'https://github.com/o/browser-worker.git/': The requested URL returned error: 403",
    "https-404": "remote: Repository not found.\nfatal: repository 'https://github.com/o/browser-worker.git/' not found",
    "ssh-not-found": "ERROR: Repository not found.\nfatal: Could not read from remote repository.\n\n"
                     "Please make sure you have the correct access rights\nand the repository exists.",
    "ssh-publickey": "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.",
}
OTHER_FAILURES = {
    "dns": "fatal: unable to access 'https://github.com/o/browser-worker.git/': Could not resolve host: github.com",
    "ssh-network": "ssh: connect to host github.com port 22: Network is unreachable\nfatal: Could not read from remote repository.",
    "server-500": "fatal: unable to access 'https://github.com/o/browser-worker.git/': The requested URL returned error: 500",
    "host-key": "Host key verification failed.\nfatal: Could not read from remote repository.",
    "proxy-403": "fatal: unable to access 'https://github.com/o/browser-worker.git/': CONNECT tunnel failed, response 403",
    "proxy-407": "fatal: unable to access 'https://github.com/o/browser-worker.git/': CONNECT tunnel failed, response 407",
    "rate-limit-429": "fatal: unable to access 'https://github.com/o/browser-worker.git/': The requested URL returned error: 429",
    "tls": "fatal: unable to access 'https://github.com/o/browser-worker.git/': SSL certificate problem: "
           "unable to get local issuer certificate",
    # A rate-limited or abuse-flagged 403 is not a lack of access.
    "rate-limit-403": "remote: API rate limit exceeded for 192.0.2.1.\n"
                      "fatal: unable to access 'https://github.com/o/browser-worker.git/': The requested URL returned error: 403",
    "abuse-403": "remote: You have triggered an abuse detection mechanism.\n"
                 "fatal: unable to access 'https://github.com/o/browser-worker.git/': The requested URL returned error: 403",
}
SKIPPED = "browser-worker is private and this machine has no access to it; skipped."
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never",
             "GCM_INTERACTIVE": "never", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes", "LC_ALL": "C"}


def _private_worker(fx, *, fresh=True):
    """browser-worker served by a remote that answers FAKE_GIT_DENY when set."""
    worker = _browser_module(fx)
    if fresh:
        shutil.rmtree(worker)
    git = Path(fx["env"]["PATH"]) / "git"
    git.unlink()
    names = " ".join(NO_PROMPT)
    real = shutil.which("git")
    _exe(git, f'''#!/bin/bash
op=
for arg in "$@"; do case "$arg" in ls-remote|clone|fetch) op=$arg; break ;; esac; done
case "$*" in *worker-origin*|*browser-worker*) ;; *) op= ;; esac
if [ -n "$op" ]; then
  line="$op"
  for name in {names}; do line+=$'\\t'"$name=${{!name-UNSET}}"; done
  printf '%s\\n' "$line" >> "$HOME/git-remote-ops"
  # FAKE_GIT_LOCAL_AUTH: only a repo-local http.extraHeader (git -C <checkout>) is accepted.
  if [ -n "${{FAKE_GIT_LOCAL_AUTH:-}}" ] && [ "$1" = -C ] \\
      && [ -n "$({real} -C "$2" config --get http.extraHeader)" ]; then :
  elif [ -n "${{FAKE_GIT_DENY:-}}" ]; then printf '%s\\n' "$FAKE_GIT_DENY" >&2; exit 128; fi
fi
exec {real} "$@"
''')
    # Prompts would otherwise be possible: the installer must disable them itself.
    fx["env"] = {k: v for k, v in fx["env"].items() if k != "GIT_TERMINAL_PROMPT"}
    fx["env"].update(GIT_ASKPASS="/must/not/run-askpass", SSH_ASKPASS="/must/not/run-askpass")
    return worker


def _remote_ops(fx):
    path = fx["home"] / "git-remote-ops"
    return [dict(item.split("=", 1) for item in line.split("\t")[1:]) | {"op": line.split("\t")[0]}
            for line in path.read_text().splitlines()] if path.exists() else []


def _assert_never_prompts(fx):
    ops = _remote_ops(fx)
    assert ops
    for op in ops:
        assert {k: op[k] for k in NO_PROMPT} == NO_PROMPT, op
    return [op["op"] for op in ops]


@pytest.mark.parametrize("message", ACCESS_DENIED.values(), ids=ACCESS_DENIED.keys())
def test_private_worker_without_access_is_skipped_with_a_warning(setup, tmp_path, message):
    _private_worker(setup)
    unavailable = tmp_path / "unavailable"
    unavailable.touch()
    result = _install(setup, FAKE_GIT_DENY=message, PI_SETUP_UNAVAILABLE_FILE=unavailable)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.count(SKIPPED) == 1
    assert "browser_fetch/browser_inspect won't be available; web_search/web_fetch are separate." in result.stderr
    assert "Selected module checks passed" in result.stdout
    assert unavailable.read_text() == "browser-worker\n"
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared --unavailable browser-worker"
    assert not (Path(setup["env"]["PI_SETUP_CODE_ROOT"]) / "browser-worker").exists()
    assert not (setup["home"] / "browser-installed").exists()
    assert not (setup["home"] / ".pi/research/config.json").exists()
    assert _assert_never_prompts(setup) == ["ls-remote"]  # probed only; no clone attempted


@pytest.mark.parametrize("message", OTHER_FAILURES.values(), ids=OTHER_FAILURES.keys())
def test_other_worker_clone_failures_still_fail(setup, message):
    _private_worker(setup)
    result = _install(setup, FAKE_GIT_DENY=message)
    assert result.returncode != 0
    assert "browser-worker clone failed" in result.stderr
    assert "skipped" not in result.stderr
    assert not (setup["home"] / "doctor-args").exists()
    assert not (setup["home"] / ".pi/research/config.json").exists()
    assert _assert_never_prompts(setup) == ["ls-remote", "clone"]


def test_worker_with_access_installs_as_before_without_prompts(setup):
    _private_worker(setup)
    result = _install(setup)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" not in result.stderr
    assert (setup["home"] / "browser-installed").exists()
    assert json.loads((setup["home"] / ".pi/research/config.json").read_text())["browserWorkerEnabled"] is True
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared --module browser-worker"
    assert _assert_never_prompts(setup) == ["ls-remote", "clone"]


def test_custom_ssh_command_is_respected(setup):
    _private_worker(setup)
    result = _install(setup, GIT_SSH_COMMAND="ssh -i /custom/key")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [op["GIT_SSH_COMMAND"] for op in _remote_ops(setup)] == ["ssh -i /custom/key"] * 2


def test_later_run_with_access_installs_skipped_worker(setup):
    _private_worker(setup)
    assert _install(setup, FAKE_GIT_DENY=ACCESS_DENIED["https-404"]).returncode == 0
    assert not (setup["home"] / "browser-installed").exists()
    result = _install(setup)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" not in result.stderr
    assert (setup["home"] / "browser-installed").exists()
    assert (setup["home"] / ".pi/research/config.json").exists()
    assert "--module browser-worker" in (setup["home"] / "doctor-args").read_text()


@pytest.mark.parametrize("flags", [["--update"], ["--update-changed", "--only", "pi-shared,browser-worker"]])
def test_update_keeps_installed_worker_when_its_remote_became_private(setup, flags):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    installed = _git(setup, worker, "rev-parse", "HEAD")
    (setup["home"] / "browser-installed").unlink()
    config = (setup["home"] / ".pi/research/config.json").read_text()
    # A newer pin the checkout cannot fetch must not break the installed version.
    manifest = setup["root"] / "manifest.yaml"
    manifest.write_text(manifest.read_text().replace("ref: main\n    tier: recommended", f"ref: {'f' * 40}\n    tier: recommended"))
    (setup["home"] / "git-remote-ops").unlink(missing_ok=True)
    reported = setup["home"] / "unavailable"
    reported.touch()
    receipt = json.dumps({"browser-worker": installed})
    result = _install(setup, *flags, FAKE_GIT_DENY=ACCESS_DENIED["https-401-no-credentials"],
                      PI_SETUP_INSTALLED_REVISIONS=receipt, PI_SETUP_RECORDED_REVISIONS=receipt,
                      PI_SETUP_UNAVAILABLE_FILE=reported)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"kept the installed version {installed[:7]} without updating it." in result.stderr
    assert "reinstall" not in result.stderr  # nothing forced one
    assert reported.read_text() == "kept browser-worker\n"  # distinct from a never-installed skip
    assert _git(setup, worker, "rev-parse", "HEAD") == installed
    assert not (setup["home"] / "browser-installed").exists()  # not reinstalled or restarted
    assert (setup["home"] / ".pi/research/config.json").read_text() == config
    assert "--module browser-worker" in (setup["home"] / "doctor-args").read_text()
    assert _assert_never_prompts(setup) == ["ls-remote"]  # no fetch attempted


@pytest.mark.parametrize("message", OTHER_FAILURES.values(), ids=OTHER_FAILURES.keys())
def test_update_other_worker_fetch_failures_still_fail(setup, message):
    _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    result = _install(setup, "--update", FAKE_GIT_DENY=message)
    assert result.returncode != 0
    assert "browser-worker fetch failed" in result.stderr and "kept" not in result.stderr


@pytest.mark.parametrize("problem", ["local-changes", "origin-mismatch", "local-commits",
                                     "older-upstream", "local-tag"])
def test_update_checkout_problems_fail_even_when_remote_is_private(setup, problem):
    worker = _private_worker(setup, fresh=False)
    if problem == "older-upstream":
        (worker / "newer").write_text("newer")
        _git(setup, worker, "add", ".")
        _git(setup, worker, "commit", "-qm", "newer upstream")
        _git(setup, worker, "push", "-q", "origin", "main")
    assert _install(setup).returncode == 0
    installed = _git(setup, worker, "rev-parse", "HEAD")
    expected = {"local-changes": "local changes", "origin-mismatch": "origin does not match",
                "local-commits": "local commits not on its remote",
                "older-upstream": f"not the installed {installed[:7]}",
                "local-tag": f"not the installed {installed[:7]}"}[problem]
    if problem == "older-upstream":
        # Upstream code, but not the revision that was installed.
        _git(setup, worker, "checkout", "-q", "--detach", "HEAD~1")
    elif problem == "local-tag":
        (worker / "tagged").write_text("tagged")
        _git(setup, worker, "add", ".")
        _git(setup, worker, "commit", "-qm", "local commit")
        _git(setup, worker, "tag", "local-tag")
    elif problem == "local-changes":
        (worker / "local-work").write_text("keep")
    elif problem == "origin-mismatch":
        _git(setup, worker, "remote", "set-url", "origin", str(worker.parent / "elsewhere.git"))
    else:
        (worker / "ahead").write_text("ahead")
        _git(setup, worker, "add", ".")
        _git(setup, worker, "commit", "-qm", "local commit")
    head = _git(setup, worker, "rev-parse", "HEAD")
    result = _install(setup, "--update", FAKE_GIT_DENY=ACCESS_DENIED["https-404"],
                      PI_SETUP_RECORDED_REVISIONS=json.dumps({"browser-worker": installed}))
    assert result.returncode != 0
    assert expected in result.stderr, result.stderr
    assert "kept" not in result.stderr and "skipped" not in result.stderr
    assert _git(setup, worker, "rev-parse", "HEAD") == head


# The failed-apply retry from pi-shared update (no unchanged-skip baseline) and
# setup --update (no baseline variable at all) compare with the recorded revision.
@pytest.mark.parametrize("flags, retry_env", [
    (["--update-changed", "--only", "pi-shared,browser-worker"], {"PI_SETUP_INSTALLED_REVISIONS": "{}"}),
    (["--update"], {}),
], ids=["update-retry", "setup-update"])
def test_retry_without_access_never_reports_an_uninstalled_checkout_as_kept(setup, tmp_path, flags, retry_env):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    old = _git(setup, worker, "rev-parse", "HEAD")
    other = tmp_path / "other"
    _git(setup, tmp_path, "clone", "-q", _git(setup, worker, "remote", "get-url", "origin"), str(other))
    (other / "next").write_text("next")
    _git(setup, other, "add", ".")
    _git(setup, other, "commit", "-qm", "next")
    _git(setup, other, "push", "-q", "origin", "main")
    new = _git(setup, other, "rev-parse", "HEAD")
    (setup["home"] / "browser-installed").unlink()
    recorded = {"PI_SETUP_RECORDED_REVISIONS": json.dumps({"browser-worker": old})}
    # With access the checkout advances, then the worker installer fails.
    failed = _install(setup, *flags, PI_SETUP_INSTALLED_REVISIONS=json.dumps({"browser-worker": old}),
                      BROWSER_INSTALL_FAIL="1", **recorded)
    assert failed.returncode != 0 and _git(setup, worker, "rev-parse", "HEAD") == new
    reported = tmp_path / "reported"
    reported.touch()
    result = _install(setup, *flags, FAKE_GIT_DENY=ACCESS_DENIED["https-404"],
                      PI_SETUP_UNAVAILABLE_FILE=reported, **retry_env, **recorded)
    assert result.returncode != 0
    assert f"is at {new[:7]}, not the installed {old[:7]}" in result.stderr, result.stderr
    assert "kept" not in result.stderr and reported.read_text() == ""
    # Once access returns, the retry installs the new revision.
    result = _install(setup, *flags, **retry_env, **recorded)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (setup["home"] / "browser-installed").exists()


def test_checkout_without_a_recorded_installation_is_never_reported_as_kept(setup):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    head = _git(setup, worker, "rev-parse", "HEAD")
    result = _install(setup, "--update", FAKE_GIT_DENY=ACCESS_DENIED["https-404"],
                      PI_SETUP_RECORDED_REVISIONS=json.dumps({"pi-shared": "a" * 40}))
    assert result.returncode != 0
    assert f"is at {head[:7]}, which has no recorded successful installation" in result.stderr, result.stderr
    assert "kept" not in result.stderr


def test_kept_worker_says_its_forced_reinstall_did_not_happen(setup, tmp_path):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    installed = _git(setup, worker, "rev-parse", "HEAD")
    (setup["home"] / "browser-installed").unlink()
    reported = tmp_path / "reported"
    reported.touch()
    # pi-shared clears the unchanged-skip baseline after a runtime change.
    result = _install(setup, "--update-changed", "--only", "pi-shared,browser-worker",
                      FAKE_GIT_DENY=ACCESS_DENIED["https-404"], PI_SETUP_INSTALLED_REVISIONS="{}",
                      PI_SETUP_RECORDED_REVISIONS=json.dumps({"browser-worker": installed}),
                      PI_SETUP_UNAVAILABLE_FILE=reported)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"kept the installed version {installed[:7]}" in result.stderr
    assert "also needed a reinstall (changed runtime or a failed earlier update) that did not happen" in result.stderr
    assert reported.read_text() == "kept browser-worker\n"  # recorded as not_updated
    assert not (setup["home"] / "browser-installed").exists()


def test_minimal_never_probes_the_private_worker(setup):
    _private_worker(setup)
    result = _install(setup, "--minimal", FAKE_GIT_DENY=ACCESS_DENIED["https-404"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" not in result.stderr
    assert _remote_ops(setup) == []
    assert (setup["home"] / "doctor-args").read_text().strip() == "--module pi-shared"


def _compact(fx, tmp_path):
    fakebin = Path(fx["env"]["PATH"])
    for name in ("mktemp", "cat", "rm"):
        if not (fakebin / name).exists():
            (fakebin / name).symlink_to(shutil.which(name))
    temp = tmp_path / "tmp"
    temp.mkdir(exist_ok=True)
    return {"PI_SETUP_VERBOSE": "0", "TMPDIR": temp}


@pytest.mark.parametrize("message, reason", [
    (ACCESS_DENIED["https-404"], "remote: Repository not found."),
    (ACCESS_DENIED["https-401-no-credentials"],
     "fatal: could not read Username for 'https://github.com': terminal prompts disabled"),
    ("remote: Invalid username or token.  \nfatal: Authentication failed for 'https://github.com/o/browser-worker.git/'",
     "remote: Invalid username or token."),
    ("fatal: Authentication failed for 'https://someone:SECRET-TOKEN@github.com/o/browser-worker.git/'",
     "fatal: Authentication failed for 'https://github.com/o/browser-worker.git/'"),
    # The SSH denial itself, not the generic fatal: line after it.
    (ACCESS_DENIED["ssh-publickey"], "git@github.com: Permission denied (publickey)."),
    # The server's text cannot drive the terminal.
    ("remote: \x1b[31mRepository not found.\x1b]0;title\x07\t\nfatal: repository 'x' not found",
     "remote: [31mRepository not found.]0;title"),
])
def test_compact_skip_warning_names_gits_reason_on_one_line(setup, tmp_path, message, reason):
    _private_worker(setup)
    result = _install(setup, FAKE_GIT_DENY=message, **_compact(setup, tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    warning = next(line for line in result.stderr.splitlines() if SKIPPED in line)
    assert warning.endswith(f"Run `pi-shared setup --without-browser` to stop trying. (git: {reason})"), warning
    assert "SECRET" not in result.stdout + result.stderr


def test_compact_kept_warning_names_gits_reason(setup, tmp_path):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    recorded = json.dumps({"browser-worker": _git(setup, worker, "rev-parse", "HEAD")})
    result = _install(setup, "--update", FAKE_GIT_DENY=ACCESS_DENIED["https-404"],
                      PI_SETUP_RECORDED_REVISIONS=recorded, **_compact(setup, tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "without updating it. (git: remote: Repository not found.)" in result.stderr


def test_existing_checkout_probe_uses_its_repo_local_git_config(setup):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    # Credentials configured only in the checkout (here an extra header) grant access.
    _git(setup, worker, "config", "http.extraHeader", "Authorization: Bearer local")
    (setup["home"] / "git-remote-ops").unlink(missing_ok=True)
    result = _install(setup, "--update", FAKE_GIT_DENY=ACCESS_DENIED["https-404"], FAKE_GIT_LOCAL_AUTH="1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "kept" not in result.stderr and "skipped" not in result.stderr
    assert [op["op"] for op in _remote_ops(setup)] == ["ls-remote", "fetch"]
    assert (setup["home"] / "browser-installed").exists()


def test_existing_checkout_core_ssh_command_is_respected(setup):
    worker = _private_worker(setup, fresh=False)
    assert _install(setup).returncode == 0
    _git(setup, worker, "config", "core.sshCommand", "ssh -i /checkout/key")
    (setup["home"] / "git-remote-ops").unlink(missing_ok=True)
    result = _install(setup, "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    ops = _remote_ops(setup)
    assert [op["op"] for op in ops] == ["ls-remote", "fetch"]
    # Not overridden by the installer's BatchMode GIT_SSH_COMMAND; prompts stay disabled.
    assert all(op["GIT_SSH_COMMAND"] == "UNSET" and op["GIT_TERMINAL_PROMPT"] == "0" for op in ops), ops


def test_git_ssh_is_respected(setup):
    _private_worker(setup)
    result = _install(setup, GIT_SSH="/custom/ssh-wrapper")
    assert result.returncode == 0, result.stdout + result.stderr
    ops = _remote_ops(setup)
    assert [op["op"] for op in ops] == ["ls-remote", "clone"]
    assert all(op["GIT_SSH_COMMAND"] == "UNSET" and op["GCM_INTERACTIVE"] == "never" for op in ops), ops
