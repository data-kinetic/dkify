"""The plugin registration vocabulary — the closed sets `dk.plugin.registration.v1` names.

WHY THIS FILE EXISTS, AND WHY IT IS NOT A JSON FILE

A plugin registration is the one record in this system with **two stores**: dkify's
filesystem registry and Carbon's `/orgs/:orgId/plugins`. Two stores mean two validators,
and two validators mean the enums can drift apart while both sides stay green — each
validating against its own copy. `dk.run.v2` had already reached four inline copies that
agreed only by luck before #182 extracted them; nothing in either repo would have caught
it had they drifted.

So the vocabulary lives here, in Python, and `dkify.schemas.registration_schema()`
projects it to `schemas/dk.plugin.registration.v1.json`. `python -m dkify.schemas --check`
fails CI on any difference. That is the pinning mechanism the record contract needs and
the reason a *copied* JSON file would have been worse than useless: dropping one into
`schemas/` fails the drift check by design, because that directory is generated output.

The tuples below are ordered as the contract states them, not alphabetically. The order is
part of the projection, so re-sorting one is a visible diff rather than a silent rewrite.

Authoritative prose:

    .dk/specs/013-pack-harness-catalog/contracts/plugin-registry.md   (the normative sketch)
    .dk/specs/013-pack-harness-catalog/contracts/vocabulary.md        (normative; "forbidden
                                                                       substitutions" binds)

Where this file and that prose disagree, the prose is the spec and this file is the bug.

SEQUENCING, and it is load-bearing: as of 2026-09-19 those two files are on the branch
`spec/013-pack-harness-catalog` and NOT on main. That branch should land before or with
this one. A generated contract on main whose stated authority is not in the repo is a
weaker version of the problem this file exists to fix — the projection would be
uncheckable against the spec it projects. Nothing here imports them at runtime, so this
module is correct standing alone; it is the AUDIT trail that is incomplete until 013 lands.
"""

from __future__ import annotations

import re

#: The record discriminator. Stamped by the writer, required on every record.
SCHEMA = "dk.plugin.registration.v1"

#: Who may list and install. NOT a statement about which database a pack uses —
#: `shared` visibility and a shared Postgres are different things (D006, and the
#: "forbidden substitutions" list in contracts/vocabulary.md).
VISIBILITY = ("shared", "private", "community")

#: Where the registration and its blob live. A record names its store and may be
#: mirrored into the other with the same id and digest.
STORES = ("dkify", "api")

#: How the package got here. Decides, with visibility, what trust the server derives.
ORIGINS = ("template", "project", "overlay", "upload", "url", "pull")

#: Derived by the server, never accepted from a client. `first_party` is only for slugs
#: shipped in the dkify version pin — a local folder named `ci` that is not the template
#: digest is `org`.
TRUST = ("first_party", "org", "community")

#: What the registration is allowed to do. `skills_only` is the honest community default:
#: the host gets portable skills, and work still runs on a first-party harness.
RUNTIME_POLICY = ("execute", "skills_only", "deny")

#: The package format. Registration governs a package; it does not redefine one.
PACKAGE_FORMAT = "agent.plugin.1.0.0"

#: A community plugin must be publisher-qualified; bare slugs are reserved for `shared`
#: and for first-party `private` overlays. Applied by the register path per visibility,
#: not as a blanket property pattern — a `shared` record's `ci` is a valid qualified_slug.
QUALIFIED_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,16}\.[a-z][a-z0-9-]{1,31}$")

#: Content address of the blob.
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")

#: Present on every record. Ordered as the contract lists them.
REQUIRED = (
    "schema",
    "plugin_id",
    "slug",
    "qualified_slug",
    "visibility",
    "store",
    "origin",
    "trust",
    "runtime_policy",
    "enabled",
    "package",
)
