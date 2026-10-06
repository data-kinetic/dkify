"""One declaration per config file. Nothing is inferred.

WHAT IS DECLARED, AND WHY EACH PART EARNS ITS PLACE (FR-001):

    rel      where the file lives, relative to its scope's root
    owner    the module that reads it — so "who cares about this key?" is a
             lookup rather than a grep, and FR-011's orphan check has a side
             to check against
    scope    project (`.dk/…`) or machine (`~/.dk/…`)
    schema   the type of every field, `additionalProperties: false` (D104)
    seeded   `dkify init` writes it and the user may edit it
    generated  dkify owns it; `upgrade` overwrites user edits

SCOPE IS NOT COSMETIC (009 sequencing plan, Phase 1 addition). 009 as written
addresses `.dk/` — project-local config. But three of the four live instances of
this disease are machine-global: `~/.dk/namespace.yaml`, `~/.dk/sessions.jsonl`,
`~/.dk/credentials.json`. Those are strictly worse than the project files,
because a bad value is not contained to one repo — it is wrong for every project
on the machine at once. They are declared here as a tier rather than left to grow
a second scheme beside this one.

    THE GUARD ON THAT ADDITION, stated so a later reader can hold this code to
    it: the machine tier is a `scope` field and a migration rule. It does not get
    its own registry file and it does not get its own CLI. If it starts growing
    either, it has stopped being two additions to 009's Phase 1 and become a
    separate feature, and it should be split out rather than absorbed.

PRECEDENCE ACROSS SCOPES (FR-004, extending D103). The declared order is

    packaged default  <  ~/.dk/<file>  <  .dk/<file>  <  DK_<PATH>  <  --flag

Project beats machine where the same key is declared in both, and `explain`
names the scope as well as the file. The reason is containment: a machine file
is shared by every repo on the box, so it is the right place for "how this
machine is set up" and the wrong place to win an argument about one project.
Today exactly zero keys overlap — the scopes hold disjoint files — so this rule
costs nothing now and exists so that the first overlap is decided by a written
rule rather than by whoever writes the loader.

VERSIONED FILES DEGRADE IN ONE DIRECTION. An entry carrying `version` gets
`versioning.gate()`: a lower version is migrated forward through its declared
chain, a higher one refuses. See `versioning.py` for why those are not the same
mistake. `namespace.yaml` is the first instance.

---

UNTYPED DEBT IS VISIBLE, NOT IMPLIED. An entry with `schema=None` is registered
but not yet typed — a known path whose shape is pinned by the loader migration
that owns it (Phase 2, T020-T027), where the per-loader question "what did a
missing key mean before, and what does it mean now?" actually belongs. Typing
all sixteen here, in the phase that is forbidden from touching loaders, would be
guessing at sixteen sets of defaults with nothing to check the guess against.
`tests/test_config_registry.py` pins the untyped list, so the debt shrinks
deliberately and cannot quietly grow.

---

D-A IS DECIDED (D026), PER RECORD TYPE RATHER THAN GLOBALLY.

Phases 1-4 carried `record` with no authority so that no phase would foreclose the
question by accident. D026 answers it, and the answer is that asking for ONE store
was the error in the framing — the record types have different writers with
different constraints:

    ~/.dk/sessions.jsonl        dk.session.v1            jsonl
    .dk/telemetry/sent.jsonl    dk.telemetry.sent.v1     jsonl
    .dk/runs/                   dk.run.v1                sqlite

The code had already chosen, in opposite directions, and nobody had written it
down — which is the "two authorities and no declaration" state this note used to
warn about, found to be worse than it assumed. `Ledger.repair_projections`
regenerates `run.json` and `index.jsonl` "from canonical SQLite rows" while
`store/runs.py:ingest_file_runs` backfills SQLite from those same files. Both
cannot be right; D026 ratifies the claim that already carries weight (SQLite refuses
an archive fallback and tells the operator to run `dkify store recover`) and demotes
the backfill to a repair tool.

Sessions go the other way for a reason the writer dictates rather than a preference:
the SessionStart bash hook must never block a session start and must survive a
session dying abruptly, so it cannot open a transaction, and an append-only line
survives a partial write where a b-tree does not.

`ConfigFile.authority` is non-null wherever `record` is set, and a test pins that
pairing so a new record type cannot be added without answering the question.
"""

from __future__ import annotations

from dataclasses import dataclass, field as _field
from pathlib import Path
from typing import Literal

from dkify.config.types import (
    AgentId,
    Bool,
    CommandId,
    Duration,
    Enum,
    Field,
    Int,
    Mapping,
    ModelAlias,
    Opaque,
    PathField,
    Sequence,
    ShellCommands,
    Str,
)
from dkify.config.versioning import Migration
from dkify.config.price_schema import PriceTable

Scope = Literal["project", "machine"]

#: Where an append-only record type actually LIVES, as opposed to where it is
#: also visible. D026 decides this per type rather than globally, because the
#: writers have different constraints: a SessionStart hook cannot open a
#: transaction, and the run ledger already treats SQLite as canonical.
Authority = Literal["sqlite", "jsonl"]

#: FR-004 / D103, extended for scope. Lowest precedence first.
PRECEDENCE: tuple[str, ...] = ("default", "machine", "file", "env", "flag")


