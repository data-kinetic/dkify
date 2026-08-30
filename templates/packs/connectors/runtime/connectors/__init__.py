# connectors — shared CLI transports for harness packs.
#
# This package owns how we talk to the CLIs (gog for Gmail, the HubSpot Agent CLI
# for the CRM) and NOTHING about what records mean. Domain mapping lives in the
# pack that owns the schema. Every function here is:
#
#   - deterministic (pure args -> argv -> parsed result),
#   - read-only by default (mutations require an explicit opt-in flag),
#   - fail-visible (non-zero exit or missing binary is an error, never a silent
#     empty result),
#   - verified against the live binary contract, not an assumed one.
#
# The organizer harness imports these through `connectors`, keeping one
# canonical transport instead of private subprocess copies.
from .hubspot import Hubspot, HubspotError, client as hubspot_client
from .gog import Gog, GogError, client as gog_client

__all__ = [
    "Hubspot",
    "HubspotError",
    "Gog",
    "GogError",
    "hubspot_client",
    "gog_client",
]