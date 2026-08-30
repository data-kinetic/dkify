"""The link table — `.dk/integrations/plane/map.yaml`.

The single source of identity between local refs and Plane ids, and the ONLY local
file this package writes. Keyed by canonical local_ref (never titles). Persisted
incrementally so a mid-run crash leaves a consistent partial map.

Schema (see .dk/memory/plane-schema-mapping.md):

    version: 1
    binding: { workspace_slug, project_id, base_url, feature }
    writes_confirmed: false        # flipped true by `bind` once endpoints confirmed
    links:
      - { local_ref, plane_type, plane_id, last_synced, etag, extra? }
    schema_cache: { ... }
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import yaml


class MapTable:
    def __init__(self, path, data=None):
        self.path = path
        self.data = data or {
            "version": 1,
            "binding": {},
            "writes_confirmed": False,
            "links": [],
            "schema_cache": {},
        }
        self._index = {l["local_ref"]: l for l in self.data.get("links", [])}

    # -- load / save ----------------------------------------------------------
    @classmethod
    def load(cls, path):
        if not os.path.isfile(path):
            return cls(path)
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        data.setdefault("version", 1)
        data.setdefault("binding", {})
        data.setdefault("writes_confirmed", False)
        data.setdefault("links", [])
        data.setdefault("schema_cache", {})
        return cls(path, data)

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self.data["links"] = list(self._index.values())
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            yaml.safe_dump(self.data, fh, sort_keys=False, default_flow_style=False)
        os.replace(tmp, self.path)  # atomic

    # -- binding / gate -------------------------------------------------------
    def set_binding(self, *, workspace_slug, project_id, base_url, feature):
        self.data["binding"] = {
            "workspace_slug": workspace_slug,
            "project_id": project_id,
            "base_url": base_url,
            "feature": feature,
        }

    @property
    def writes_confirmed(self):
        return bool(self.data.get("writes_confirmed"))

    def set_writes_confirmed(self, value):
        self.data["writes_confirmed"] = bool(value)

    # -- schema cache ---------------------------------------------------------
    def set_schema_cache(self, cache):
        cache = dict(cache)
        cache["fetched_at"] = _now()
        self.data["schema_cache"] = cache

    @property
    def schema_cache(self):
        return self.data.get("schema_cache") or {}

    # -- links ----------------------------------------------------------------
    def get(self, local_ref):
        return self._index.get(local_ref)

    def upsert(self, local_ref, *, plane_type, plane_id, etag=None, extra=None):
        row = self._index.get(local_ref)
        if row is None:
            row = {"local_ref": local_ref}
            self._index[local_ref] = row
        row.update({
            "plane_type": plane_type,
            "plane_id": plane_id,
            "last_synced": _now(),
            "etag": etag,
        })
        if extra:
            row["extra"] = {**(row.get("extra") or {}), **extra}
        return row

    def prune(self, local_ref):
        return self._index.pop(local_ref, None)

    def links(self):
        return list(self._index.values())


def _now():
    return datetime.now(timezone.utc).isoformat()