@dataclass(frozen=True)
class ConfigFile:
    rel: str
    owner: str
    scope: Scope = "project"
    schema: Mapping | None = None
    layered: str | None = None
    seeded: bool = False
    generated: bool = False
    #: The env var that relocates the whole file, where one already exists
    #: (`DK_NAMESPACE`, `DK_CREDENTIALS`, `DK_SESSIONS_LEDGER`). Distinct from
    #: the per-key `DK_*` overrides `resolve.py` derives: this moves the file,
    #: those change a value inside it.
    path_env: str | None = None
    version_key: str | None = None
    version: int | None = None
    migrations: tuple[Migration, ...] = ()
    #: Append-only record type this path holds. Set means "D-A applies"; the
    #: authority is deliberately absent until Phase 5 records the decision.
    record: str | None = None
    #: Which store is the RECORD for `record`, decided per type in D026. The other
    #: side is a projection, and the code that writes it says so. Non-null wherever
    #: `record` is set — a test pins that pairing, so a new record type cannot be
    #: added without answering the question this field exists to hold.
    authority: Authority | None = None
    note: str = ""

    @property
    def typed(self) -> bool:
        return self.schema is not None

    def path(self, project_root: Path | None = None, env: dict[str, str] | None = None) -> Path:
        """Where this file actually is on this machine.

        `path_env` wins, then the scope's root. A machine-scoped entry ignores
        `project_root` entirely — that is what machine-scoped means.
        """
        import os

        env = os.environ if env is None else env
        if self.path_env:
            override = env.get(self.path_env)
            if override:
                return Path(override)
        if self.scope == "machine":
            return Path.home() / self.rel
        root = Path(project_root) if project_root is not None else Path.cwd()
        if self.layered == "prices":
            from dkify.config.resolve import load
            from dkify.config.types import ConfigError
            try:
                configured = load(".dk/config.yaml", root, env=env, collect=True).get("distributor.prices_path", ".dk/prices.yaml")
            except ConfigError:
                configured = env.get("DK_DISTRIBUTOR_PRICES_PATH", ".dk/prices.yaml")
            return root / configured
        return root / self.rel


# ---------- schemas ----------

#: `.dk/pipelines/auto.yaml`. Typed in full because it is the file the
#: 2026-09-19 break happened in, and `command` is the field this whole feature
#: exists to give a type to (D102).
#: `decisions` (#243) — WHO answers the questions a phase raises: the agent, choosing the
#: recommended option and recording it as an autonomous assumption, or a person, whose
#: answers are recorded as user answers. Not `interactive`: `execution.mode` already
#: means WHERE a phase runs. Project default in `config.yaml`, per phase in `auto.yaml`,
#: per run with `dkify auto run --ask/--no-ask`. Only dk-clarify reads it today.
DECISION_MODES = ("auto", "human")
DEFAULT_DECISIONS = "auto"

_PHASE = Mapping({
    "command": Field(CommandId(), required=True, doc="the dk command this phase runs"),
    "on_fail": Field(
        Enum(("abort", "continue", "retry")), default="abort",
        doc="abort stops the run, continue records and goes on, retry re-runs",
    ),
    "max_retries": Field(Int(), default=0),
    "guard": Field(Enum(("feature_absent",)), default=None,
                   doc="skip this phase when the guard is already satisfied"),
    "idempotent": Field(Bool(), default=True),
    "arguments": Field(Str(), default=""),
    "loop_until": Field(Str(), default=None),
    "max_loops": Field(Int(), default=1),
    "decisions": Field(Enum(DECISION_MODES), default=None,
                       doc="who answers this phase's questions; overrides config.yaml `decisions`"),
})

AUTO_SCHEMA = Mapping({
    "version": Field(Int(), default=1),
    "phases": Field(Sequence(_PHASE, min_length=1), required=True),
})

#: `.dk/config.yaml`. Every key here is one `scaffold/init.py` writes or
#: `config.py` reads. US-2's worked example of `dkify config explain` is written
#: against `distributor.gates_path` in the spec; T042 deleted that key as unread, so
#: the example is `distributor.config_path` now — a sibling the distributor resolves.
MESH_MODES = ("off", "on-local", "on-git", "on-http", "on-sqlite", "on-gh-default", "on-gh-custom")

_MESH = Mapping({
    # The modes `dkify init --mesh-mode` and `dkify mesh init` write (`init.VALID_MESH_MODES`,
    # `mesh.backends.VALID_MODES` plus its 0.6.x aliases). It listed `on-fs` and `on`, which
    # nothing writes, so a project on any real mesh failed `config validate`, and every
    # `config get`/`set` on config.yaml with it. `test_configure` pins the two lists together.
    "mode": Field(Enum(MESH_MODES, false_means="off"), default="off"),
    "tag": Field(Str(), default=None),
    "remote": Field(Str(), default=None),
    "default_remote": Field(Str(), default=None),
    "read_only": Field(Bool(), default=False),
    "stale_days": Field(Int(), default=7),
    "handoff_expiry_days": Field(Int(), default=7),
    "session_start_hook": Field(Bool(), default=False),
    # Written by `dkify mesh on-http --api-base/--org` (mesh/cli.py) and read by the hosted
    # backend (mesh/backends/__init__.py), which falls back to the credential when absent.
    # Left undeclared, D104 rejected the file dkify had just written, and `config get` failed
    # for EVERY key in it — including the `execution.mode` read `/dk-implement` tells agents
    # to run. Found by upgrading a real project, not by a test.
    "api_base": Field(Str(), default=None),
    "org_id": Field(Str(), default=None),
    # The DK-OS org slug sent as `X-DKOS-Org` (#372). Resolved from `GET /v1/session` by
    # `dkify mesh init --mode on-http` (or `--org-slug`); `DK_ORG_SLUG` overrides it.
    "org_slug": Field(Str(), default=None),
})

