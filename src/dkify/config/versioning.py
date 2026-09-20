"""A version gate that degrades in one direction only.

THE BUG THIS GENERALISES FROM. `src/dkify/namespace.py` documents its rule in a
comment on `VERSION`:

    "A reader that finds a **higher** number refuses rather than guessing."

The code said `if version != VERSION` — an exact inequality, which refuses a
*lower* version too. So a v1 `~/.dk/namespace.yaml` failed closed against a v2
dkify, with no migration path in existence, and the error told the user to
upgrade the tool they had just upgraded. The implementation was stricter than
its own stated intent, and the two directions are not the same mistake:

  * **Higher than this reader understands — refuse.** Correct, and terminal on
    purpose. A newer writer may have used a field this reader does not know
    about; loading it would silently drop that field, and then the next write
    persists the loss. For a registry that resolves which project owns a repo,
    a half-understood file resolves a *wrong* answer, which is worse than no
    answer.
  * **Lower than this reader understands — migrate.** There is nothing to
    guess: this reader knows every version below its own and what changed
    between them. Refusing is simply a missing upgrade path.

Which is why the rule lives here and not in each reader. `namespace.py` was the
first instance; every registry entry that declares a `version_key` gets the same
behaviour without restating it (009 sequencing plan, Phase 1 addition).

MIGRATIONS ARE DECLARED, NOT INFERRED. A `Migration` is a pure function from one
version's document to the next, registered in a chain. Applying `1 -> 3` means
applying `1 -> 2` then `2 -> 3`; a gap in the chain is a programming error and
says so, rather than silently skipping a step. Nothing here writes to disk —
migration is in-memory on load, and persisting the rewritten file is a separate,
explicit act (`dkify upgrade`, Phase 6 T070).

No new runtime dependency (FR-008): this is a dict, a loop and a comparison.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


class VersionError(ValueError):
    """The declared version cannot be reconciled with this reader's."""


@dataclass(frozen=True)
class Migration:
    """One step forward. `apply` must not mutate its argument."""

    from_version: int
    to_version: int
    apply: Callable[[dict], dict]
    note: str = ""

    def __post_init__(self) -> None:
        if self.to_version != self.from_version + 1:
            raise ValueError(
                f"a migration is one step: {self.from_version} -> {self.to_version}"
            )


def declared_version(raw: dict, version_key: str, current: int) -> int:
    """The document's version, defaulting to `current` when the key is absent.

    An absent key means a file written before versioning existed, or one a human
    hand-wrote from the documentation. Defaulting to `current` treats it as
    contemporary, which is the assumption every existing reader already makes;
    defaulting to 0 would declare every such file ancient and send it through a
    migration chain it never needed.
    """
    value = raw.get(version_key, current)
    if isinstance(value, bool) or not isinstance(value, int):
        raise VersionError(f"{version_key} must be an integer, got {value!r}")
    if value < 1:
        raise VersionError(f"{version_key} must be positive, got {value}")
    return value


def gate(
    raw: dict,
    *,
    current: int,
    version_key: str = "version",
    migrations: tuple[Migration, ...] = (),
    what: str = "this file",
) -> dict:
    """Return `raw` at version `current`, or raise.

    Lower is migrated forward through the declared chain; equal is returned
    unchanged; higher refuses. The returned document always carries
    `version_key` set to `current`, so a caller cannot accidentally write back a
    migrated document still claiming its old version.
    """
    found = declared_version(raw, version_key, current)

    if found == current:
        return raw

    if found > current:
        raise VersionError(
            f"{what} declares {version_key} {found}; this dkify understands {current}. "
            "Upgrade dkify rather than editing the file — a newer writer may have used "
            "a field this version would silently drop, and a half-understood file is "
            "worse than no answer."
        )

    steps = {m.from_version: m for m in migrations}
    document = dict(raw)
    at = found
    while at < current:
        step = steps.get(at)
        if step is None:
            raise VersionError(
                f"{what} declares {version_key} {at}; this dkify understands {current}, "
                f"and no migration is declared from {at} to {at + 1}. This is a dkify "
                "defect, not a problem with the file."
            )
        document = step.apply(document)
        at = step.to_version

    document[version_key] = current
    return document
