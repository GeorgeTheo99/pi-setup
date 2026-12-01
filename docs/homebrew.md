# Homebrew distribution: pi-shared

`pi-shared` is the public package and command name. `pi-setup` remains the source
of installation orchestration; `pi-shared` remains the independent shared-resource
repository. The companion
[`GeorgeTheo99/homebrew-tap`](https://github.com/GeorgeTheo99/homebrew-tap) owns
stable source archive/checksum pins and the macOS Homebrew package CI.
**Publication is a separate approval/release step.** Maintainers must publish
source/tap refs and pass that CI before promoting a new package release.

## Installation contract

The stable tap pins a source release archive and its SHA-256. Development
installation adds `--HEAD`. Review
[the formula](https://github.com/GeorgeTheo99/homebrew-tap/blob/main/Formula/pi-shared.rb)
and its source before granting trust. The first command persistently trusts only
this formula, including future revisions—not the entire tap. On older Homebrew
versions without `brew trust`, omit that first command. For stable installation:

```bash
brew trust --formula georgetheo99/tap/pi-shared
brew install georgetheo99/tap/pi-shared
pi-shared setup
pi
```

Homebrew owns the orchestration code and a pinned Pi npm runtime. It installs
Node, Python, uv and Git; npm uses `runtime/package-lock.json` and disables
lifecycle scripts. It does not execute the module installer, edit HOME, register
services, ask for credentials or download LLM weights during `brew install`.
An existing `pi` binary must be reconciled explicitly if Homebrew reports a link
conflict; never use `brew link --overwrite` blindly.

The command can also run from a trusted source checkout without Homebrew:

```bash
./bin/pi-shared setup --mode later --without-browser --plan
```

Source users must already have the prerequisites listed in the README. The
Homebrew-owned Pi runtime is not installed by this source command.

## Runtime promotion policy

The public package ships **one exact Pi runtime**, currently **1.5.0**. The
setup CLI can advance independently while that runtime stays pinned. There are
no runtime channels, dynamic npm-version selection, or automatic fallbacks.

Runtime releases follow availability through the maintainer's required approved
npm registry, not upstream npm's publication schedule. Before changing the pin:

1. Review the exact runtime and full dependency snapshot; update the manifest,
   lockfile and `tests/test_runtime_pin.py` together, without floating ranges.
2. Install that lockset through the required registry in a disposable directory
   with a **fresh npm cache** and lifecycle scripts disabled. Record the registry,
   timestamp, Node/npm/platform, lock digest and actual installed versions;
   inspect optional-package omissions. Metadata, a dry run or a warm cache is
   not sufficient evidence of installability.
3. Run the setup tests and real shared-profile smoke against that runtime, plus
   downstream extension compatibility checks where applicable.
4. Publish only after review and approval, then pin the verified source archive
   in the companion tap. Registry acceptance is time-specific, not a blanket
   security approval or a guarantee that future downloads will succeed.

Use the existing generic `HOMEBREW_NPM_REGISTRY` setting; organization-specific
registry URLs and credentials stay outside the public package. Never bypass a
registry denial or rewrite the lockfile during installation. If the required
registry still blocks the proposed runtime or its dependencies, keep the current
pin and defer that runtime release. Security revocations require reassessment,
not an automatic downgrade to an arbitrary older version.

## Homebrew trust errors

If installation refuses to load `georgetheo99/tap/pi-shared` from an untrusted
tap, first review [the formula and its source](https://github.com/GeorgeTheo99/homebrew-tap/blob/main/Formula/pi-shared.rb).
If you trust this package, explicitly trust only the formula and retry:

```bash
brew trust --formula georgetheo99/tap/pi-shared
brew install georgetheo99/tap/pi-shared
pi-shared setup
```

`brew trust --formula` accepts the fully qualified name before the tap exists;
run it before retrying installation even if `brew tap` itself failed. A separate
`brew tap` is unnecessary. This is persistent permission to load this formula,
including future revisions, not a checksum verification or trust grant for the
entire tap. Do not disable Homebrew's trust checks globally.

On Homebrew 6.0.22, tap validation catches formula-load failures across simulated
platforms. Trust rejections can therefore produce repeated `Invalid formula`
messages followed by `Cannot tap georgetheo99/tap: invalid syntax in tap!`.
When the preceding error is an untrusted-tap rejection, the final message is not
evidence of invalid Ruby syntax or platform incompatibility. Failed tap
validation may remove the newly cloned tap; formula-scoped trust can still be
recorded before the next install attempt.

If a different error remains after granting trust, investigate that error rather
than trusting the whole tap.

## Setup choices

**CLI-first (0.1.17+):** normal setup resolves flags and saved/default
settings, prints the plan, and asks only for final approval. The 0.1.18+
focused remote flow also collects missing endpoint/key-file references on a
normal interactive terminal (see below). Other missing required inputs fail with
actionable flag guidance. `--guided` explicitly opts into
arrow-key menus for unspecified model access, browser, Omnigent, recovery, and
search choices. Space toggles model-access additions in one checklist; Enter
advances, Escape cancels. Explicit flags skip their questions. Reruns preserve
owned services; they are not an uninstall workflow. Defaults remain unchanged.
Browser rows below describe defaults, not mandatory installs. browser-worker's
repository is private: it is installed when this machine has access to it, and
otherwise skipped with a warning while the rest of setup completes. Package 0.1.16
used the typed questionnaire; update to 0.1.17 or newer for this flow.

| Choice | What setup selects | What still requires user configuration |
|---|---|---|
| Direct (0.1.8+) | Shared resources and browser-worker; native Pi providers, no gateway/oMLX | Native Pi `/login` or supported key and `/model`; inference remains untested |
| Cloud | Shared resources, gateway, browser-worker (gateway-enabled) | Gateway provider onboarding; native Pi auth is separate |
| Local | Same gateway-enabled modules; oMLX existing/install/guidance choice | Model selection/download, reviewed Pi/gateway route, actual inference test |
| Both | Gateway-enabled cloud and local choices | Both sets of model configuration |
| Later | Shared resources and browser-worker | Model/provider setup later |
| Existing gateway | Shared resources and browser-worker; direct remote catalog connection, no local gateway/oMLX | Existing endpoint and private client key file; inference remains untested |

`--with-omnigent` optionally requires Omnigent native-Pi prerequisites and the
standard Pi profile. It does not install Omnigent, launch its server/session, or
run inference. The choice is saved for subsequent `update`/`status` checks;
`pi-shared status --require-omnigent` requests a one-time check without changing
saved choices. Existing receipts without this field retain the default off.
See the [compatibility scope and validation](omnigent-compatibility.md).

```bash
pi-shared setup --mode cloud --with-omnigent --plan
pi-shared setup --mode cloud --with-omnigent
```

`--without-browser` omits browser-worker and its Chromium download. Without
access to browser-worker's private repository, setup skips it with a warning
(Git's own credential prompts are disabled) and keeps it selected: a later
`setup` or `update` installs it once access exists, and `status` reports it as
skipped; `setup --without-browser` then deselects it. This does
not install the separate private `app_*` browser binaries: those are an optional
Pi browser-capture prerequisite. Other optional features, such as PowerPoint
preview (LibreOffice and Poppler), remain separately installed.

Normal terminal setup ends with one `y/N` confirmation. Guided approval is a
keyboard menu defaulting to Cancel. EOF, Ctrl-C, or declining approval stops
setup; completed actions are never claimed to have been rolled back.
Non-interactive use requires `--yes`; omitted model choices reuse the receipt or
default to direct on fresh installs. `--guided --yes` is rejected. A read-only
`--plan` bypasses even `--guided` and performs no provisioning, executable
probes, credential reads, network calls, or state writes. Guided menus require
interactive stdin/stdout, `TERM`, Python curses, and enough screen space; use
flags instead on unsupported terminals.

```bash
pi-shared setup --mode cloud --plan
pi-shared setup --mode cloud --yes
pi-shared setup --mode later --without-browser --yes
pi-shared setup --local
pi-shared setup --mode both --omlx guide --recovery guide --plan
```

Writable modules live under `~/.local/share/pi-shared/modules`, outside the
Homebrew Cellar. `PI_SETUP_CODE_ROOT` overrides that location for both setup and
the receipt. Existing checkouts must satisfy the original installer's exact
origin/ref/clean-worktree rules. No developer checkout is silently adopted,
reset, overwritten or replaced. Selection is additive: skipping a module does
not stop or uninstall an earlier selection. For this reason, existing-gateway
setup refuses a receipt with a previously selected local gateway/oMLX; reconcile
that installation manually before switching. A saved external connection cannot
silently be dropped by selecting another mode.

### Direct native providers

Starting with **0.1.15** and the matching shared module, model access is additive:
`pi-shared setup --with model-gateway` adds a gateway to the default direct route;
`--with direct` adds direct to a saved gateway setup. Repeat `--with` for explicit
combinations. `--with existing-gateway` supports direct plus one remote gateway;
`--with omlx` also selects the local gateway, with installation still requiring
`--omlx install`. Local and remote gateways cannot coexist in one configuration.
Plain setup reruns preserve saved modules and choices. Defaults/authentication are
preserved; generated gateway models use their dedicated profile. Preview with
`--plan`. See the [composition table](../README.md#composable-model-access-0115).

`pi-shared setup --mode direct` requires **Homebrew 0.1.8 or newer** and matching
shared-module direct-only support. Run `pi-shared update` first on existing
installations. Test development changes with isolated paths/profiles; do not
point production profiles at development branches.

```bash
pi-shared setup --mode direct --plan
pi-shared setup --mode direct --without-browser --plan
```

After reviewing the plan, `--yes` applies the selected modules. Browser selection,
search opt-in and Omnigent prerequisites are unchanged. Direct mode adds no
model-gateway or oMLX, reads no gateway catalog, and creates no gateway profile
or generated gateway `models.json`. It leaves native Pi authentication/model
settings with Pi: `/login`, `/model`, or `pi --provider <provider> --model <model-id>`.
The existing OpenAI preset is the only bundled direct-provider shortcut; use
stock Pi for other native providers. `PI_SHARED_DIRECT_LAUNCHERS=0` disables the
shortcut without disabling native provider support.

The receipt persists `PI_SHARED_DIRECT_ONLY=1`. Setup reruns retain omitted
custom module/profile/CLI paths, direct-shortcut choices and optional modules.
Update retains the saved policy regardless
of calling-shell overrides, and status checks it offline. Generated metadata must
contain only `--direct-only --shared-dir <path>` and one direct-shortcut flag:
older shared versions cannot silently ignore the policy and report completion.
Direct mode requires nonempty `PI_SHARED_CLI_OUT` and rejects
`PI_SHARED_BOOTSTRAP_LAUNCHERS=0` before installation.

A prior local/remote gateway or oMLX receipt, even incomplete, blocks exclusive
`--mode direct` setup before mutation. Use additive `--with direct` instead.
Likewise, add a gateway with `--with model-gateway`, not an exclusive mode switch.
No services, credentials or existing gateway
configuration are removed; this is not a migration tool. Setup/status do not
verify native provider authentication or inference.

### Existing remote gateway

Available in Homebrew package 0.1.7 or newer with the updated shared module.
Use `pi-shared update` to update an existing managed installation before
selecting this mode. The focused flow and safe-prefix support below require
package 0.1.18+ and updated shared `pi-gateway` resources; do not
point production profiles at development checkouts.

```bash
pi-shared setup --with existing-gateway # terminal: endpoint → key-file → approval
pi-shared setup \
  --gateway-url https://gateway.example \
  --gateway-key-file "$HOME/.config/model-gateway/client.key" --plan
# Replace --plan with --yes after review.
```

`--gateway-url` implies additive `--with existing-gateway` before component
collection, preserving saved direct access. It rejects other explicit `--mode`
values and local gateway/oMLX access; use `--with direct` for composition.
`--mode existing-gateway` remains a gateway-only fresh topology shortcut.
On a normal interactive input/output terminal, any of these remote selectors
collects missing endpoint/key-file references using plain input, without
requiring curses or `--guided`. The order is endpoint, key-file, optional HTTP
consent, then plan approval. Guided remote selection also preserves native
providers without a second provider question and skips unrelated browser,
Omnigent, search, and recovery questions, resolving saved/default choices and
honoring explicit flags. `--yes`, `--plan`, and non-TTY use never prompt;
missing inputs require explicit flags or a saved connection.

Supply an existing absolute key-file path: regular, non-symlink, owned by you,
mode `0600`. Setup never accepts a literal credential argument, provisions a
key, or puts its contents in the receipt. HTTPS is the default safety boundary.
HTTP requires a numeric private/Tailscale IP and explicit `--allow-private-http`,
saved consent for the same normalized endpoint, or the focused consent prompt.
Consent is not assumed or transferred to a different endpoint; hostnames require
HTTPS. Trust the endpoint before sending it your client key without TLS.

Reverse-proxy prefixes such as `/model-gateway` are retained. Normalize by
removing at most one trailing slash, then an optional terminal `/v1`. Every
prefix segment must match `[A-Za-z0-9._~-]+`, except segments exactly `.` or `..`.
Reject repeated slashes (including trailing `//`), percent encoding, backslashes,
whitespace, credentials, queries, fragments, and ambiguous repeated terminal
`/v1/v1` suffixes (which would normalize differently on a rerun).

Approval names the endpoint/key-file reference and authorizes only authenticated
catalog discovery (`GET <base-path>/v1/models/canonical`), not inference. The shared
`pi-gateway connect` helper configures the existing managed CLI/model outputs
after bootstrap, respecting `PI_SHARED_CLI_OUT`. No local model-gateway/oMLX is
installed or started; no remote service operations or federation are performed.
Browser-worker remains selected unless `--without-browser` is given (installed
when this machine has access to its private repository, otherwise skipped with a warning).

A failed connection leaves the receipt incomplete. Rerun setup in
`existing-gateway` mode to retry or explicitly refresh the catalog; saved
endpoint/key-file/HTTP choices and custom paths are retained when omitted.
Optional module flags still follow normal setup selection rules. Use
`pi-shared update` for routine maintenance: it retains the connection, runs
`pi-gateway check` offline, then `pi-gateway sync`: one authenticated catalog
read that applies added/removed models and warns about a rejected (rotated/retired)
key or an unreachable gateway, keeping the saved catalog on failure. `pi` launches
also refresh the catalog in the background at most every 15 minutes. Status runs
the check and a read-only `pi-gateway probe` and exits nonzero when the gateway
rejects the key; neither tests inference.

## Unified `pi` CLI before model configuration

Fresh setups write no `~/.zshrc`: the packaged `pi` command is the entry point
and needs no shell startup wiring. Until a setup receipt exists, `pi` runs stock
Pi unchanged; afterwards it transparently routes configured model aliases through
the trusted shared launcher, and otherwise still behaves as stock Pi. The alias
catalog lives in `~/.pi/launcher.json` (override with `PI_LAUNCHER_CONFIG`):

```bash
pi models                # grouped model aliases (package 0.1.9+ and updated module)
pi models --cloud --json  # filtered structured output
pi --launcher-list       # legacy tab-separated alias/route output
pi --launcher-check      # read-only, offline validation; no provider calls
pi --launcher-refresh    # regenerate the config offline from its metadata
pi --launcher-help       # all launcher subcommands
pi <alias>               # launch that route on demand
pi -- <prompt>           # bypass aliases; pi list stays the stock command
```

The trusted shared `lib/pi-launcher-capabilities.json` declares `modelsCommand: 1`
so the package can delegate `models` and all its options unchanged. Older shared
modules keep legacy list/help translation and refuse new flags with update
guidance. No shared launcher means an actionable setup error, never a stock model
prompt. Run `pi-shared update` to update both layers; a module-only update cannot
change the old Homebrew 0.1.8 bootstrap's unconditional translation.

Aliases resolve from the current config on every `pi <alias>` invocation, so
newly added shortcuts appear and removed ones disappear with no regeneration
step, no new shell, and no shell functions. None of the launcher commands upgrade
software, contact models, or start services. Existing generated direct-launcher
choices and explicit `PI_SHARED_DIRECT_LAUNCHERS=0` opt-outs survive reruns.

For gateway-enabled setup, until the alias export is configured,
`pi --launcher-list` is empty and no placeholder `models.json` is written. The
future gateway profile is wired in advance. Direct mode deliberately
skips that profile/catalog wiring and lists only enabled native shortcuts.
pi-shared may add missing `openai-codex` max-context overrides to the native
profile's `models.json`; existing overrides, API-provider settings, and auth
remain untouched. `pi openai --set-context=standard|max` explicitly changes all
six reviewed Codex contexts in the selected native profile for future sessions;
updates preserve either saved mode. Configure the gateway to export the alias catalog to `cli_file`
(default `~/.pi/launcher.json`), then run `pi --launcher-refresh`. Direct Pi
`/login` alone does not create gateway aliases. Missing or invalid input never
replaces a configured launcher with an empty list.

Setup always opts into the unified CLI with `PI_SHARED_CLI_OUT=~/.pi/launcher.json`
(and requests management bootstrap with `PI_SHARED_BOOTSTRAP_LAUNCHERS=1`; set it
to `0` to opt out, except in direct mode where bootstrap is required). The bootstrap `bin/pi` receives ordinary Pi argv with no extra
transport separator, and reads the stock runtime from `PI_UPSTREAM_BIN` (an
absolute stock executable set by the Homebrew wrapper); a sibling `pi-upstream`
exposes the stock CLI directly. `--launcher-check`/`--launcher-refresh` are
read-only/offline and need no stock runtime. Status remembers whether the CLI was
selected and validates it without requiring nonexistent gateway models.
`--require-catalog` on the underlying doctor remains strict. Legacy
`pi-launchers.zsh` metadata is still syntax-checked and reported as migratable,
but shell wiring is no longer required.

For backward compatibility the installer still *removes* any recognized legacy
launcher block or source line it previously added to `~/.zshrc`, keeping a
private backup; it never writes or sources a shell rc. `PI_SETUP_NO_SHELL_RC=1`
skips that cleanup, and custom/opted-out shells are honored. `pi-shared update`
updates the owning Homebrew package and selected writable modules;
`pi-shared update --modules-only` intentionally skips the packaged Pi runtime.

## oMLX: optional, never an implicit model download

Setup offers three actions:

- **Existing:** explicitly supply a numeric loopback OpenAI base URL. Query only
  `/v1/models`, with bounded responses, no redirects/proxies, no credentials and
  no inference. Do not change its process manager, configuration or models.
- **Install:** Apple Silicon/macOS 15+ only. Show total RAM and free disk, refuse
  an existing oMLX executable/settings/known service or an occupied default
  port, and use the upstream Homebrew tap and service. Wait for model discovery
  before declaring that startup check passed. Failure leaves the setup receipt
  incomplete and reports that the requested service was not stopped.
- **Guide:** do not install or start oMLX. Show its official installation and
  model-management documentation. This is the non-interactive default.

```bash
pi-shared setup --mode local --omlx existing \
  --omlx-url http://127.0.0.1:8000/v1 --yes
# Only for a new installation; never adopts an existing uv/app/launchd server:
pi-shared setup --mode local --omlx install --yes
```

Fresh oMLX installation delegates to upstream:

```bash
brew tap jundot/omlx https://github.com/jundot/omlx
brew install jundot/omlx/omlx
brew services start jundot/omlx/omlx
```

Source: upstream [formula](https://github.com/jundot/omlx/blob/main/Formula/omlx.rb)
and [documentation](https://github.com/jundot/omlx). Its installer may download
substantial Python/audio dependencies. No LLM weights are requested by this
wrapper. Fresh upstream defaults are loopback port 8000, models at
`~/.omlx/models`, and model management at `http://127.0.0.1:8000/admin`.

Choose model files in oMLX only after reviewing their download size and memory
requirements. Total physical RAM is not available RAM; context and caches also
consume memory. Setup makes no universal model-fit promise and does not pick a
model on your behalf. Configure a reviewed Pi/gateway route with exact model
ID and verified limits, then test an actual response. **The gateway's cloud
onboarding generator requires HTTPS and must not be used for a local HTTP
endpoint.** Automatic local route generation is not part of this release.
Authenticated/remote **oMLX** discovery remains manual; never embed keys in URLs.
The separate existing-gateway mode above connects to an already-configured
model-gateway, not directly to oMLX.

## Search and recovery

Search is opt-in. The optional `--guided` flow offers local Brave search, an
existing compatible MCP endpoint, or skipping provisioning. It explains key acquisition
and accepts hidden input or an existing private key file. No secrets are written
until the final plan is approved; receipts/config contain only paths, not keys.
Fresh local data lives outside the module checkout, so no pre-clone is needed.

```bash
pi-shared setup --search local --brave-key-file /absolute/private/brave.key --plan
pi-shared setup --search existing --search-url https://search.example/mcp --plan
# Optional existing-server authentication: --search-key-file /absolute/private/broker.key
# Optional local Decodo fetch fallback: --decodo-key-file /absolute/private/decodo.key
# Review, then replace --plan with --yes. Plans never read keys or contact servers.
```

`--search-port` selects a local port; saved local service settings are retained.
`--with-search` keeps compatibility with previously pre-provisioned installs.
Older packaged releases and direct `install.sh` use still require provisioning
`data/brave_key` (0600, parent 0700) per the search module README first.

Existing servers must implement `web_search(query, num_results)` and
`web_fetch(url, max_chars)` over direct HTTP JSON; arbitrary MCP servers and raw
provider APIs are not interchangeable. Starting in 0.1.20, approved setup checks
`tools/list` and basic argument schemas before writing search config/credentials.
Redirects, SSE and negotiated-session inventories fail with explicit errors.
This checks inventory reachability/authentication, not actual `tools/call`
compatibility, result formats, or billable provider readiness. Plans, status and
updates remain offline. Authentication is scoped to the chosen endpoint and
requires HTTPS or loopback HTTP. Environment overrides remain authoritative.
`--search skip` preserves existing config and does not stop services. `--search own`
sets `webSearchEnabled: false` so your own search tools replace pi-shared's.
Missing required credentials fail rather than claim success. Earlier approved
actions are not rolled back; incomplete setups remain retryable.

`pi-fallback` remains a **separate optional recovery prototype**, independent of
Pi profiles, oMLX, gateway, cloud auth and the shared package. `--recovery guide`
shows preparation instructions; it neither downloads nor installs it. There is
currently no verified public recovery release/formula contract to depend on.
When a trusted contained release becomes available, install it separately,
review the curated model size/RAM estimates, install compatible weights and
verify an actual tool call. A doctor exit code alone is insufficient if it says
the model test was skipped. Offline recovery is not ready until those checks pass.

## Status, upgrades and uninstall

Use **`pi-shared update`** (or **bare `pi update`** with package 0.1.11+) for
routine updates of the complete saved selection.
It wraps the owning Homebrew package upgrade, re-executes the new CLI, updates
selected modules/dependencies, regenerates the unified-CLI launcher config
offline and verifies the result. See [one-command updates](updates.md) for
receipt migration, ownership checks, unchanged-service behavior, the unified CLI
refresh and failure boundaries. The lower-level commands below remain available
for explicit partial operations.

`~/.config/pi-shared/setup.json` is an owner-only receipt recording the selected
module root, profile and modules, not credentials. It is marked incomplete before
installation and completed only after the selected module checks and requested
oMLX action or external-gateway connection succeed. `pi-shared status` refuses incomplete/unsafe receipts and
re-runs the existing doctor for the last selected modules. It executes trusted
extension registration checks; it is not a static/sandboxed inspection. It does
not prove authentication, inference, browser execution, oMLX health or recovery
readiness. Use the component-specific checks for those capabilities.

- `brew upgrade pi-shared` updates the packaged orchestration/Pi runtime only.
  Bare `pi update` uses the managed updater in package 0.1.11+. Explicit stock
  self-update options and global npm must not mutate the Homebrew-owned runtime.
- `pi-shared setup --mode ... --update` explicitly fetches and reruns selected
  module installers. Include optional selections again. There is no unattended
  service restart on Homebrew upgrade; modules may restart during explicit setup.
- `pi-shared uninstall --plan` previews user-setup teardown; `uninstall --yes`
  stops/unregisters owned selected services and detaches generated wiring with
  private recovery backups. `--archive-config` also detaches gateway model entries.
  See [uninstall and retained state](uninstall.md) before applying.
- `brew uninstall pi-shared` removes the formula, not your modules, services,
  credentials, profiles, sessions or models. Run explicit setup teardown first
  when those services should stop. No recursive HOME cleanup is supplied.
- Gateway/browser/search retain their own per-user service managers. There is
  no competing `brew services start pi-shared` service. Only opt-in oMLX uses
  its upstream Homebrew service in this flow.

The orchestration source/Pi runtime can be pinned for a release, but module refs
currently include `main` (and a pinned browser-worker commit). A fresh install
can therefore select newer module code than a prior one. Full-stack immutable
release pinning and binary bottles are not claimed.

## Verification and release gate

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider tests
bash -n install.sh
./bin/pi-shared setup --mode later --without-browser --plan
```

The CLI suite isolates HOME and stubs all provisioning and model/service calls.
For an explicit network-enabled integration smoke, run
`tests/smoke_minimal.sh /absolute/path/to/trusted/pi-shared` (add `direct` to
exercise native-only mode). It installs the
pinned Pi runtime and real shared extension dependencies in a disposable HOME,
uses the local shared repository's committed HEAD, and checks real profile
loading and status. It never selects services, browsers or models; temporary
files are removed on exit. npm registry downloads may occur.
`tests/test_setup_menu.py` also runs real pseudo-terminal menu navigation,
Escape/Ctrl-C/EOF cancellation, terminal restoration, and CLI-only confirmation,
with isolated HOME and an apply guard. The tap's installed CLI smoke also checks
CLI-first confirmation, read-only guided plans, keyboard navigation, and Escape
cancellation in a disposable HOME without applying setup.
The tap's tests cover packaging and release pinning separately. Before public
promotion: review changes, publish approved source/tap refs, pin a verified
source archive, run Homebrew installation/tests in a disposable Mac environment,
and exercise selected service setup there. Do not test fresh installation over
an existing production service stack.