_DISTRIBUTOR = Mapping({
    "mode": Field(Enum(("on", "off")), default="off"),
    "session_start_hook": Field(Bool(), default=False),
    "config_path": Field(PathField(), default=".dk/distributor.yaml"),
    "prices_path": Field(PathField(), default=".dk/prices.yaml"),
    "telemetry_dir": Field(PathField(), default=".dk/telemetry"),
})
# `gates_path` and `last_bootstrapped` were declared here until T042's gate found
# them unread. Their four siblings are all live — `distributor_config(root)["config_path"]`
# and friends are how the distributor locates each file — which is what made these two
# worth deleting rather than wiring: `gates_path` is a vestige of the era when
# `gates.yaml` was a distributor-only file, and it stopped being one when `dkify
# implement` began reading it on every project (see SEEDED_DK_ROOT). Two authorities
# for where one registered file lives is the defect this whole feature exists to end.
# `last_bootstrapped` was written as None and never set by anything.

#: `.dk/models.yaml`. The alias map: `models: {<alias>: {tier, <agent>: ...}}`.
#:
#: BOTH LEVELS are mappings whose KEYS ARE THE DATA — an alias is named by the
#: project, and the agent columns are whichever of the seven a row fills in — so
#: `additional` is on for both, and `tier` is the one key a row declares by name.
#:
#: Typed only once collecting mode existed (T024/T025 recorded why). `load_models`
#: falls back to DEFAULT_MODELS when the file will not read, and under `coerce` one
#: misspelled key would have discarded the project's entire alias map in silence —
#: every `[model:…]` marker resolving to a shipped default, no error, no exit code,
#: and a bill that looks slightly wrong at the end of the month. Under `validate` the
#: bad row drops alone and the good rows still apply, which is what the fallback was
#: protecting in the first place.
#: `.dk/tags.yaml`. The project's principle tags and efficiency budgets.
#:
#: Typed only once collecting mode existed. `load_tags(strict=False)` drops a
#: malformed entry and honours the rest — "a broken tag should not make the CLI
#: unusable" — and under `coerce` one mistyped budget would have taken every tag in
#: the project with it. `identity="id"` is what reproduces the old hand-rolled
#: behaviour: a row that cannot name itself is dropped, anything else is repaired to
#: its default and reported.
VALID_SEVERITY: tuple[str, ...] = ("error", "warn", "info")
VALID_KINDS: tuple[str, ...] = ("grep", "command", "pytest", "file_exists", "manual")

_SCOPE = Mapping({
    "include": Field(Sequence(Str()), default=[]),
    "exclude": Field(Sequence(Str()), default=[]),
})

_TAG = Mapping(
    {
        "id": Field(Str(), required=True),
        "title": Field(Str(), default=""),
        "severity": Field(Enum(VALID_SEVERITY), default="error"),
        "active": Field(Bool(), default=False),
        "category": Field(Str(), default=""),
        "scope": Field(_SCOPE, default={}),
        # OPAQUE ON PURPOSE. An enforcement row is a discriminated union on `kind`:
        # a grep needs `pattern`, a command needs `run`, a file_exists needs `path`.
        # The type system has no union, and inventing one for a single file would be
        # the speculative layer the Constitution forbids. `_enforcement_from` already
        # states those rules and already collects, so it keeps them — the same split
        # Phase 2 made for gate-name uniqueness and the `secrets.yaml` rules.
        "enforce": Field(Sequence(Opaque()), default=[]),
        "guidance": Field(Str(), default=""),
    },
    identity="id",
)

_BUDGET = Mapping(
    {
        "id": Field(Str(), required=True),
        "title": Field(Str(), default=""),
        "enforcement": Field(Enum(("hard", "scored")), default="scored"),
        # `Sequence(Str())`, NOT `Sequence(CommandId())`, and the reason is the
        # default. An empty `applies_to` means "governs every command", so a bad
        # element being dropped would WIDEN the budget to everything — a stated
        # ceiling silently switching itself off. Narrowing on a typo is the
        # fail-safe direction and is what T041 tests; `_command_matches` compares an
        # unnormalizable name as written for exactly that reason. Reporting the typo
        # is worth having, but not at the price of the value it reports on.
        "applies_to": Field(Sequence(Str()), default=[]),
        "limits": Field(Mapping({}, additional=True), default={}),
        "routing": Field(Mapping({}, additional=True), default={}),
        "on_exceed": Field(Enum(("warn", "offload", "halt")), default="warn"),
        "active": Field(Bool(), default=True),
    },
    identity="id",
)

TAGS_SCHEMA = Mapping({
    "schema": Field(Str(), default=None),
    "version": Field(Int(), default=1),
    "tags": Field(Sequence(_TAG), default=[]),
    "budgets": Field(Sequence(_BUDGET), default=[]),
})

