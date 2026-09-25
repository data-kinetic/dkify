"""Model registry — alias resolution, family-tag enforcement, reviewer eligibility."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from dkd.lanes import lookup as lane_lookup
from dkd.providers.preferences import DEFAULT_OPENROUTER_PREFERENCES, validate_preferences

#: The provider name the executor builds an OpenRouter client for.
OPENROUTER = "openrouter"

#: Valid values for a model's `reasoning_effort:`; passed straight to `kwargs_for`.
REASONING_EFFORTS = frozenset({"low", "medium", "high"})


def _is_openrouter(name: str, base_url: object) -> bool:
    """By name, or by endpoint: a block named `or` pointing at openrouter.ai still talks
    to OpenRouter, and silently skipping its preferences would re-admit the fp4 hosts."""
    return name == OPENROUTER or "openrouter.ai" in str(base_url or "")


@dataclass(frozen=True)
class ModelAlias:
    alias: str
    provider: str
    id: str
    thinking: bool
    ctx: int
    tags: tuple[str, ...]
    #: OpenRouter `provider` routing object sent with every request for this alias.
    #: Excluded from eq/hash: it is a dict, and identity is the alias.
    provider_preferences: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)
    #: `low` | `medium` | `high`, passed to `kwargs_for`'s `effort=` kwarg. Validated at
    #: load (see `REASONING_EFFORTS`); a typo raises `RegistryError` rather than being
    #: silently sent to OpenRouter.
    reasoning_effort: str = "medium"

    @property
    def family(self) -> str:
        for t in self.tags:
            if t.startswith("family:"):
                return t.split(":", 1)[1]
        # Caller validates this never happens (see Registry.from_dict).
        raise ValueError(f"alias {self.alias!r} has no family:* tag")

    @property
    def is_reviewer_eligible(self) -> bool:
        return any(t in {"review", "judge"} for t in self.tags)


class RegistryError(ValueError):
    pass


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key_env: str
    base_url: str | None = None
    default_headers: tuple[tuple[str, str], ...] = ()
    provider_preferences: tuple[tuple[str, Any], ...] = ()


def _prefs(where: str, raw: object) -> dict[str, Any]:
    try:
        return validate_preferences(where, raw)
    except ValueError as e:
        raise RegistryError(str(e)) from None


class Registry:
    """Loaded view of `distributor.yaml`'s `providers` and `models` sections."""

    def __init__(
        self,
        providers: dict[str, ProviderConfig],
        models: dict[str, ModelAlias],
    ) -> None:
        self._providers = providers
        self._models = models

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Registry:
        providers_raw = raw.get("providers") or {}
        if not isinstance(providers_raw, dict):
            raise RegistryError("providers must be a mapping")
        providers: dict[str, ProviderConfig] = {}
        for name, body in providers_raw.items():
            if not isinstance(body, dict) or "api_key_env" not in body:
                raise RegistryError(f"provider {name!r}: missing api_key_env")
            headers_raw = body.get("default_headers") or {}
            if not isinstance(headers_raw, dict):
                raise RegistryError(
                    f"provider {name!r}: default_headers must be a mapping"
                )
            is_or = _is_openrouter(name, body.get("base_url"))
            if "provider_preferences" in body:
                if not is_or:
                    raise RegistryError(
                        f"provider {name!r}: provider_preferences is OpenRouter-only"
                    )
                prefs = _prefs(f"providers.{name}", body["provider_preferences"])
            else:
                # deepcopy: `dict(...)` only copies the top level, so every provider that
                # takes the default would share the SAME `quantizations` list object as
                # the module constant and every other such provider. Mutating one alias's
                # list in place would silently mutate them all.
                prefs = copy.deepcopy(DEFAULT_OPENROUTER_PREFERENCES) if is_or else {}
            providers[name] = ProviderConfig(
                name=name,
                api_key_env=str(body["api_key_env"]),
                base_url=body.get("base_url"),
                default_headers=tuple(
                    (str(k), str(v)) for k, v in headers_raw.items()
                ),
                provider_preferences=tuple(prefs.items()),
            )

        models_raw = raw.get("models") or {}
        if not isinstance(models_raw, dict) or not models_raw:
            raise RegistryError("models must be a non-empty mapping")
        models: dict[str, ModelAlias] = {}
        for alias, body in models_raw.items():
            if not isinstance(body, dict):
                raise RegistryError(f"model {alias!r}: must be a mapping")
            for required in ("provider", "id", "tags"):
                if required not in body:
                    raise RegistryError(f"model {alias!r}: missing {required}")
            tags = tuple(body["tags"])
            family_tags = [t for t in tags if t.startswith("family:")]
            if len(family_tags) != 1:
                raise RegistryError(
                    f"model {alias!r}: exactly one 'family:<name>' tag required, "
                    f"got {family_tags!r}"
                )
            provider_name = str(body["provider"])
            if provider_name not in providers:
                raise RegistryError(
                    f"model {alias!r}: provider {provider_name!r} not declared in providers:"
                )
            # deepcopy: every model under a provider that doesn't override preferences
            # would otherwise share list-valued entries with every other model under
            # that same provider (and, via it, with the module default too).
            prefs = copy.deepcopy(dict(providers[provider_name].provider_preferences))
            if "provider_preferences" in body:
                provider = providers[provider_name]
                if not _is_openrouter(provider_name, provider.base_url):
                    raise RegistryError(
                        f"model {alias!r}: provider_preferences is OpenRouter-only"
                    )
                prefs.update(_prefs(f"models.{alias}", body["provider_preferences"]))
            ctx = body.get("ctx")
            if type(ctx) is not int or ctx <= 0:
                raise RegistryError(
                    f"model {alias!r}: ctx must be a positive integer (the context window in "
                    f'tokens), got {ctx!r} — add "ctx: <tokens>" under models.{alias} in '
                    f".dk/distributor.yaml"
                )
            reasoning_effort = str(body.get("reasoning_effort", "medium"))
            if reasoning_effort not in REASONING_EFFORTS:
                raise RegistryError(
                    f"model {alias!r}: reasoning_effort must be one of "
                    f"{', '.join(sorted(REASONING_EFFORTS))}, got {reasoning_effort!r}"
                )
            models[alias] = ModelAlias(
                alias=alias,
                provider=provider_name,
                id=str(body["id"]),
                thinking=bool(body.get("thinking", False)),
                ctx=ctx,
                tags=tags,
                provider_preferences=prefs,
                reasoning_effort=reasoning_effort,
            )
        return cls(providers=providers, models=models)

    def aliases(self) -> list[str]:
        return sorted(self._models.keys())

    def reviewer_aliases(self) -> list[str]:
        return sorted(a for a, m in self._models.items() if m.is_reviewer_eligible)

    def get(self, alias: str) -> ModelAlias:
        """The model for `alias` — a lane (`mid`), or a pre-3.0 alias of one (`sonnet`),
        whichever spelling the roster uses (`dkd/lanes.py`, #414). The returned model's
        `.alias` is the roster's own key: callers compare THAT, never the spelling asked."""
        key = lane_lookup(self._models, alias)
        if key is None:
            valid = ", ".join(self.aliases())
            raise RegistryError(
                f"unknown alias {alias!r}: no model lane or alias of that name. Valid "
                f"aliases: {valid}. Map a lane in .dk/models.yaml (its `dkd` column)"
            ) from None
        return self._models[key]

    def provider(self, name: str) -> ProviderConfig:
        try:
            return self._providers[name]
        except KeyError:
            raise RegistryError(f"unknown provider {name!r}") from None

    def assert_cross_family(
        self,
        implementer_alias: str,
        reviewer_alias: str,
        *,
        allow_self_review: bool = False,
    ) -> None:
        """Enforce [FAMLY]: reviewer.family != implementer.family."""
        impl = self.get(implementer_alias)
        review = self.get(reviewer_alias)
        if impl.family == review.family and not allow_self_review:
            raise RegistryError(
                f"[FAMLY] reviewer {reviewer_alias!r} (family={review.family!r}) "
                f"shares family with implementer {implementer_alias!r}; "
                "pass --allow-self-review to override."
            )
