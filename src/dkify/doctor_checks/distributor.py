"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx


import yaml

from dkify.doctor import (
    Finding,
    _no_bytecode,
)


def distributor(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    config = ctx.config
    dist_cfg = config.get("distributor") or {}
    findings: list[Finding] = []
    # ---- DK030-035 distributor ---------------------------------------------
    #
    # `check` has warned about these since the distributor shipped; `doctor` had none of them,
    # which is backwards. The venv and the API keys are precisely what a fresh clone lacks, and
    # `doctor` is the command someone runs after a fresh clone.
    if dist_cfg.get("mode") == "on":
        from dkify.distributor import (
            configured_aliases,
            configured_providers,
            distributor_config,
            missing_env_vars,
            prices_staleness_note,
        )

        block = distributor_config(project_root)
        dist_yaml = project_root / block["config_path"]
        vendored_src = project_root / ".dk" / "distributor" / "src"
        venv = project_root / block["venv_path"]

        if not dist_yaml.exists():
            findings.append(
                Finding(
                    "error",
                    "DK030",
                    f"distributor.mode is 'on' but {block['config_path']} is missing",
                    "The registry, the routes and the gates all live in that file, so "
                    "`dkify distributor route/run/allocate` have nothing to resolve against. "
                    "Mode 'on' with no config is not 'disabled' — it is a dispatcher that "
                    "fails at the first command.",
                    "dkify upgrade --distributor on",
                )
            )
        else:
            if not (vendored_src / "dkd" / "router.py").is_file():
                findings.append(
                    Finding(
                        "warn",
                        "DK030",
                        "distributor.mode is 'on' but the vendored dkd runtime is not installed",
                        "Expected .dk/distributor/src/dkd/. Without it there is nothing to "
                        "bootstrap the venv from, and `dkify distributor run --estimate` — "
                        "which reads the source tree directly so a cost answer does not "
                        "require a two-minute install — cannot run at all.",
                        "dkify upgrade --distributor on",
                    )
                )

            providers: list[str] = []
            aliases: list[str] = []
            try:
                providers = configured_providers(project_root)
                aliases = configured_aliases(project_root)
            except yaml.YAMLError as e:
                findings.append(
                    Finding(
                        "error",
                        "DK031",
                        f"{block['config_path']} is not valid YAML",
                        str(e),
                        f"$EDITOR {block['config_path']}   # or: "
                        f"mv {block['config_path']} {block['config_path']}.bak && "
                        "dkify upgrade --distributor on",
                    )
                )
            else:
                if not providers or not aliases:
                    absent = " and ".join(
                        [
                            x
                            for x in (
                                "no providers" if not providers else "",
                                "no models" if not aliases else "",
                            )
                            if x
                        ]
                    )
                    findings.append(
                        Finding(
                            "warn",
                            "DK032",
                            f"{block['config_path']}: {absent} configured",
                            "Every route resolves through the model registry, so an empty one "
                            "makes every task unroutable. The shipped template declares three "
                            "providers and a full alias pool; a config with neither has been "
                            "emptied or half-written.",
                            f"mv {block['config_path']} {block['config_path']}.bak && "
                            "dkify upgrade --distributor on   # re-seeds the shipped template",
                        )
                    )
                elif (vendored_src / "dkd" / "router.py").is_file():
                    # DK031 — THE SEED THAT WAS BORN INVALID.
                    #
                    # `templates/scaffold/distributor.yaml` shipped in a state where
                    # `DistributorConfig.load()` raised `RegistryError` on every fresh project,
                    # so `route`, `run` and `allocate` were dead on arrival and nothing said so:
                    # the file exists, it parses as YAML, `check` reports providers and models,
                    # and the failure only appears the first time somebody dispatches a task.
                    # The template is fixed, but `distributor.yaml` is SEEDED — written once,
                    # never refreshed — so every project generated before the fix still carries
                    # the broken copy and no upgrade will replace it.
                    #
                    # Which is why this loads the project's own config through the project's own
                    # vendored loader rather than re-validating it here: a second implementation
                    # of the registry rules would drift from the one that actually decides.
                    #
                    # Imported defensively. A diagnostic must never crash on the thing it is
                    # diagnosing, and every failure mode here — a half-vendored tree, a newer
                    # Python's syntax, an import that pulls a dependency the venv was meant to
                    # provide — is a property of the tree being examined, not of dkify.
                    try:
                        with _no_bytecode():
                            from dkify.distributor import _vendored_dkd

                            dkd = _vendored_dkd(project_root)
                            dkd.config.DistributorConfig.load(dist_yaml)
                    except Exception as e:  # noqa: BLE001 — see above
                        findings.append(
                            Finding(
                                "error",
                                "DK031",
                                f"{block['config_path']} is rejected by the dkd runtime",
                                f"{type(e).__name__}: {e}. The file parses and lists "
                                f"{len(aliases)} alias(es), so `check` and `status` look "
                                "healthy — but `route`, `run` and `allocate` all call this "
                                "loader first and will fail on the first task. Projects "
                                "scaffolded before the template was corrected carry a seed that "
                                "fails exactly here; `distributor.yaml` is written once and "
                                "never refreshed, so no upgrade has replaced it.",
                                f"mv {block['config_path']} {block['config_path']}.bak && "
                                "dkify upgrade --distributor on   # re-seeds the fixed template",
                            )
                        )

                # DK033 — `missing_env_vars` already resolves against `.env.local` as well as
                # the process environment, in dkd's own precedence (`_dkd_sees`): the process
                # environment always wins, even when it holds an EMPTY value. Do not additionally
                # filter with `env_set` here — `env_set` is OR-semantics (process env OR
                # .env.local) and so silently cleared exactly the case dkd cannot see: a key
                # exported empty in this shell but set in `.env.local`. `check` warns on that
                # case (it calls `missing_env_vars` directly); `doctor` used to say nothing,
                # which is a bug report about the tools, not about the project.
                unset = missing_env_vars(project_root)
                if unset:
                    findings.append(
                        Finding(
                            "warn",
                            "DK033",
                            f"distributor: {len(unset)} provider key(s) unset",
                            f"{', '.join(unset)} — not visible to dkd: unset, or exported empty "
                            "in this shell. Routing and estimates work without them; the moment "
                            "a task is dispatched to that provider it fails on authentication.",
                            "cp .env.example .env.local   # then fill in the provider keys",
                        )
                    )

        if not venv.exists():
            # Name a command that EXISTS, and prefer the script when the project carries it:
            # `--bootstrap` on a passthrough builds the venv and then runs that subcommand,
            # which is the right offer mid-workflow but a strange thing to recommend to someone
            # who only wants the environment.
            script = (
                project_root / ".dk" / "scripts" / "bash" / "distributor-bootstrap.sh"
            )
            remedy = (
                f"bash {script.relative_to(project_root)}"
                if script.is_file()
                else "dkify distributor report --bootstrap"
            )
            findings.append(
                Finding(
                    "warn",
                    "DK034",
                    "distributor: the dkd venv is not bootstrapped",
                    f"Nothing at {block['venv_path']}, so `route`, `run`, `allocate`, `report` "
                    "and `sync-models` all stop at 'dkd binary not found'. This is the single "
                    "most common state of a fresh clone: the venv is machine-local and never "
                    "travels with the repository. Any distributor command also takes "
                    "`--bootstrap` to build it in passing.",
                    remedy,
                )
            )

        # DK035 — info, not warn. Stale prices do not stop anything running; they make every
        # cost figure quietly wrong, which is a different and quieter kind of harm.
        note = prices_staleness_note(project_root)
        if note:
            findings.append(
                Finding(
                    "info",
                    "DK035",
                    "distributor: the price table is stale",
                    f"{note}. Nothing fails — a quote off year-old rates renders exactly as "
                    "confidently as a correct one, which is the problem.",
                    "dkify distributor sync-models",
                )
            )

    return findings