#: The model-tier vocabulary, in order from cheapest. Declared HERE rather than in
#: `tags/budgets.py` where it used to live, because two places now need it — the
#: MDLFL ceiling that compares tiers, and the schema that declares which values
#: `models.yaml` may hold — and the config layer is where a declared vocabulary
#: belongs (the same reason `AgentId` and `CommandId` are types rather than lists).
#:
#: Restating it here instead would have been a second authority for one fact, and it
#: would have drifted immediately: the first draft of this schema guessed three tiers
#: and DK006 rejected `bulk-mechanical` on a freshly scaffolded project — a shipped
#: alias failing its own audit, which is exactly the class of defect this feature
#: exists to end, caught by the check the feature built.
#:
#: `budgets.py` imports it from here. The reverse would cycle: `tags/model.py` reads
#: `tags.yaml` through this package.
TIER_ORDER: tuple[str, ...] = ("bulk", "cheap", "mid", "premium")

_MODEL_ROW = Mapping(
    {"tier": Field(Enum(TIER_ORDER), default=None)},
    additional=True,
)

MODELS_SCHEMA = Mapping({
    "models": Field(Mapping({}, values=_MODEL_ROW), default={}),
})

#: `execution.mode` — which transport a phase runs on. Read by
#: `dkify.config.execution_mode`, which falls back to `headless` on anything it does
#: not recognise; declaring it here is what makes that fallback REPORTED rather
#: than silent.
EXECUTION_MODES = ("headless", "interactive")
DEFAULT_EXECUTION_MODE = "headless"

#: `execution.timeout_s` / `execution.idle_timeout_s` (#373) — how long one headless agent
#: may run, and how long it may sit with no output and no file change, before its process
#: group is stopped and the run recorded as `timeout`. `0` disables either. Read by
#: `dkify.config.agent_timeouts`. Idle UNSET means 900s only for an agent with a live
#: signal (streaming output, or claude's session log) and off for one that buffers its
#: output until it exits; SET, it applies to every agent, at the risk of stopping a
#: buffered agent that is working silently.
DEFAULT_AGENT_TIMEOUT_S = 1800
#: 900, above claude's 600s maximum for one Bash call, which writes nothing while it runs.
DEFAULT_AGENT_IDLE_TIMEOUT_S = 900

#: `execution.escalate` / `max_escalations` / `escalation_chain` — the engine's retry
#: policy (`dkify implement run`, `dkify swarm run`), the same one dkd applies from
#: `.dk/distributor.yaml` (`dkd/retry_policy.py` is the one copy of the rules). A task whose
#: attempt ends in a retryable outcome runs again on the next alias of its kind's chain,
#: told what went wrong. ABSENT means off: a config written before these keys existed
#: keeps its single attempt. `init` writes `on`; `upgrade` backfills `off`.
ESCALATE_MODES = ("on", "off")
DEFAULT_ESCALATE = "off"
DEFAULT_MAX_ESCALATIONS = 1
#: The shipped chains, cheap to premium, in LANES (#414) — the same vocabulary, and the
#: same chains, as dkd's `escalation_chain` in `.dk/distributor.yaml`. A literal copy of
#: `dkd/lanes.py`'s `DEFAULT_CHAINS` (this module is imported before the templates tree can
#: be loaded); `tests/test_lanes.py` pins the two equal. Written by `init` and backfilled
#: by `upgrade` so the chain is visible in the file; the reader does NOT fall back to it —
#: no chain for a kind, no escalation for that kind.
DEFAULT_ESCALATION_CHAIN: dict[str, list[str]] = {
    "setup": ["fast", "mid"],
    "code": ["mid", "premium"],
    "test": ["fast", "mid"],
    "refactor": ["premium"],
    "docs": ["docs", "mid"],
}
#: The kinds a chain may be declared for: dkd's `IMPLEMENTER_KINDS`. `review` is the
#: reviewer's route, never an implementer's.
_CHAIN = Mapping({
    kind: Field(Sequence(ModelAlias()), default=None,
                doc=f"the lanes a failed {kind} task climbs, cheap to premium")
    for kind in ("setup", "code", "test", "docs", "refactor")
})

#: `execution.worktree_setup` / `worktree_setup_timeout_s` (#424) — the commands that give a
#: fresh task worktree the project's gitignored build outputs before its agent starts
#: (`dkd/worktree_setup.py`, the one copy, read by both paths). ABSENT means no setup, the
#: behaviour before the key existed. Neither `init` nor `upgrade` writes it.
DEFAULT_WORKTREE_SETUP_TIMEOUT_S = 600

#: `execution.gate_budget` / `gate_budget_timeout_s` (DKOSPLAT-101) — the machine-wide
#: worker slots every dkify gate shares (`pipeline/gate_budget.py`). The budget unset is
#: half the CPU cores, computed on the machine that runs the gate, so it has no constant.
#: The timeout bounds how long a gate waits for a free slot; it is generous because a
#: holder is always a live gate under its own `timeout_s`.
DEFAULT_GATE_BUDGET_TIMEOUT_S = 3600

