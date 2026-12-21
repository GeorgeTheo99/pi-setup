# One-command updates

After setup with this version, routine maintenance is:

```sh
pi-shared update
# Package 0.1.11+ also accepts:
pi update
```

There is no repeated component questionnaire and no manual regeneration step.
Starting with package 0.1.11, **bare `pi update`** forwards to the same owning
`pi-shared update` command, updating the pinned runtime and saved modules. It
prints that scope before delegation, preserves the updater's exit status, and
never searches PATH for a different updater. The updater still validates the
saved receipt; before setup it reports that setup is required.

Only the exact bare command is redirected. Explicit arguments, including
`pi update --extensions`, `--models`, `--extension <source>`, and `--help`, retain
stock routing. Stock self-update forms (`--self`, `self`, `pi`, `--all`, `--force`)
remain unsupported for the Homebrew-owned runtime; use the bare command instead.
Use `pi-shared update --plan` or `--modules-only` for managed update options.
`pi -- update` remains a literal prompt, not an update request.

Homebrew owns the pinned runtime; never use global npm to mutate it. Updates
install the latest published package, not necessarily the latest npm Pi version.

Package **0.1.85** keeps Pi **1.8.0**. Run `pi-shared` for the home menu,
`pi-shared setup` for a fresh checklist or `pi-shared features` to manage an
existing install. `pi-shared features freeflow` works even after dismissal.

After a verified update releases its lock, a supported interactive terminal can
offer a new feature (initially Freeflow). Old receipts without a Freeflow choice
qualify; explicit skips, disabled entries and configured profiles are respected.
An offer is not permission to install. Preview, defer for seven days, or dismiss
permanently. Decisions are kept locally in the setup receipt; cancelling an offer
does not undo the update. `--no-suggestions`, `PI_SHARED_NO_SUGGESTIONS=1`, CI,
pipes, dumb terminals and `--plan` never prompt. See `lib/features.py` for the
offline registry; terminal and Pi read the same states. Freeflow app ownership
is determined by its management receipt, not an older setup snapshot.

Package **0.1.84** promotes the pinned runtime from Pi **1.5.0** to **1.8.0**.
The updater verifies the Homebrew-owned executable against the package pin and
records its version alongside Node, Python and uv. Restart Pi after updating.
If `pi --version` differs from the reported version, check `type -a pi` for
shell functions or local wrappers. For ChatGPT, `pi auth login openai` now
works in the terminal even if a previous default blocks session startup.
Extension authors: rendered lines are now read-only. Custom OpenRouter
chat-completions image models use `openrouter-chat-images`.

Package **0.1.83** adds **Freeflow** (`com.gtlabs.freeflow`, `GeorgeTheo99/freeflow`)
as the default macOS desktop controller for fresh `pi-shared setup` (`--no-freeflow` to
opt out; existing Peekaboo setups are preserved). When installed or adopted via
`pi-shared`, Freeflow's updates are owned by `pi-shared update` via
`~/Library/Application Support/Freeflow/management.json` (verifying Developer ID Team
`UU7DA9UM9D`, `com.gtlabs.freeflow` + embedded `.cli`, SHA-256, active-task drain, and
atomic swap with rollback). Adds `pi-shared freeflow plan|status|apply|check|adopt|release`
and `pi-shared desktop status|use freeflow|peekaboo|none`, and releases updater ownership
on `pi-shared uninstall` while retaining `/Applications/Freeflow.app`.

