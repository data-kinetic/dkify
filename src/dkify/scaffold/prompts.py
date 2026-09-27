"""Choosing packs — the picker, and the panel that says what a choice will cost.

WHY THIS IS ITS OWN MODULE. Pack selection used to be a single `typer.prompt` that printed
every pack's full description (one of them is a paragraph) and asked for a comma-separated
string. A typo was `raise typer.Exit(1)` — the whole `dkify init` died, after doing nothing,
because someone wrote `gtn`. And `dkify pack add` had no picker at all, so the retrofit path
required knowing the exact slug in advance.

The parsing is separated from the prompting so it can be tested without a TTY: `parse_selection`
is pure, and `select_many` takes the read function as an argument. `scripted(...)` drives it
from a list of answers, which is how the re-prompt behaviour is asserted.

WHAT THE PANEL IS FOR. A pack is not free — it may want a Postgres database provisioned, four
environment variables, an MCP server wired into three agents' configs. All of that used to be
discovered afterwards, one `dkify check` warning at a time. The panel states it before anything
is written, with the exact commands to satisfy it.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Callable, Collection, Iterable, Mapping, Sequence

import typer
from rich.console import Console
from rich.table import Table

from dkify.output import console


class SelectionError(ValueError):
    """Input a human can fix. Always re-prompted, never fatal."""


class PromptAborted(RuntimeError):
    """EOF, a non-interactive stream, or attempts exhausted. The caller decides what that means.

    `init` treats it as "no packs, carry on" — dying over pack selection would throw away a
    scaffold that is otherwise complete. `pack add` treats it as exit 1, because adding a pack
    was the entire point of the invocation.
    """


@dataclass(frozen=True)
class Choice:
    key: str
    summary: str
    badges: tuple[str, ...] = ()
    n_commands: int = 0
    installed: bool = False
    detail: str = ""
    meta: Mapping = field(default_factory=dict)


_SENTENCE = re.compile(r"^(.*?[.!?])(?:\s|$)")
_RANGE = re.compile(r"^(\d+)-(\d+)$")


def summarize(manifest: Mapping, *, width: int = 50) -> str:
    """One line for the picker. Prefer an authored `summary:`; fall back to the description.

    The fallback is deliberately dumb — first sentence, truncated at a word boundary. An
    earlier version tried to strip the "<Category> harness — " prefix these descriptions tend
    to carry, on the theory that it restated the slug. It did not: for `cf` it deleted
    "Corporate-finance harness", which is the most informative four words in the line, and left
    a fragment starting mid-thought. Every shipped pack now authors a `summary:`, so the
    fallback only has to be inoffensive for packs written by someone else.
    """
    authored = (manifest.get("summary") or "").strip()
    if authored:
        text = authored
    else:
        description = (manifest.get("description") or "").strip()
        m = _SENTENCE.match(description)
        text = (m.group(1) if m else description).strip()
    if len(text) <= width:
        return text
    cut = text[:width].rsplit(" ", 1)[0].rstrip(" ,;:—-")
    return (cut or text[: width - 1]) + "…"


def badges(manifest: Mapping) -> tuple[str, ...]:
    """Compact requirement flags: what this pack will want from the machine."""
    requires = manifest.get("requires") or {}
    out: list[str] = []
    if requires.get("services"):
        out.append("svc:" + ",".join(requires["services"]))
    if requires.get("mcp"):
        out.append("mcp:" + ",".join(requires["mcp"]))
    if requires.get("env"):
        out.append(f"env:{len(requires['env'])}")
    if requires.get("consumes"):
        out.append("needs:" + ",".join(requires["consumes"]))
    return tuple(out)


def build_choices(registry: Mapping[str, dict], installed: Collection[str] = ()) -> list[Choice]:
    out: list[Choice] = []
    for manifest in registry.values():
        slug = manifest.get("slug", manifest.get("name"))
        out.append(
            Choice(
                key=slug,
                summary=summarize(manifest),
                badges=badges(manifest),
                n_commands=len(manifest.get("commands") or []),
                installed=slug in installed,
                detail=(manifest.get("description") or "").strip(),
                meta=manifest,
            )
        )
    return out


def render_choice_table(choices: Sequence[Choice], *, out: Console | None = None) -> None:
    out = out or console
    table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
    table.add_column("#", justify="right", style="dim", width=3)
    table.add_column("pack", style="cyan", no_wrap=True)
    table.add_column("what it is")
    table.add_column("cmds", justify="right", style="dim", width=4)
    table.add_column("needs", style="dim")
    for i, c in enumerate(choices, start=1):
        table.add_row(
            str(i),
            c.key + (" ✓" if c.installed else ""),
            c.summary,
            str(c.n_commands) or "",
            " · ".join(c.badges) or "—",
        )
    out.print(table)


def parse_selection(raw: str, choices: Sequence[Choice]) -> list[str]:
    """Turn what someone typed into slugs. Raises `SelectionError` with a fixable message.

    Accepts, in one answer: indices (`1,3`), inclusive ranges (`1-3`, either direction), slugs
    (`cf,gtm`), `all`/`*`, and `none`/`-`/blank. Separators are commas or whitespace, and
    matching is case-insensitive — because the cost of being strict here is a dead `init`.
    """
    by_key = {c.key.casefold(): c.key for c in choices}
    # A pack may declare a `name` that differs from its `slug`; accept either.
    for c in choices:
        name = str(c.meta.get("name", "")).casefold()
        if name:
            by_key.setdefault(name, c.key)

    tokens = [t for t in re.split(r"[,\s]+", raw.strip().casefold()) if t]
    if not tokens:
        return []

    if any(t in ("none", "-") for t in tokens):
        if len(tokens) > 1:
            raise SelectionError("`none` selects nothing, so it cannot be combined with a pack.")
        return []

    if any(t in ("all", "*") for t in tokens):
        if len(tokens) > 1:
            raise SelectionError("`all` already selects everything — drop the rest.")
        return [c.key for c in choices]

    picked: list[str] = []
    for token in tokens:
        # Slug first, so a pack whose slug happened to look like a range is never re-read
        # as one.
        if token in by_key:
            picked.append(by_key[token])
            continue

        if token.isdigit():
            picked.append(_by_index(int(token), choices, token))
            continue

        m = _RANGE.match(token)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo > hi:
                lo, hi = hi, lo
            for i in range(lo, hi + 1):
                picked.append(_by_index(i, choices, token))
            continue

        close = difflib.get_close_matches(token, list(by_key), n=1)
        hint = f" Did you mean `{close[0]}`?" if close else ""
        raise SelectionError(
            f"`{token}` is not a pack.{hint} "
            f"Available: {', '.join(c.key for c in choices)}."
        )

    # De-duplicated, and re-ordered into registry order so install order is deterministic
    # regardless of how the answer was typed.
    order = {c.key: i for i, c in enumerate(choices)}
    return sorted(dict.fromkeys(picked), key=lambda k: order[k])


def _by_index(i: int, choices: Sequence[Choice], token: str) -> str:
    if not 1 <= i <= len(choices):
        raise SelectionError(
            f"`{token}` is out of range — there {'is' if len(choices) == 1 else 'are'} "
            f"{len(choices)} pack{'' if len(choices) == 1 else 's'}, numbered 1 to {len(choices)}."
        )
    return choices[i - 1].key


def scripted(*answers: str) -> Callable[[str], str]:
    """A `read` function for tests: returns each answer in turn, then raises EOFError."""
    remaining = list(answers)

    def _read(_prompt: str) -> str:
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    return _read


def select_many(
    choices: Sequence[Choice],
    *,
    read: Callable[[str], str] | None = None,
    out: Console | None = None,
    attempts: int = 3,
    interactive: bool = True,
    preselected: Sequence[str] | None = None,
    title: str = "Domain packs",
    prompt: str = "packs",
) -> list[str]:
    """Show the table and read a selection, re-prompting until it parses.

    Raises `PromptAborted` on EOF, on a non-interactive stream, or once `attempts` are spent —
    never `typer.Exit`, so the caller keeps the decision about what an abort means.
    """
    if preselected:
        return list(preselected)
    if not interactive or not choices:
        raise PromptAborted("not interactive")

    out = out or console
    # `default=""`: with no default, click re-asks on an empty answer before it ever reaches
    # `parse_selection`, so the "blank for none" the prompt offers could never be given —
    # interactive init that took every default looped here until EOF.
    read = read or (lambda label: typer.prompt(label, default="", show_default=False))

    out.print(f"\n[bold]{title}[/bold] [dim](installable domain harnesses — pick none, one, or several)[/dim]")
    render_choice_table(choices, out=out)
    out.print(
        "  [dim]numbers (1,3) · ranges (1-3) · slugs (cf,gtm) · `all` · blank for none[/dim]"
    )

    for attempt in range(attempts):
        try:
            raw = read(prompt)
        except (EOFError, KeyboardInterrupt) as e:
            raise PromptAborted("no input available") from e
        try:
            return parse_selection(raw, choices)
        except SelectionError as e:
            out.print(f"  [yellow]{e}[/yellow]")
            if attempt == 0:
                # Re-print the table once: the error has usually scrolled it away.
                render_choice_table(choices, out=out)
    raise PromptAborted(f"no valid selection after {attempts} attempts")


# ---------- the confirmation panel ----------


@dataclass(frozen=True)
class InstallPlan:
    slugs: tuple[str, ...]
    services: tuple[str, ...]
    env_vars: tuple[tuple[str, str], ...]      # (VAR, owning slug)
    mcp: tuple[tuple[str, str, str], ...]      # (logical name, agent, config path)
    commands: int
    missing_consumes: tuple[tuple[str, str], ...]  # (selected pack, dependency it needs)
    followups: tuple[str, ...]


def install_plan(
    manifests: Sequence[Mapping],
    *,
    project_root,
    project_name: str,
    agents: Iterable[str],
    installed: Collection[str] = (),
) -> InstallPlan:
    """What installing this selection will require, aggregated across the whole selection."""
    from dkify.agents import INTEGRATIONS

    slugs = tuple(m.get("slug", m.get("name")) for m in manifests)
    services: list[str] = []
    env_vars: list[tuple[str, str]] = []
    mcp: list[tuple[str, str, str]] = []
    commands = 0
    missing: list[tuple[str, str]] = []

    selected = set(slugs) | set(installed)
    for m in manifests:
        slug = m.get("slug", m.get("name"))
        requires = m.get("requires") or {}
        for svc in requires.get("services") or []:
            if svc not in services:
                services.append(svc)
        for var in requires.get("env") or []:
            env_vars.append((var, slug))
        for logical in requires.get("mcp") or []:
            for agent in agents:
                integration_cls = INTEGRATIONS.get(agent)
                if integration_cls is None:
                    continue
                path = integration_cls().mcp_config_path(project_root)
                if path is not None:
                    mcp.append((logical, agent, str(path.relative_to(project_root))))
        commands += len(m.get("commands") or [])
        # `requires.consumes` was declared by the pitch pack and read by nothing. A pack that
        # reads another's ledger produces nothing useful without it, and finding that out at
        # the first command is the expensive way to learn it.
        for dep in requires.get("consumes") or []:
            if dep not in selected:
                missing.append((slug, dep))

    followups: list[str] = []
    if services:
        followups.append("dkify services up" + (" metabase" if "metabase" in services else ""))
    for m in manifests:
        slug = m.get("slug", m.get("name"))
        if "postgres" in ((m.get("requires") or {}).get("services") or []):
            followups.append(f"dkify services provision {project_name} {slug}")
    if env_vars:
        followups.append("cp .env.example .env.local   # then fill in the values")

    return InstallPlan(
        slugs=slugs,
        services=tuple(services),
        env_vars=tuple(env_vars),
        mcp=tuple(mcp),
        commands=commands,
        missing_consumes=tuple(missing),
        followups=tuple(followups),
    )


def render_install_plan(plan: InstallPlan, *, out: Console | None = None) -> None:
    out = out or console
    if not plan.slugs:
        return
    out.print(
        f"\n[bold]Installing:[/bold] [cyan]{', '.join(plan.slugs)}[/cyan] "
        f"[dim]({plan.commands} commands)[/dim]"
    )
    if plan.services:
        out.print(f"  services   [dim]needs[/dim] {', '.join(plan.services)}")
    if plan.env_vars:
        names = ", ".join(v for v, _ in plan.env_vars)
        out.print(f"  env        [dim]adds to .env.example:[/dim] {names}")
    if plan.mcp:
        seen = sorted({(logical, path) for logical, _agent, path in plan.mcp})
        for logical, path in seen:
            out.print(f"  mcp        [dim]{logical} →[/dim] {path}")
    for slug, dep in plan.missing_consumes:
        out.print(
            f"  [yellow]note[/yellow]       {slug} reads {dep}'s ledger, and {dep} is not "
            f"selected — {slug}'s commands will refuse until it is."
        )
    if plan.followups:
        out.print("\n  [dim]then:[/dim]")
        for cmd in plan.followups:
            out.print(f"    [cyan]{cmd}[/cyan]")
