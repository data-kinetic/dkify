# connectors — the shared CLI transports are a runtime import, not a command
# surface. `connectors setup` sanity-checks the binaries and auth state.
#
#   gog:        Gmail read + label/archive (read-only by default)
#   hubspot:    HubSpot Agent CLI (objects create, associations create)
#
# Both binaries MUST be installed and reachable, and hubspot MUST be
# authenticated (OAuth login or HUBSPOT_SERVICE_KEY) before any harness uses it.
from . import Gog, Hubspot, HubspotError


def main(argv: list[str] | None = None) -> int:
    # 1. gog
    try:
        g = Gog()
        print(f"gog: {g._bin}")
    except Exception as e:  # noqa: BLE001 — setup should report, not crash
        print(f"gog: MISSING ({e})")
        return 1

    # 2. hubspot
    try:
        h = Hubspot()
        print(f"hubspot: {h._bin}")
        try:
            who = h.whoami()
            print(f"  auth: {who.get('raw', str(who))[:120]}")
        except HubspotError as e:
            print(f"  auth: NOT AUTHENTICATED ({e}). Run `hubspot auth login` or set HUBSPOT_SERVICE_KEY.")
    except Exception as e:  # noqa: BLE001
        print(f"hubspot: MISSING ({e}). Install via the HubSpot Agent CLI installer.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())