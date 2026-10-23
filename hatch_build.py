"""Build-only source archive policy; never imported by dkify at runtime."""


def get_build_hook():
    # Hatch's supported factory keeps the backend import out of module startup.
    from hatchling.builders.hooks.plugin.interface import BuildHookInterface

    class SourceArchiveHook(BuildHookInterface):
        def initialize(self, version, build_data):
            # Hatch force-adds checkout/ancestor ignore files after selection.
            # Those root destinations are private build inputs, not product data.
            # Intentional nested runtime fixture dotfiles remain untouched.
            forced = build_data["force_include"]
            for source, destination in list(forced.items()):
                if destination in {".gitignore", ".hgignore"}:
                    del forced[source]

    return SourceArchiveHook