#: `execution.goose.max_turns` / `max_tool_repetitions` (#453) — goose's own runaway guard,
#: passed on every headless `goose run` as `--max-turns` / `--max-tool-repetitions`. The
#: only in-process ceiling goose has (it has no dollar flag), so without them a looping run
#: spends until `timeout_s`. Read by `dkify.agents.goose.turn_caps`. Neither `init` nor
#: `upgrade` writes them; the defaults apply — except that `upgrade` moves a pre-3.0
#: `goose.max_turns` here. goose's built-in turn limit is 1000.
#:
#: 100, not higher: a looping run keeps emitting output, so the idle stop never fires and
#: the cap has to bite well inside `timeout_s` (1800s) to be worth anything — 100 turns
#: does at up to 18s a turn. dkd's own loop stops at 30.
DEFAULT_GOOSE_MAX_TURNS = 100
DEFAULT_GOOSE_MAX_TOOL_REPETITIONS = 5

_EXECUTION_GOOSE = Mapping({
    "max_turns": Field(Int(minimum=1), default=DEFAULT_GOOSE_MAX_TURNS,
                       doc="goose `--max-turns`: agent turns one headless run may take "
                           "without user input before goose stops it"),
    "max_tool_repetitions": Field(Int(minimum=1), default=DEFAULT_GOOSE_MAX_TOOL_REPETITIONS,
                                  doc="goose `--max-tool-repetitions`: identical consecutive "
                                      "tool calls before goose stops the loop"),
})

_EXECUTION = Mapping({
    "mode": Field(Enum(EXECUTION_MODES), default=DEFAULT_EXECUTION_MODE,
                  doc="headless spawns the agent CLI; interactive runs in the caller's session"),
    "escalate": Field(Enum(ESCALATE_MODES, false_means="off", true_means="on"),
                      default=DEFAULT_ESCALATE,
                      doc="on: a task that fails for a model reason (gate_failed, "
                          "reviewer_rejected, model_error, timeout, stuck_loop, turn_halt) "
                          "runs again on its row's [fallback:] lane, else one rung up "
                          "escalation_chain.<kind> from its [model:] lane (a starting rung, "
                          "not a pin; only --force-model pins a run); off: one attempt per "
                          "task"),
    "max_escalations": Field(Int(minimum=0), default=DEFAULT_MAX_ESCALATIONS,
                             doc="how many times one task may move up its chain"),
    "escalation_chain": Field(_CHAIN, default=None,
                              doc="per task kind, the .dk/models.yaml lanes to climb"),
    "timeout_s": Field(Int(minimum=0), default=DEFAULT_AGENT_TIMEOUT_S,
                       doc="wall-clock seconds one headless agent may run; 0 disables"),
    "idle_timeout_s": Field(Int(minimum=0), default=None,
                            doc="seconds with no agent output, file change or CPU use before "
                                "it is stopped; 0 disables. Unset: 900 for agents whose output "
                                "streams or whose transcript is watched (claude, codex), off "
                                "for agents that buffer output (gemini, qwen, cursor, goose). "
                                "Set, it applies to every agent and can stop a buffered agent "
                                "that is working silently"),
    "worktree_setup": Field(ShellCommands(), default=None,
                            doc="shell command(s) run in each new task worktree after `git "
                                "worktree add` and before its agent starts (swarm lanes, "
                                "implement run, dkd waves; once per in-place dkd walk), e.g. "
                                "`pnpm install --prefer-offline && pnpm -r build`. May only "
                                "write gitignored files; a failure stops the task as an "
                                "environment failure. Unset: no setup"),
    "worktree_setup_timeout_s": Field(Int(minimum=1), default=DEFAULT_WORKTREE_SETUP_TIMEOUT_S,
                                    doc="seconds all the worktree_setup commands together "
                                        "may take"),
    "goose": Field(_EXECUTION_GOOSE, default=None,
                   doc="turn caps passed to every headless `goose run`"),
    "gate_budget": Field(Int(minimum=1), default=None,
                         doc="worker slots all dkify gates on this machine share, across "
                             "projects and sessions; a gate gets at least one and is told "
                             "how many in DK_GATE_WORKERS and PYTEST_XDIST_AUTO_NUM_WORKERS. "
                             "Unset: half the CPU cores, at least 1"),
    "gate_budget_timeout_s": Field(Int(minimum=1), default=DEFAULT_GATE_BUDGET_TIMEOUT_S,
                                   doc="seconds a gate waits for a free slot before it fails "
                                       "as gate_unavailable"),
})

#: `jev:` — the TypeSafe Jev semantic gate (`.dk/scripts/typesafe/dk_jev.py`, the LAST gate
#: in `.dk/gates.yaml`). The script reads this block straight out of `.dk/config.yaml` — it
#: runs under `uv run --script` with no dkify import — and `dkify.jev.jev_settings` is the
#: in-process reader (`dkify check`). Jev is a negative filter and never approves: `shadow`
#: logs only, `enforce` blocks a confident fail, `off` makes no API call at all.
JEV_MODES = ("off", "shadow", "enforce")
JEV_ON_ERROR = ("open", "block")

_JEV = Mapping({
    "mode": Field(Enum(JEV_MODES, false_means="off"), default="shadow",
                  doc="off: no API call; shadow: log only, exit 0; enforce: exit 1 on a confident fail"),
    "model": Field(Str(), default="~typesafe/jev-latest",
                   doc="the Jev model asked first (OpenRouter id)"),
    "fallback_model": Field(Str(), default="typesafe/jev-1.13",
                            doc="asked when `model` is not found"),
    "on_error": Field(Enum(JEV_ON_ERROR), default="open",
                      doc="Jev unreachable: open exits 0, block exits 1"),
})