Package **0.1.82** [explains skipped pi-jobs updates](#when-pi-jobs-doesnt-update),
checks for CLI and service mismatches, and supports explicit adoption of an
independent server without reinstalling other modules. Its trusted bootstrap
uses pi-jobs **0.33.0**; the stable channel remains independent.

Package **0.1.81** switches locally managed pi-jobs from a fixed tag to the
[stable release channel](#local-pi-jobs-stable-updates). New compatible pi-jobs
releases no longer need a pi-setup release.

Package **0.1.80** pins pi-jobs **0.31.0**. The Inbox lists pending releases across jobs.
Jobs can re-check incomplete deliveries every 15 minutes without starting another release.
This is off by default: enable it only if the verify command checks every delivery.

Package **0.1.79** pins pi-jobs **0.30.0**. The Inbox groups actions around your selection
and opens chat on request. Jobs now have searchable descriptions and show their saved
behavior, configuration and task history without entering the editor.

Package **0.1.78** pins pi-jobs **0.29.0**. Inbox selections can go to one interactive Pi
triage session. Handed-off items cannot start another run until explicitly returned to
pi-jobs, including through bulk actions and the API.

Package **0.1.77** pins pi-jobs **0.28.2**. Pi handoffs now record the session ID even
when the background service runs without a UTF-8 locale. Item and job history distinguish
a running Pi session from a shell left open after exit and show how to resume the conversation.

Package **0.1.76** pins pi-jobs **0.28.1**. Delayed scheduled runs now distinguish server
downtime, queue/directory waits, and Mac sleep instead of labeling queue waits or server
outages as Mac sleep.

Package **0.1.75** pins pi-jobs **0.28.0**. Inbox triage can combine items from one job for
manual review without closing the originals. Split a batch to restore its members, or resolve
them together. Use `pi-jobs doctor --local` to diagnose startup and revision drift even if
the service is down. The installer validates the LaunchAgent before replacement.

Package **0.1.74** pins pi-jobs **0.27.1** (from 0.24.1). A failed item's page, the API and the
CLI now say how it gets resolved: the kind of problem, what pi-jobs did about it by itself, what is
left to do, and which other open failures share its cause. A failed release that is out can be
checked again without releasing again (**Re-check**, also done automatically when another release
or command job in the directory succeeds), and a release rebased through a conflict counts as out.
Commands and releases run one at a time per directory across jobs. Also brings 0.25.0 (job folders,
Chat organization, Jobs filtering and ordering) and 0.26.0 (agent handoff prompts and tmux Pi
sessions).
Package **0.1.73** removes the private `browser-worker` module from `pi-setup`: every module in
`manifest.yaml` is now public, fresh setup/update runs no private-repository probes or warnings,
legacy `browser-worker` entries in `~/.config/pi-shared/setup.json` migrate automatically on
`update`/`status`/`setup`/`uninstall` without touching independently managed `browser-worker`
services, and `--without-browser` remains accepted as a hidden compatibility flag.
Package **0.1.72** pins pi-jobs **0.24.1**: restores **Chat about it** in item headers and on the
approval action bar for items awaiting approval (including items with read-only agent proposals).
Package **0.1.71** pins pi-jobs **0.24.0**: streamlined single-contract run prompts with
worktree-local `$PI_JOBS_RESULT_FILE`, compact Chat turn-1 index and resumed-turn state deltas with
tokenless read-only `$PI_JOBS_CLI` inspection, single-path agent releases (retiring `shipCommand`
and two-stage `promote*`), clean `baseRef` detached checkouts for watch commands, and a distilled
job/item UI.
Package **0.1.70** pins pi-jobs **0.23.0**: live agent activity streaming (real-time tool calls,
thinking updates, phase progress, streaming output previews, and early agent reports during check
phases across runs, chats, proposals, and the Inbox) plus per-run model overrides on triaged items
and multi-word Pi model aliases (`pi:agy neon`).
Package **0.1.69** pins pi-jobs **0.22.0**: phase-checkpointed runs (committing agent work before
`checkCommand`, separate check timeouts, and non-retryable auth/config/check classification),
structured sideband agent results (`PI_JOBS_RESULT_FILE` and `PI_JOBS_CHECK_COMMAND`), resilient
watches with transient retry and persisted stderr history, job preflight & `doctor` drift checks,
unified chat folder access, and a full `pi-jobs` management CLI.
Package **0.1.68** unifies all Pi shortcuts (`pi openai`, `pi claude`, `pi fable|opus|sonnet|haiku`,
`pi antigravity`, and gateway aliases) onto `~/.pi/agent` via `pi-launch` (dropping the separate
`~/.pi-claude/agent` and `~/.pi-omlx/agent` profile split and `--models 'claude-bridge/*'` scoping
so `/model` can switch across every configured provider mid-session), and retires legacy
`pi-launchers.zsh` wrapper refresh.
Package **0.1.67** pins pi-jobs **0.18.0**: Chat gets the same situational brief style, full live
state (including partial releases), and upfront action-card validation; partly-released items now
auto-reverify when another job on the same repository finishes shipping (or on demand); and chats,
runs and jobs link back to each other.
Package **0.1.66** pins pi-jobs **0.17.0**: what pi-jobs tells an agent after a job's instructions
now describes the run (who reads the report and where, the job's schedule, approval, check and
release, and what each `Verdict:` leads to) instead of fixed rules, and the read-only first look
before approval says what the agent would do and why, without a fixed report template.
Package **0.1.65** adds `pi fable`, `pi opus`, `pi sonnet` and `pi haiku`: each opens the newest
Claude bridge model of that family through `pi claude`, so new Claude releases are used once the
bridge lists them. A configured model alias with the same name keeps its route; installs without
the packaged bridge launcher keep the old meaning, and `pi -- opus` sends the word as a prompt.
Package **0.1.64** pins pi-jobs **0.16.0**: directory-backed chats to pick any repository or folder
and run a normal, persistent Pi session directly from the Chats UI (with web-UI awareness, full
normal tools, and safe process/deletion handling).
Package **0.1.63** pins pi-jobs **0.15.0**: read-only agent triage & proposals before approval
(`proposeBeforeApproval`, on-demand `POST /api/runs/:id/propose`, proposal summaries on Inbox
approval cards, and optional steering notes when clicking Start).
Package **0.1.62** pins pi-jobs **0.14.0**: smooth chat navigation that stays on your active chat
with preserved scroll position and drafts, human-readable approval cards with expandable diffs and
full code, a repository and directory picker in the job form, plus inbox triage, awake-time
timeouts, and Databricks / Pi model selection from 0.12–0.13.
Package **0.1.61**: browser-worker's repository is private. Without access to it, setup and
update skip it with a warning that names Git's reason, and the rest completes; an installed
worker keeps its installed version, shown as `not updated` in the update summary and repeated by
`pi-shared status` until an update with access succeeds. `pi-shared setup --without-browser`
stops trying to install a worker that was never installed.
Package **0.1.60** pins pi-jobs **0.11.0**: every model alias Pi's launcher lists (`pi models`,
plus the Claude bridge `pi claude`) is an agent, `pi:<alias>`, picked under Pi for a job, a chat or
the default and read live from the server; a run whose alias is gone fails instead of sending the
alias as its prompt. Automatic releases need a verify command, and a release report's "Still to
ship" lines leave an item Partly released.
Package **0.1.59** pins pi-jobs **0.10.1**: a job's items run side by side (Settings allows up
to 10 runs at once; each item still runs one message at a time), and an item's composer has one
**Send** button: the agent decides whether a message asks a question or asks for changes.
Package **0.1.58** finds the packaged `pi claude` bridge when a machine-local `PI_UPSTREAM_BIN`
selects another Pi runtime, and a missing bridge names the exact command to run:
`brew update && brew upgrade georgetheo99/tap/pi-shared`.
Package **0.1.57** adds `pi claude` as the Homebrew Claude Code bridge command.
`pi-claude` remains available for scripts. Unavailable direct shortcuts and bridge
startup failures report an actionable terminal error. The pinned Pi runtime is unchanged.
Package **0.1.56** pins pi-jobs **0.10.0**: promotion, an opt-in release in two stages. A job
with promote instructions releases to staging only; the item waits as Staged until **Approve &
promote** ships exactly the staged commit to production, checked against git and an optional promote
verify command. Verify commands get the released commit in `PI_JOBS_RELEASE_COMMIT`.
Package **0.1.55** pins pi-jobs **0.9.1**: releases are checked against git and an optional
verify command, automatic releases need a passing check and a `Verdict:` line, Approve & release
shows what goes out and is pinned to that commit, a notify command for what needs you, an Inbox
that holds reviews and failures, and command jobs (a shell command on pi-jobs' triggers).
Package **0.1.54** pins pi-jobs **0.8.0**: **Approve & release** has a job's agent release a
finished item by its release instructions (merge, push, deploy, publish), like merging an
approved pull request, or **Release automatically**; Settings adds agents by name, such as a Pi
launcher with its own model (`pi-claude -p {prompt}`), for jobs, chats and the default.
Package **0.1.53** pins pi-jobs **0.7.0**: **Chat** manages jobs by asking, from any
browser; the agent reads and proposes, and each change is a card you apply (jobs, runs,
Ship, Settings, tokens), with token values shown to you only.
Package **0.1.52** pins pi-jobs **0.6.0**: a job can have a **Ship command** (your
repository's own merge, release or deploy script) that runs on a finished item's result
only when you press **Ship** (or `jobs_ship`); a failed ship goes back to the agent.
Package **0.1.51** pins pi-jobs **0.5.0**: a run page is its item's conversation,
with **Ask** (an answer, no changes kept) and **Make changes** (commits on the item's
branch); with Pi, an item's runs continue one session, so the agent remembers it.
Package **0.1.50** pins pi-jobs **0.4.0**: the UI's home is an Inbox that groups
runs into items (approve, implement a proposal, review, done), and a run page shows
the agent's report, a suggested reply to copy, and the changed files with diffs.
Package **0.1.49** pins pi-jobs **0.3.3**: **Follow up** on a finished run
starts a new run from its commits with your instructions (implement what a triage
run proposed, say), with the earlier run's instructions, item and output as context.
Package **0.1.48** pins pi-jobs **0.3.2**: a run waiting for approval says
what approving starts (agent, repository, base branch) and shows the webhook or
watch item it is for and the job's instructions; run lists name such runs by
their item.
Package **0.1.47** pins pi-jobs **0.3.1**: a token you choose can be any
password (1 to 200 printable characters, `password` included), and the UI's
sign-in accepts it.
Package **0.1.46** pins pi-jobs **0.3.0**: a job's watch command runs on its
schedule instead of the agent and starts one run per new JSON item it prints, and
**Approve before running** holds runs from the schedule, webhook or watch until
approved (in the UI or with pi-shared's `jobs_approve`).
Package **0.1.45** applies a remote gateway's current catalog during `update`
(new gateway models appear without rerunning setup; with pi-shared, `pi` also
refreshes it in the background) and repairs a Homebrew Node that a shared-library
upgrade left unable to start.
Package **0.1.44** pins pi-jobs **0.2.3**, which lets you choose an API token's
value (Settings → API tokens, or `pi-jobs token create <name> --set`).
Package **0.1.43** pins pi-jobs **0.2.2**: scheduled jobs catch up a run missed
while the server was down or the Mac asleep, and failed or timed-out runs retry
(both per job, defaulting to catch-up on and 2 retries). Updates reinstall a local
pi-jobs module at that release.
Package **0.1.42** adds optional pi-jobs setup (`--pi-jobs local` or a server
URL) and keeps the 1.5.0 runtime. Updates reinstall a selected local pi-jobs
module from its pinned release, keep its proxy host names and state directory,
and recheck that Pi's client config still points at the selected server.
Package **0.1.41** moves to stock Pi **1.5.0**. Its lockset was resolved with
every package at least seven days old and passed a fresh-cache installation from
registry.npmjs.org. Breaking changes since 1.3.0: tool arguments are validated as
JSON Schema by `@earendil-works/pi-schema`, so TypeBox-only features
(`Type.Refine()`, codecs, `Format.Set()` formats, `Type.BigInt()`/`Undefined()`)
no longer apply to them, and validation errors use pi-schema's wording. The
published `@earendil-works/pi-ai` no longer re-exports TypeBox's `Type`/`Static`
types (Pi still maps the import at runtime); import them from `typebox`.
Claude Fable 5.2 needs Pi 1.5.1 for the `/model` picker; on 1.5.0, pass it by ID.
Package 0.1.40 moves to stock Pi **1.3.0**, the newest release available
through the Databricks npm proxy, after its complete lockset passed a fresh-cache
installation. Breaking changes since 1.0.3: `before_agent_start` also fires for
custom-message runs (`event.messageType` is `"user"` or `"custom"`; only user
events carry `prompt`/`images`), a session counts as busy while a run starts,
theme schemas moved to `https://pi.dev/schemas/theme.schema.json`, `pi mcp list
--json` reports `resources: true` instead of counts, and `--tools` keeps MCP
tools unless an entry starts with `mcp__` (use `--no-mcp` or `--exclude-tools
'mcp__*'` to drop them). `@earendil-works/chord` and `esbuild` leave the runtime.
Package 0.1.39 keeps stock Pi 1.0.3. `/setup` and code-intel now accept
Homebrew prefix/`Cellar` ancestors writable by group `staff` as well as `admin`
(user-owned prefixes), and unsafe-ancestor errors name the directory to fix.
`pi-shared peekaboo` no longer adopts a non-pinned Homebrew Peekaboo (e.g. 4.5.0),
so recommended setup installs the pinned 4.9.5 CLI instead of failing signature
checks, and plan/apply reports drop repeated boilerplate warnings.
Package 0.1.38 keeps stock Pi 1.0.3. `pi-shared peekaboo` pins official
Peekaboo **4.9.5**: new `--install-app` installs/launches the signed Peekaboo.app
in `/Applications`, Bridge entries keep the full catalog (no browser exclusion),
and `--install` upgrades a setup-managed 4.5.0 entry. See [Peekaboo](peekaboo.md).
Package 0.1.37 keeps stock Pi 1.0.3. `status` and `update` now probe an
existing remote gateway once (authenticated catalog read) and warn when it rejects
the client key, is unreachable or lists different models; `status` exits nonzero
on a rejected key.
Package 0.1.36 moves to stock Pi **1.0.3**, the newest release available
through the Databricks npm proxy, after its complete lockset passed a fresh-cache
installation. Pi 1.0 renames the Azure provider `azure-openai-responses` to
`azure` (rename it in `auth.json`, `models.json` and `settings.json`, or `/login`
again), moves fullscreen transcript top/bottom to `Ctrl+Home`/`Ctrl+End`, and
normalizes MCP namespaces (`-` becomes `_`, so `mcp__my-server__x` is now
`mcp__my_server__x`); server names that differ only in `-` and `_` are rejected,
and MCP migration now refuses or skips them instead of writing a config Pi rejects.
Package 0.1.35 keeps stock Pi 0.99.1 and makes setup, update and status
output [compact by default](#output); `--verbose` restores full detail.
Package 0.1.34 keeps stock Pi 0.99.1. The update's MCP migration no longer
stops on an existing profile `mcp.json`, extra adapter layers or `imports`: it rebuilds
the adapter's effective configuration, converts each server independently and lists
any it leaves out (see [managed updates](mcp.md#managed-updates)).

Package 0.1.33 keeps stock Pi **0.99.1**. `pi-shared update` now retires a leftover
`pi-mcp-adapter` selection (or `-builtin:mcp`) in the saved profile so Pi's built-in
`/mcp` loads: it applies the backed-up [MCP migration](mcp.md#managed-updates) when it is
unambiguous and otherwise leaves the profile unchanged and prints why. An adapter with no
configured servers now migrates settings alone.

Package 0.1.32 keeps stock Pi **0.99.1** and adds `--search own` (also offered by
`--guided`): it sets `webSearchEnabled: false` so pi-shared registers no `web_search`,
`web_fetch` or `deep_research` and your own search tools can provide them. It needs the
matching pi-shared module (`pi-shared update` refreshes it). Receipts saved with `own`
are not readable by older packages.

Package 0.1.31 keeps stock Pi **0.99.1** and adds an optional Decodo page-fetch
fallback token to local search setup: `--decodo-key-file`, or a skippable
`--guided` step. Existing tokens are validated and kept; updates never prompt.

Package 0.1.30 retains stock Pi **0.99.1** and adds explicit, profile-scoped
[official MCP migration](mcp.md), native MCP onboarding and native-by-default
Peekaboo setup. Updates did not migrate MCP before 0.1.33;
preview and approve migration separately, then restart affected profiles.

Package 0.1.29 moves to stock Pi **0.99.1**, the newest release available through
the Databricks npm proxy, after its complete lockset passed a fresh-cache
installation from the approved public npm registry. 0.99 adds built-in MCP,
codemode and `tool_search`. An extension that registers `/mcp`, such as
`pi-mcp-adapter`, replaces the built-in MCP support; move its servers to
`~/.pi/agent/mcp.json` and disable the adapter's resources to use the built-in support.
Package 0.1.28 keeps Pi 0.87.1 and preserves model-gateway's
`MODEL_GATEWAY_ADMIN_WRITES` service setting during updates; 0.1.27 refused to
update gateway LaunchAgents that record it (model-gateway 0.2 and later).
Package 0.1.27 restores stock Pi **0.87.1** after its complete lockset passed a
fresh-cache installation through the explicitly approved public npm registry.
This updates Anthropic OAuth's advertised Claude Code version to 2.1.280; the
pi-shared Anthropic tool-schema hook is a separate shared-module update.
Package 0.1.12 had pinned Pi 0.85.1 because the earlier registry policy blocked
0.87.1. The setup CLI retains the managed `pi update` behavior introduced in
0.1.11. There is one supported runtime, with no alternate channel or automatic
fallback; future bumps follow the [registry-validated promotion policy](homebrew.md#runtime-promotion-policy).
Restart running Pi sessions after the runtime change; `/reload` only reloads
extensions and does not replace the running runtime.
`pi-shared update --plan` reads the saved plan without installing software or
changing checkouts. For a managed local pi-jobs server it also asks the installed
updater to check stable releases, or reports that bootstrap is needed.
`--modules-only` is an advanced/testing option that skips updating the
owning CLI/runtime. A resource-only source installation without that coordinator
keeps its explicitly labelled, limited Git updater.

## Remembered configuration

The owner-only `~/.config/pi-shared/setup.json` receipt uses schema 2. It records
selected modules, profile/module paths, the unified-CLI config path (`cli_file`,
default `~/.pi/launcher.json`), supported non-secret installer settings,
successful applied revisions, runtime versions and service ownership
fingerprints. Legacy receipts additionally retain `launchers_file` as a
migration input; it is never evaluated as shell. It does not copy model weights,
provider credentials, or complete service environments. Model choices and
authentication remain in their existing configuration files. The launcher
config's generation metadata is authoritative for model endpoint/output settings
and direct-shortcut choices. Remembered custom paths must be absolute (a leading
`~` is expanded during setup).

`setup --mode direct` (Homebrew **0.1.8+** with an updated shared module) keeps
schema 2 and records `PI_SHARED_DIRECT_ONLY=1` in settings. Update/status reject receipts
that mix this policy with gateway/oMLX selections, inconsistent paths or disabled
CLI bootstrap. Updates preserve the policy and custom paths rather than adopting
calling-shell overrides. Launcher generation metadata is checked offline before
updates/status and after installation/update: it must be direct-only, without
catalog, model output or gateway profile arguments. Older shared installers that
ignore the policy cannot complete successfully. Native Pi authentication/model
settings remain native; no provider calls are made. Setup reruns reuse saved paths
and shortcut opt-outs; prior gateway/oMLX selections, including incomplete
receipts, require manual reconciliation rather than automatic migration/removal.

`existing-gateway` setups additionally record `external_gateway`: the
normalized endpoint, absolute key-file reference and explicit private-HTTP
opt-in. This optional schema-2 field is backward-compatible; key contents are
never copied into receipts. Update preserves that connection and its managed
outputs and invokes shared `pi-gateway check` offline, then `pi-gateway sync`:
one authenticated `GET /v1/models/canonical` that applies added/removed models to
the generated catalog (writing only when it changed) and warns when the gateway
rejects the client key (for example after the operator rotates or retires it) or
is unreachable. A failed sync keeps the saved catalog and never fails the update;
it never provisions credentials, claims remote service ownership, restarts remote
services or tests inference. Between updates, each `pi` launch refreshes the
catalog in the background at most every 15 minutes (pi-shared's
`pi-gateway auto-sync`; `PI_GATEWAY_AUTO_SYNC=0` disables it). To change the
endpoint or key file, rerun `pi-shared setup --mode existing-gateway --yes`
(repeat optional module selections); omitted connection arguments and saved
custom paths are retained. `status` runs the check and a read-only
`pi-gateway probe`, and exits nonzero on a rejected key. Connection/check
failures cannot produce a completed receipt.

Before module updates, `update` checks that the Homebrew `node` starts. When a
Homebrew upgrade moved a shared library (such as simdjson) ahead of the Node keg
built against it, it runs `brew upgrade` on that keg once (only for library-load failures) and stops with
instructions if Node still cannot start. `status` reports such a Node first.

Receipts from 0.1.2 and earlier lack some of this information. They remain readable
by `status`, but `update` refuses to guess their missing settings. Run setup once
with the new version, supplying original custom overrides where applicable.
This is a one-time capture, not a questionnaire on every update. Existing oMLX
connections remain separately managed unless installed/recorded as owned by this
setup; do not choose a fresh oMLX installation over an already running manager.

## What updates

1. Check saved selections and current private service ownership/settings.
2. Update the owning package. A Homebrew-installed CLI verifies its marker and
   installed prefix, runs `brew update` and upgrades that exact formula with
   `--fetch-HEAD` (refreshing existing HEAD installs without switching stable
   installations to HEAD). A source
   installation requires a clean, attached Git checkout with an upstream and
   uses a fast-forward-only pull. The process re-executes the updated CLI while
   retaining the per-user operation lock.
3. Fetch only the selected component checkouts and follow manifest refs. A new
   recommended module is not silently selected. Dirty or mismatched repositories
   are never reset, cleaned, forced or adopted.
4. Always synchronize shared extension dependencies. Reapply gateway and search
   installers when their source differs from the last successful applied revision
   or runtime prerequisites change. Local pi-jobs checks stable on every update.
   Component installers own their restart/verification; there is no duplicate
   orchestration restart pass. An unchanged, healthy service is not restarted.
5. Regenerate the unified-CLI config offline from its recorded generation
   metadata (`pi --launcher-refresh`; never a shell eval), run the selected
   doctor checks, and save success only after all selected work succeeds. New
   setups always carry `PI_SHARED_CLI_OUT`, so this path replaces the old shell
   launcher refresh. Legacy receipts without `cli_file` keep the limited Git
   launcher updater until they are migrated by running setup once with this
   version.

Owned Homebrew oMLX is upgraded separately. Its active package version is compared
to the last successfully applied version, so a failed restart is retried even
when the package upgrade already succeeded. The applied version is checkpointed
only after restart/readiness checks and ownership capture succeed. Its current local port is read from its settings; authenticated
endpoints may establish liveness without asserting model readiness. Existing
external oMLX connections and the independent pi-fallback recovery product are
not upgraded by this workflow. No LLM weights or model completions are requested.
Homebrew still applies its ordinary dependency-upgrade semantics.

Gateway and search settings are recovered from current owned private plists,
including custom config/catalog/ledger/log/backup paths. Unsupported custom
environment entries fail closed rather than being discarded. A replaced service
identity is not adopted.

Package 0.1.20 also records the optional `local_web_search_tailnet` LaunchAgent,
validates it against the primary broker's executable/settings, and preserves its
hostname and separate port. Routine updates ignore `MCP_TAILNET_*` shell
overrides. To enable/change/disable ingress, use explicit approved setup with
`MCP_TAILNET_HOST` (empty disables) and optional `MCP_TAILNET_PORT`; the plan names
the change. Tailscale Serve routes remain separately managed. Uninstall stops
recorded ingress before the primary broker. An unrecorded ingress blocks
update/uninstall: disable it with the search operator, then enable it through
approved managed setup so ownership is captured.

## Local pi-jobs stable updates

`pi-shared setup --pi-jobs local`, setup reruns, `pi-shared update` and
`pi-shared update --modules-only` delegate release selection to pi-jobs. `stable`
is not a Git branch. The updater selects a compatible stable release (minimum
**0.32.0**, API **1**) without downgrading a newer installation. It owns the
checkout, installation, service activation and rollback. Setup still checks
LaunchAgent ownership, runs doctor and records the applied Git revision. Only
approved setup can adopt an independent server (`--pi-jobs-adopt` or guided
confirmation). Remote connections and skipped servers get no local updater.

Fresh and older installations without `src/update.ts` bootstrap just that file
from the manifest's pinned commit in the official pi-jobs repository. The
bootstrap commit pins the updater, not the release to install. Subsequent runs
use the tracked updater from the clean, origin-checked module checkout. A plan
never changes the checkout.

### When pi-jobs doesn't update

`pi-shared update` and `pi-shared update --plan` compare the receipt, private
LaunchAgent, loaded service, local health response and CLI selected by PATH.
A separate installation isn't an update target. Its stable-version lookup uses
the pinned selector in a temporary directory, **not** its checkout or CLI. No
client credentials are needed. Lookup failures don't block other modules.
Use `type -a pi-jobs` to check for a stale CLI. A remote client by itself is
not evidence of a local installation.

For an independent server, use `./bin/pi-jobs update --check` and
`./bin/pi-jobs update` in the server checkout (0.32.0 or later). Earlier
versions need the standalone upgrade described in the pi-jobs README or
explicit adoption. To preview **only** adoption on a configured Mac:

```sh
pi-shared setup --pi-jobs local --pi-jobs-adopt --plan
```

This preview is offline. Check the paths, wait for idle and back up state.
Replace `--plan` with `--yes` to approve. The selected compatible release must
support safe adoption. It verifies the running agent, original runtime and
dependencies for rollback. It requires an absent managed checkout and preserves
the old checkout, client config, state directory and proxy settings. It checks
for work before and after stopping, backs up SQLite, and checks health before
switching the CLI. Legacy servers cannot drain writes; avoid starting new work.
Remote selections, unknown owners and conflicting destinations require manual
reconciliation; ordinary updates never approve adoption.

## Unified CLI refresh

New installs route model aliases through the packaged `pi` command instead of
generated shell functions, so there is no `~/.zshrc` hook to load and no new
shell to open. The alias catalog lives in `~/.pi/launcher.json` (override with
`PI_LAUNCHER_CONFIG`). With package 0.1.9+ and an updated shared module,
`pi models` groups aliases by local/cloud/direct routing and accepts `--local`,
`--cloud`, `--direct`, `--verbose`, and `--json`. `pi --launcher-list` retains
legacy tab-separated routes. The trusted shared capability manifest declares
`modelsCommand: 1` before the bootstrap forwards the command unchanged; older
modules retain legacy list/help translation and reject new options with update
guidance. Unconfigured `models` never reaches stock Pi as a prompt.
`pi --launcher-check` validates the config read-only, and `pi --launcher-refresh`
regenerates it offline from its recorded generation metadata. None of these
contact status URLs, providers, GitHub, or model endpoints, and none run
inference; `--launcher-check`/`--launcher-refresh` do not even require the stock
runtime.

`pi <alias>` launches that route on demand, resolving the current config each
time, so newly added shortcuts appear and removed ones disappear without any
regeneration step. `pi -- <prompt>` bypasses aliases and `pi list` stays the
stock package command. The launcher reads only recognized generation options and
safe owned files, and never evaluates a shell body; stored gateway credentials
are not exposed as subprocess arguments and generated outputs are private files.
Missing or invalid catalogs cannot erase a configured launcher. Explicit
setup/update holds the per-user operation lock while it regenerates the config.

## Output

Default updates show package progress and a feature summary instead of the
full plan, revision table and diagnostic footer. Use `update --plan` to preview
the saved selection, or `status --verbose` to inspect checks and limitations.
Module checks do not prove authentication, inference, browser or desktop access.
Homebrew and module output is captured and replayed on failure.
Warnings and failures are always shown.

Add `--verbose` for the full stream from Homebrew, module installers and every
doctor check. Colors are used only on a terminal (`NO_COLOR` disables them), so
logs and pipes stay plain text. Running `install.sh` or `bin/doctor` directly keeps
full detail; `PI_SETUP_VERBOSE=0` selects the compact form.

## Failure boundaries

Package and component changes are not one cross-repository transaction. Completed
steps are not rolled back automatically. An interrupted/failed application keeps
an incomplete receipt and prior successful revisions; repeating `update` repairs
selected modules rather than incorrectly skipping an already-advanced checkout.
Service identity changes still require explicit reconciliation instead of blind
adoption. The operation lock coordinates these tools, not arbitrary external
editors or other service managers. Missing ownership metadata or lost/custom generation configuration may
require setup/manual repair. Individual generated files are atomically replaced,
not a multi-file transaction; an interruption between output replacements can
require explicit regeneration.

There are no background software upgrades, service restarts, model downloads or
provider/model calls. Only local shortcut refresh is automatic. The update
command itself is the user's explicit authorization to upgrade selected software
and restart affected services.
