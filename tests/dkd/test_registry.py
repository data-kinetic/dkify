"""T034 — registry validation rules."""

from __future__ import annotations

import pytest

from dkd.registry import Registry, RegistryError


def _base() -> dict[str, object]:
    return {
        "providers": {
            "nvidia": {"api_key_env": "NVIDIA_API_KEY", "base_url": "https://x"},
            "openai": {"api_key_env": "OPENAI_API_KEY"},
        },
        "models": {
            "alpha": {
                "provider": "nvidia",
                "id": "vendor/alpha",
                "thinking": True,
                "ctx": 1024,
                "tags": ["code", "family:alpha"],
            },
            "beta-reviewer": {
                "provider": "openai",
                "id": "openai/beta",
                "thinking": False,
                "ctx": 4096,
                "tags": ["review", "judge", "family:beta"],
            },
        },
    }


def test_load_basic() -> None:
    r = Registry.from_dict(_base())
    assert r.aliases() == ["alpha", "beta-reviewer"]
    assert r.reviewer_aliases() == ["beta-reviewer"]
    assert r.get("alpha").family == "alpha"
    assert r.get("beta-reviewer").is_reviewer_eligible


def test_missing_family_tag_rejected() -> None:
    cfg = _base()
    cfg["models"]["alpha"]["tags"] = ["code"]  # type: ignore[index]
    with pytest.raises(RegistryError, match="family:"):
        Registry.from_dict(cfg)


def test_two_family_tags_rejected() -> None:
    cfg = _base()
    cfg["models"]["alpha"]["tags"] = ["family:a", "family:b"]  # type: ignore[index]
    with pytest.raises(RegistryError, match="exactly one"):
        Registry.from_dict(cfg)


def test_unknown_provider_rejected() -> None:
    cfg = _base()
    cfg["models"]["alpha"]["provider"] = "ghost"  # type: ignore[index]
    with pytest.raises(RegistryError, match="provider"):
        Registry.from_dict(cfg)


def test_get_unknown_alias_lists_valid_aliases() -> None:
    r = Registry.from_dict(_base())
    with pytest.raises(RegistryError, match="alpha"):
        r.get("nope")


def test_assert_cross_family_blocks_same_family() -> None:
    cfg = _base()
    cfg["models"]["alpha-twin"] = {
        "provider": "nvidia",
        "id": "vendor/alpha-twin",
        "thinking": False,
        "ctx": 1024,
        "tags": ["review", "family:alpha"],
    }
    r = Registry.from_dict(cfg)
    with pytest.raises(RegistryError, match="FAMLY"):
        r.assert_cross_family("alpha", "alpha-twin")
    # …unless override.
    r.assert_cross_family("alpha", "alpha-twin", allow_self_review=True)


def test_assert_cross_family_passes_for_different_family() -> None:
    r = Registry.from_dict(_base())
    r.assert_cross_family("alpha", "beta-reviewer")