CONFIG_SCHEMA = Mapping({
    "refresh": Field(Mapping({
        "enabled": Field(Bool(), default=True),
        "ttl_hours": Field(Int(minimum=1), default=24),
    }), default={}),
    "name": Field(Str(), required=True),
    "ai": Field(Sequence(AgentId()), default=["claude"]),
    "version": Field(Str(), default=None, doc="the dkify version that built this scaffold"),
    # An enum, not a bool. Declared `Bool()` in Phase 1 and wrong from the day it
    # was written: `init` writes the string `"sequential"` or `"timestamp"`
    # (`scaffold/init.py:630`). Nothing caught it because nothing read
    # `config.yaml` *through the schema* — `read_config` is the shim — so the
    # declaration sat unexercised until DK006 ran it against a real scaffold and
    # reported every freshly-initialised project as broken. Exactly the class of
    # defect this feature exists to find, found in its own registry.
    "branch_numbering": Field(Enum(("sequential", "timestamp")), default="sequential"),
    # #434. `none`: dkify adds no author/trailer rule, the repo's own policy applies.
    "attribution": Field(Enum(("dkify", "none")), default="dkify",
                         doc="dkify: agents commit as the Dkify author with its trailer; "
                             "none: no rule from dkify — follow the repo's own policy"),
    "profile": Field(Str(), default=None),
    "profile_overrides": Field(Mapping({
        "add": Field(Sequence(CommandId()), default=[]),
        "remove": Field(Sequence(CommandId()), default=[]),
    }), default=None),
    "packs": Field(Sequence(Str()), default=[]),
    "mesh": Field(_MESH, default=None),
    "distributor": Field(_DISTRIBUTOR, default=None),
    "execution": Field(_EXECUTION, default=None),
    "decisions": Field(Enum(DECISION_MODES), default=DEFAULT_DECISIONS,
                       doc="auto: the agent answers clarify with the recommended option; "
                           "human: a person answers, and each answer is recorded as theirs"),
    "jev": Field(_JEV, default=None),
    # DKOSPLAT-103. `dkify clean` (`pipeline/task_cleanup.py`) removes Docker resources
    # labelled dk.run/dk.task/dk.worktree; these are the project's own label keys whose
    # value is a worktree path, removed once that path is gone.
    "clean": Field(Mapping({
        "worktree_labels": Field(Sequence(Str()), default=[],
                                 doc="Docker label keys whose value is a worktree path, e.g. "
                                     "`dkos.test-db`; `dkify clean` removes a container or "
                                     "volume carrying one once that absolute path no longer "
                                     "exists. The value `shared` is never removed"),
        "command": Field(Str(), default=None,
                         doc="the project's own reaper, run by `dkify clean` in the project "
                             "root, e.g. `bash scripts/test-db.sh --reap --yes`"),
        "dry_run_command": Field(Str(), default=None,
                                 doc="what `dkify clean --dry-run` runs instead, e.g. "
                                     "`bash scripts/test-db.sh --reap`"),
    }), default=None, doc="what `dkify clean` may remove beyond the dk.run labels"),
    # Spec 016 FR-008, D-016-02. The key absent (or `sources` absent) is None, which
    # `dkify.marketplace.sources` reads as the private default source; an explicit `[]`
    # means no sources. Duplicate and malformed locations are reported there (DK064).
    "marketplace": Field(Mapping({
        "sources": Field(Sequence(Str()), default=None,
                         doc="marketplace git locations: owner/repo, a git URL or a local "
                             "path; absent means data-kinetic/dkify-marketplace-private"),
    }), default=None, doc="where `dkify plugin` looks for plugins"),
    # `plane`, `telemetry` and `store` are built by their owner modules'
    # `default_*_block()` helpers and round-tripped by `upgrade`. Typing them
    # belongs with the loader that owns each (T027), not here.
    "plane": Field(Opaque(), default=None),
    "telemetry": Field(Opaque(), default=None),
    "store": Field(Opaque(), default=None),
    # Read by `agents/goose.py` (provider/model), which validates the shape itself. Older
    # scaffolds also wrote temperature/max_turns/subrecipes here; typing belongs with the
    # loader that owns the block, as for the three above, not in a guess made here.
    "goose": Field(Opaque(), default=None),
    # #299. Claude Code reads AGENTS.md on its own since v2.1.277, so dkify renders no
    # CLAUDE.md. `CLAUDE.md` here keeps a full copy for an older Claude Code.
    "claude": Field(Mapping({
        "context_file": Field(Enum(("AGENTS.md", "CLAUDE.md")), default="AGENTS.md",
                              doc="the file dkify renders Claude's context into; CLAUDE.md "
                                  "only for Claude Code older than 2.1.277"),
    }), default=None),
})

#: `.dk/gates.yaml`. Two modules read this file and neither knew about the
#: other: `pipeline/gates.py` parses `gates:`, `pipeline/reviewer.py` parses
#: `reviewer:`, each with its own `yaml.safe_load` and its own idea of what a
#: missing key means. That is the disease in miniature, so the schema covers
#: both keys rather than whichever one the migrating tranche happened to touch.
_GATE = Mapping({
    "name": Field(Str(), required=True),
    "command": Field(Str(), required=True),
    "must_exit": Field(Int(), default=0),
    # Positive by declaration. `load_gates` enforced this by hand afterwards.
    "timeout_s": Field(Int(minimum=1), default=120),
    "min_tests": Field(Int(minimum=0), default=None),
    "max_skips": Field(Int(minimum=0), default=None),
    "forbid_output": Field(Sequence(Str()), default=()),
    # DKOSPLAT-101: how many of the machine's gate-budget slots this gate asks for.
    "workers": Field(Int(minimum=1), default=None,
                     doc="slots this gate asks for from the machine's gate budget "
                         "(execution.gate_budget); it gets at least one. Unset: the whole "
                         "budget"),
})

