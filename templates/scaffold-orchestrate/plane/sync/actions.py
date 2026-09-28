"""Action types produced by the planner and consumed by the reconciler.

An Action is a pure description of one intended write. The planner emits them; the
reconciler executes them (or, under --dry-run, just reports them).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Action:
    op: str                     # create_epic | create_work_item | patch_work_item | ...
    local_ref: str
    plane_type: str             # epic | work_item | cycle | milestone
    payload: dict = field(default_factory=dict)
    plane_id: Optional[str] = None     # set for patches/attaches
    reason: str = ""            # human-readable why (drift summary)
    parent_ref: Optional[str] = None   # parent created by the same plan; id filled at push

    def to_dict(self):
        return {
            "op": self.op,
            "local_ref": self.local_ref,
            "plane_type": self.plane_type,
            "plane_id": self.plane_id,
            "reason": self.reason,
            "payload": self.payload,
            "parent_ref": self.parent_ref,
        }


@dataclass
class Conflict:
    local_ref: str
    plane_id: str
    detail: str

    def to_dict(self):
        return {"local_ref": self.local_ref, "plane_id": self.plane_id,
                "detail": self.detail}
