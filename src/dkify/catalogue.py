"""Compare configured models against a provider catalogue. [NOLOG]

WHY THIS EXISTS. On 2026-09-19 the shipped `distributor.yaml` named three OpenRouter
models that the provider had retired — `anthropic/claude-4.6-sonnet-20260217`,
`anthropic/claude-4.7-opus-20260416`, `x-ai/grok-4.1-fast`. Nothing noticed. An id is
validated for shape, never for existence, so a dispatch to any of them fails at the
provider rather than at configuration time, and the failure arrives after an agent
invocation has already been paid for.

A fourth, `plan-premium`, pointed at `anthropic/claude-opus-4.1` while `prices.yaml`
claimed 5.00/25.00 per Mtok. The live rate was 15.00/75.00 — every plan estimate was
understating by 3x, and `run --estimate` reported it with exactly the confidence of a
correct number.

`prices_age_days()` already answers "has anyone looked recently". This answers the
question after it: "and was what they wrote still true".

NO NETWORK IN THIS MODULE. `compare()` takes a catalogue mapping. The caller fetches.
That keeps the comparison testable against a fixture and keeps `doctor`/`check` — which
promise not to touch the network — free to call the comparison half if they ever want to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

#: A pinned build carries a date suffix: `deepseek/deepseek-v4-flash-0731`. Pinning is the
#: house convention (never a moving tag), which is right and also means nothing notices
#: when `-0910` appears. Matched loosely — four digits at the end, after a hyphen.
_DATED = re.compile(r"^(?P<stem>.+)-(?P<date>\d{4})$")

Kind = Literal["retired", "price", "newer"]


@dataclass(frozen=True)
class Drift:
    kind: Kind
    alias: str
    model_id: str
    detail: str

    def __str__(self) -> str:  # pragma: no cover - display only
        return f"{self.kind}: {self.alias} ({self.model_id}) — {self.detail}"


def _rate(pricing: dict, key: str) -> float | None:
    try:
        return round(float(pricing[key]) * 1_000_000, 4)
    except (KeyError, TypeError, ValueError):
        return None


def compare(
    configured: dict[str, str],
    catalogue: dict[str, dict],
    prices: dict[str, dict] | None = None,
) -> list[Drift]:
    """Report how `configured` (alias -> model id) differs from `catalogue`.

    `catalogue` is `{model_id: {"pricing": {"prompt": str, "completion": str}}}` — the
    shape openrouter.ai/api/v1/models returns, keyed by id.

    Three kinds, in descending order of how much they cost you:

      retired  the id is not in the catalogue at all; a run will fail at the provider
      price    prices.yaml disagrees with the live rate for that id
      newer    the id is a dated pin and a later dated sibling exists
    """
    prices = prices or {}
    drifts: list[Drift] = []

    for alias, model_id in sorted(configured.items()):
        entry = catalogue.get(model_id)
        if entry is None:
            drifts.append(Drift("retired", alias, model_id, "not in the provider catalogue"))
            continue

        row = prices.get(alias) or {}
        live_in = _rate(entry.get("pricing") or {}, "prompt")
        live_out = _rate(entry.get("pricing") or {}, "completion")
        have_in = row.get("prompt_per_mtok")
        have_out = row.get("completion_per_mtok")
        if live_in is not None and have_in is not None:
            if float(have_in) != live_in or float(have_out or 0) != (live_out or 0):
                drifts.append(Drift(
                    "price", alias, model_id,
                    f"prices.yaml says {have_in}/{have_out} per Mtok, live is {live_in}/{live_out}",
                ))

        match = _DATED.match(model_id)
        if match:
            stem, date = match.group("stem"), match.group("date")
            newer = sorted(
                candidate for candidate in catalogue
                if (m := _DATED.match(candidate)) and m.group("stem") == stem
                and m.group("date") > date
            )
            if newer:
                drifts.append(Drift(
                    "newer", alias, model_id,
                    f"a later pinned build exists: {', '.join(newer)}",
                ))

    return drifts
