"""Model registry — alias resolution, family-tag enforcement, reviewer eligibility."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelAlias:
    alias: str
    provider: str
    id: str
    thinking: bool
    ctx: int
    tags: tuple[str, ...]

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
            providers[name] = ProviderConfig(
                name=name,
                api_key_env=str(body["api_key_env"]),
                base_url=body.get("base_url"),
                default_headers=tuple(
                    (str(k), str(v)) for k, v in headers_raw.items()
                ),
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
            models[alias] = ModelAlias(
                alias=alias,
                provider=provider_name,
                id=str(body["id"]),
                thinking=bool(body.get("thinking", False)),
                ctx=int(body.get("ctx", 0)),
                tags=tags,
            )
        return cls(providers=providers, models=models)

    def aliases(self) -> list[str]:
        return sorted(self._models.keys())

    def reviewer_aliases(self) -> list[str]:
        return sorted(a for a, m in self._models.items() if m.is_reviewer_eligible)

    def get(self, alias: str) -> ModelAlias:
        try:
            return self._models[alias]
        except KeyError:
            valid = ", ".join(self.aliases())
            raise RegistryError(
                f"unknown alias {alias!r}. Valid aliases: {valid}"
            ) from None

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
