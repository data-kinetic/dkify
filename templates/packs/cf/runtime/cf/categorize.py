"""Spend categorization.

A transaction's category is decided by, in order:
  1. an explicit rule in templates/rules.yaml (substring match on name / merchant_name),
  2. a mapping from Plaid's personal_finance_category.primary,
  3. fallback "other".

Rules win so the operator can correct miscategorizations without touching code.
"""
from __future__ import annotations

from functools import lru_cache

import yaml

from ._ctx import cf_root, config, resolve

# Plaid personal_finance_category.primary -> our budget buckets.
_PFC_MAP = {
    "INCOME": "income",
    "TRANSFER_IN": "transfer",
    "TRANSFER_OUT": "transfer",
    "LOAN_PAYMENTS": "financing",
    "BANK_FEES": "fees",
    "ENTERTAINMENT": "other",
    "FOOD_AND_DRINK": "travel",
    "GENERAL_MERCHANDISE": "other",
    "GENERAL_SERVICES": "software",
    "GOVERNMENT_AND_NON_PROFIT": "other",
    "RENT_AND_UTILITIES": "infrastructure",
    "TRANSPORTATION": "travel",
    "TRAVEL": "travel",
    "PERSONAL_CARE": "other",
    "MEDICAL": "other",
    "HOME_IMPROVEMENT": "other",
}


@lru_cache(maxsize=1)
def _rules() -> list[tuple[str, str]]:
    # config stores rules_file as a repo-root-relative path under .dk-cf; resolve robustly.
    rules_file = config()["spend"].get("rules_file", ".dk-cf/templates/rules.yaml")
    candidates = [resolve(rules_file), cf_root() / "templates" / "rules.yaml"]
    for c in candidates:
        if c.exists():
            data = yaml.safe_load(c.read_text()) or {}
            return [(k.lower(), v) for k, v in (data.get("rules") or {}).items()]
    return []


def categorize(name: str | None, merchant: str | None, pfc_primary: str | None) -> str:
    text = f"{name or ''} {merchant or ''}".lower()
    for needle, category in _rules():
        if needle in text:
            return category
    if pfc_primary:
        return _PFC_MAP.get(pfc_primary, "other")
    return "other"