_REVIEWER = Mapping({
    # Not an `enum`: this is a consent marker compared against one exact
    # schema id, and a project pinning an older one must read as "not
    # consented" rather than as a validation error.
    "schema": Field(Str(), default=None),
    "enabled": Field(Bool(), default=False),
    "allow_self_review": Field(Bool(), default=False),
    # The 1..1800 range lived in `pipeline/reviewer.py` and nowhere else.
    "timeout_s": Field(Int(minimum=1, maximum=1800), default=300),
    "agent": Field(AgentId(), default=None),
})

#: DKOSPLAT-103: the command run in the task's tree after every task, whatever its
#: outcome (`pipeline/task_cleanup.py`). Unset: no teardown, the behaviour before the key.
DEFAULT_TEARDOWN_TIMEOUT_S = 120

_TEARDOWN = Mapping({
    "command": Field(Str(), required=True,
                     doc="shell command, run in the task's tree with the gates' environment "
                         "(DK_RUN_ID, DK_TASK_ID, DK_WORKTREE), e.g. `bash scripts/test-db.sh "
                         "--teardown`"),
    "timeout_s": Field(Int(minimum=1), default=DEFAULT_TEARDOWN_TIMEOUT_S,
                       doc="seconds before its process group is stopped"),
})

GATES_SCHEMA = Mapping({
    "gates": Field(Sequence(_GATE), default=[]),
    "reviewer": Field(_REVIEWER, default=None),
    "teardown": Field(_TEARDOWN, default=None,
                      doc="run after every task that reached its agent (pass, fail or "
                          "cancel); its output goes to the task's transcript"),
})

#: `.dk/secrets.yaml` — `dk.secrets.v1`. It holds *declarations*, never values
#: ("Names and reasons only — never a value", `secrets.py:Binding`), which is
#: what makes it safe to read through the generic resolver at all.
#:
#: `secrets.py`'s docstring argued the validator had to be hand-rolled because
#: `additionalProperties: false` *with the nearest valid key named* is the whole
#: value of checking a file this small, and a generic validator's "Additional
#: properties are not allowed" tells you what is wrong and not what to write
#: instead. That argument is why `Mapping` suggests a closest match; the
#: requirement is met centrally now rather than once per file.
_SECRET_ROW = Mapping({
    "name": Field(Str(), required=True),
    "secret": Field(Bool(), default=True),
    "why": Field(Str(), default=""),
    "consumers": Field(Sequence(Str()), default=[]),
    "required": Field(Bool(), default=True),
    # Deliberately no `min_length`: "a credential bound nowhere is a row that
    # cannot be acted on — delete it, or name where it belongs" is advice the
    # generic "needs at least 1 entry" cannot carry, so `secrets.py` keeps that
    # check and its message.
    "targets": Field(Sequence(Enum(("deploy", "local"))), default=["deploy", "local"]),
})

SECRETS_SCHEMA = Mapping({
    "schema": Field(Str(), required=True),
    "store": Field(Mapping({
        "provider": Field(Enum(("doppler",)), default="doppler"),
        # Not decoration: one project name exists in two Doppler workspaces, so
        # an unqualified `project:` is ambiguous for exactly the project the
        # consolidation is named after (secrets.py:Store).
        "workspace": Field(Str(), default=""),
        "project": Field(Str(), default=""),
        "config": Field(Str(), default=""),
    }), default=None),
    "secrets": Field(Sequence(_SECRET_ROW), required=True),
})

#: `~/.dk/namespace.yaml` — the machine-scoped exemplar, and the file whose
#: version gate this phase fixes. `orgs` is keyed by org name and `projects` by
#: project name, so the *keys* are the data: `additional`/`values` rather than a
#: declared key set, justified here as the declaration site requires.
_REPOS = Sequence(PathField())
_PROJECT = Mapping({"repos": Field(_REPOS, default=[])})
_PROJECTS = Mapping({}, values=_PROJECT)
_PROGRAM = Mapping({"projects": Field(_PROJECTS, default=None)})
_ORG = Mapping({
    "projects": Field(_PROJECTS, default=None),
    "programs": Field(Mapping({}, values=_PROGRAM), default=None),
})

NAMESPACE_SCHEMA = Mapping({
    "version": Field(Int(), default=1),
    "orgs": Field(Mapping({}, values=_ORG), default=None),
})


# ---------- the registry ----------

