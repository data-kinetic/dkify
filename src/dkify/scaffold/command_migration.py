"""Preserve legacy command bodies before rendering their replacement. [NOLOG]"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
import uuid

from dkify.commands import canonical_name, load_catalog
from dkify.scaffold import manifest as mf
from dkify.scaffold import retirement as safe


@dataclass
class Action:
    rel: str
    state: tuple | None
    destination: str | None = None


@dataclass
class Migration:
    actions: list[Action] = field(default_factory=list)
    projected: dict[str, str] = field(default_factory=dict)
    blocked: list[str] = field(default_factory=list)


def _regular(root, rel):
    try:
        state = safe._state(root, rel)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(state[0][2]):
        raise OSError(f'not a regular command body: {rel}')
    return state


def _read(root, rel, expected):
    with safe._parent(root, rel) as (fd, name):
        if safe._state_at(fd, name, rel) != expected:
            raise OSError(f'command changed during analysis: {rel}')
        source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(source, 'rb') as stream:
            content = stream.read()
        if mf.sha256_bytes(content) != expected[1] or safe._state_at(fd, name, rel) != expected:
            raise OSError(f'command changed during analysis: {rel}')
        return content.decode('utf-8')


def plan_migration(root: Path, manifest: mf.Manifest, templates: Path) -> Migration:
    plan = Migration()
    if manifest.state in mf.REFUSED_STATES:
        plan.blocked.append('command migration requires a supported manifest schema')
        return plan
    from dkify.scaffold.command_release_hashes import KNOWN_RELEASE_BODIES
    names = {s.name for s in load_catalog(templates)}
    candidates = {rel for rel in manifest.entries if Path(rel).parent == Path('.dk/commands') and rel.endswith('.md')}
    try:
        with safe._parent(root, '.dk/commands/.inventory') as (fd, _):
            candidates.update(f'.dk/commands/{name}' for name in os.listdir(fd) if name.endswith('.md'))
    except FileNotFoundError:
        pass
    except OSError as exc:
        plan.blocked.append(f'.dk/commands: {exc}')
        return plan
    destinations = {}
    for rel in sorted(candidates):
        try:
            state = _regular(root, rel)
            if state is None:
                plan.actions.append(Action(rel, None))
                continue
            name = canonical_name(Path(rel).stem)
            if name not in names:
                raise OSError(f'unknown command preserved; relocate it explicitly: {rel}')
            entry = manifest.entries.get(rel)
            pristine = (entry is not None and entry.cls == 'generated' and entry.owner == 'core'
                        and not entry.tree and entry.sha256 == state[1])
            pristine = pristine or state[1] in KNOWN_RELEASE_BODIES.get(rel, ())
            pristine = pristine or mf.sha256_file(templates / 'commands' / f'{name}.md') == state[1]
            destination = None
            if not pristine:
                destination = f'.dk/overrides/commands/{name}.md'
                existing = _regular(root, destination)
                if existing is not None and existing[1] != state[1]:
                    raise OSError(f'command collision: {rel} and {destination}; both preserved')
                if destination in destinations and destinations[destination] != state[1]:
                    raise OSError(f'command collision: {rel} and another legacy copy for {destination}')
                destinations[destination] = state[1]
                plan.projected[name] = _read(root, rel, state)
            plan.actions.append(Action(rel, state, destination))
        except (OSError, UnicodeError, ValueError) as exc:
            plan.blocked.append(f'{rel}: {exc}')
    # Project the post-migration view, even when a pristine legacy body differs from wheel.
    for name in names:
        if name in plan.projected:
            continue
        rel = f'.dk/overrides/commands/{name}.md'
        try:
            existing = _regular(root, rel)
            plan.projected[name] = (_read(root, rel, existing) if existing else
                                    (templates / 'commands' / f'{name}.md').read_text())
        except (OSError, UnicodeError) as exc:
            plan.blocked.append(f'{rel}: {exc}')
    return plan


def apply_migration(root: Path, plan: Migration, manifest: mf.Manifest) -> None:
    """Preserve all edited sources before removing any; retry without replacing overrides."""
    if plan.blocked:
        return
    for action in plan.actions:
        if action.destination:
            existing = _regular(root, action.destination)
            if existing is None:
                # Publish only a complete, verified copy; an interruption never creates
                # a partial active override. Exclusive link publication cannot replace it.
                staging = str(Path(action.destination).with_name(f'.dkify-{uuid.uuid4().hex}.pending'))
                safe._copy(root, action.rel, staging, action.state)
                staged = _regular(root, staging)
                with safe._parent(root, staging) as (fd, name):
                    if safe._state_at(fd, name, staging) != staged:
                        raise OSError(f'override staging changed: {staging}')
                    os.link(name, Path(action.destination).name, src_dir_fd=fd, dst_dir_fd=fd,
                            follow_symlinks=False)
                    os.fsync(fd)
                    os.unlink(name, dir_fd=fd)
                    os.fsync(fd)
            elif existing[1] != action.state[1]:
                raise OSError(f'override changed: {action.destination}')
    for action in plan.actions:
        if action.state is not None:
            if action.destination:
                saved = _regular(root, action.destination)
                if saved is None or saved[1] != action.state[1]:
                    raise OSError(f'override verification failed: {action.destination}')
            safe._unlink(root, action.rel, action.state)
        mf.forget(manifest, action.rel)