REGISTRY: tuple[ConfigFile, ...] = (
    # --- project scope, typed ---
    ConfigFile(
        rel=".dk/config.yaml",
        owner="dkify.config",
        schema=CONFIG_SCHEMA,
        seeded=True,
        note="the project's own identity, profile and feature switches",
    ),
    ConfigFile(
        rel=".dk/pipelines/auto.yaml",
        owner="dkify.pipeline.auto",
        schema=AUTO_SCHEMA,
        seeded=True,
        note="the 2026-09-19 break happened here; `command` is a command-id",
    ),
    ConfigFile(
        rel=".dk/gates.yaml", layered="gates",
        owner="dkify.pipeline.gates",
        schema=GATES_SCHEMA,
        seeded=True,
        note="read by two modules — pipeline/gates.py for `gates:`, "
             "pipeline/reviewer.py for `reviewer:`",
    ),
    # --- project scope, registered but not yet typed (Phase 2 owns these) ---
    ConfigFile(
        rel=".dk/models.yaml", layered="models", owner="dkify.agents.models", seeded=True,
        schema=MODELS_SCHEMA,
        note="read COLLECTING, never fail-fast. The whole-file fallback to "
             "DEFAULT_MODELS was what made typing this unsafe until `validate` "
             "existed: one bad row must not take a project's alias map with it.",
    ),
    ConfigFile(
        rel=".dk/tags.yaml", owner="dkify.tags.model", seeded=True,
        schema=TAGS_SCHEMA,
        note="validated COLLECTING by `tags/model.py:validate`, never coerced. A "
             "malformed tag is dropped and the rest of the file is honoured, because "
             "a broken tag must not make the CLI unusable; `enforce[]` stays opaque "
             "here because it is a union on `kind` that a per-field schema cannot "
             "state.",
    ),
    ConfigFile(".dk/routing.yaml", "dkify.routing"),
    ConfigFile(".dk/prices.yaml", "dkify.distributor", seeded=True, layered="prices", schema=PriceTable()),
    ConfigFile(
        rel=".dk/secrets.yaml",
        owner="dkify.secrets",
        schema=SECRETS_SCHEMA,
        note="declarations only — never a credential value; see SECRET_RELS for "
             "why it is still not rendered",
    ),
    ConfigFile(".dk/distributor.yaml", "dkify.distributor", seeded=True),
    ConfigFile(".dk/plane-bindings.yaml", "dkify.packs.plane", seeded=True),
    ConfigFile(".dk/integrations/plane/map.yaml", "dkify.packs.plane"),
    ConfigFile(".dk/debug-e2e-config.json", "dkify.check", seeded=True),
    ConfigFile(".dk/debug-sweep-config.json", "dkify.check", seeded=True),
    ConfigFile(
        ".dk/manifest.json", "dkify.scaffold.manifest", generated=True,
        note="already fails closed on its own; registered so the orphan-key "
             "check (FR-011) can see it",
    ),
    ConfigFile(
        ".dk/runs", "dkify.ledger.store", record="dk.run.v1", authority="sqlite",
        note="D026: SQLite is the record. `run.json` and `index.jsonl` are "
             "projections — `Ledger.repair_projections` regenerates them from "
             "canonical rows, and `store/runs.py:ingest_file_runs` is a REPAIR "
             "tool, not the write path.",
    ),
    ConfigFile(
        ".dk/telemetry/sent.jsonl", "dkify.telemetry.journal",
        record="dk.telemetry.sent.v1", authority="jsonl",
        note="D026: the journal is the record. Append-only, survives a partial "
             "write, and nothing joins against it.",
    ),
    # --- machine scope ---
    ConfigFile(
        rel=".dk/namespace.yaml",
        owner="dkify.namespace",
        scope="machine",
        schema=NAMESPACE_SCHEMA,
        path_env="DK_NAMESPACE",
        version_key="version",
        version=1,
        migrations=(),
        note="the closed vocabulary behind agent session names; first instance "
             "of the one-directional version gate",
    ),
    ConfigFile(
        rel=".dk/sessions.jsonl",
        owner="dkify.sessions",
        scope="machine",
        path_env="DK_SESSIONS_LEDGER",
        record="dk.session.v1",
        authority="jsonl",
        note="D026: the file is the record. Appended by a SessionStart bash hook "
             "that must never block a session start and must survive a session "
             "dying abruptly — it cannot open a transaction, and an append-only "
             "line survives a partial write where a b-tree does not.",
    ),
    ConfigFile(
        rel=".dk/credentials.json",
        owner="dkify.auth",
        scope="machine",
        path_env="DK_CREDENTIALS",
        note="[NOLOG] secrets, mode 0600. Registered so precedence and provenance "
             "are declared; never rendered by `config explain`",
    ),
)

#: Entries whose values must never be printed by `config get`/`explain`, whatever
#: a schema would allow. [NOLOG].
SECRET_RELS: frozenset[str] = frozenset({".dk/credentials.json", ".dk/secrets.yaml"})

_BY_REL = {entry.rel: entry for entry in REGISTRY}


class UnknownConfigFile(KeyError):
    """A path nothing in the registry declares."""


def entry_for(rel: str) -> ConfigFile:
    try:
        return _BY_REL[rel]
    except KeyError:
        raise UnknownConfigFile(
            f"{rel!r} is not a declared config file; add it to dkify.config.registry"
        ) from None


def entries(scope: Scope | None = None, *, typed: bool | None = None) -> tuple[ConfigFile, ...]:
    out = REGISTRY
    if scope is not None:
        out = tuple(e for e in out if e.scope == scope)
    if typed is not None:
        out = tuple(e for e in out if e.typed is typed)
    return out


def is_registered(rel: str) -> bool:
    return rel in _BY_REL
