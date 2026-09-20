"""The namespace registry, the name grammar, and the resolution algorithm.

Every case here is traceable to the plan it implements —
`.dk/plans/2026-09-19-agent-naming-and-namespace-registry.md`. Where a test encodes a
judgment call the plan did not settle, it says so in its own docstring rather than quietly
freezing the behaviour.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dkify.namespace import (
    MAX_NAME_LENGTH,
    Coordinates,
    Registry,
    RegistryError,
    SessionName,
    UnknownRepo,
    compose,
    derive,
    entry_snippet,
    landing_repo,
    registry_path,
)

# The registry from plan 4.2, verbatim in shape: `dk` has a program layer, `blai` has none.
PLAN_REGISTRY = {
    "version": 1,
    "orgs": {
        "dk": {
            "programs": {
                "dkos": {
                    "projects": {
                        "carbon-stack": {"repos": ["~/Code/carbon", "~/Code/carbon-clerk"]},
                        "dkify-cli": {"repos": ["~/Code/dkify"]},
                        "hydrogen": {"repos": ["~/hydrogen"]},
                    }
                }
            }
        },
        "blai": {
            "projects": {
                "stryker-vision-lab": {
                    "repos": ["~/Code/stryker-vision-lab", "~/Code/stryker-sep-checkpoint"]
                },
                "vertex": {"repos": ["~/Code/vertex-exploration"]},
            }
        },
    },
}


@pytest.fixture
def registry(tmp_path, monkeypatch):
    """The plan's registry, rooted in a temporary home so `~` expansion is exercised."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / ".dk" / "namespace.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(PLAN_REGISTRY))
    monkeypatch.setenv("DK_NAMESPACE", str(path))
    return Registry.load()


# --------------------------------------------------------------------------- the grammar


class TestParsing:
    """Plan 3.2 — parse by anchoring the ends, so `program` stays genuinely optional."""

    @pytest.mark.parametrize(
        "raw,org,programs,project,focus",
        [
            ("blai/vertex/deploy-app", "blai", (), "vertex", "deploy-app"),
            ("dk/dkos/dkify-cli/release", "dk", ("dkos",), "dkify-cli", "release"),
            ("a/b/c/d/e", "a", ("b", "c"), "d", "e"),
        ],
    )
    def test_depth_is_variable(self, raw, org, programs, project, focus):
        """3, 4 and 5 segments all parse, and none of them needs a padded empty program."""
        name = SessionName.parse(raw)
        assert (name.org, name.programs, name.project, name.focus) == (
            org,
            programs,
            project,
            focus,
        )

    @pytest.mark.parametrize(
        "raw",
        [
            "dk/dkos/dkify-cli/agent-namespace-registry",
            "blai/vertex/deploy-app-to-spoke-alchemy+advisor",
            "dk/dkos/carbon-stack/contract-v2-with-dkify-cli",
            "blai/stryker-vision-lab/deploy-app-to-vercel",
            "blai/vertex/deploy-app+lead#2",
        ],
        ids=lambda r: r,
    )
    def test_round_trips(self, raw):
        """Parsing then rendering returns the original. If this breaks, a doctor check that
        reports drift would start reporting its own formatting as drift."""
        assert str(SessionName.parse(raw)) == raw

    def test_role_and_instance_come_off_the_focus_segment(self):
        name = SessionName.parse("blai/vertex/deploy-app+advisor#3")
        assert (name.focus, name.role, name.instance) == ("deploy-app", "advisor", 3)

    def test_a_non_numeric_instance_stays_visible(self):
        """Plan rule 6 bans generated tokens like `d0`. A `#d0` must therefore surface as a
        grammar violation, not be silently dropped — dropping it would make the roster agree
        with a name nobody typed."""
        name = SessionName.parse("blai/vertex/deploy-app#d0")
        assert name.instance is None
        assert name.violations()

    @pytest.mark.parametrize("raw", ["", "  ", "vertex", "blai/vertex", "blai//deploy"])
    def test_shapes_that_carry_no_information_are_refused(self, raw):
        with pytest.raises(ValueError):
            SessionName.parse(raw)


class TestViolations:
    """Plan 3.3 rule 4 and 3.6 — what makes a parseable name still wrong."""

    def test_the_plans_own_examples_are_clean(self):
        """The load-bearing test for the length-budget reading in `MAX_SEGMENT_LENGTH`.

        Every name the plan proposes — including section 7's migration table — must validate.
        A budget that fails the specification's own worked examples is a budget that will be
        switched off rather than met.
        """
        for raw in [
            "blai/stryker-vision-lab/deploy-app-to-vercel",
            "blai/vertex/deploy-app-to-spoke-alchemy+advisor",
            "blai/vertex/deploy-app-to-spoke-alchemy+lead",
            "dk/dkos/carbon-stack/contract-v2-with-dkify-cli",
            "dk/dkos/dkify-cli/contract-v2-with-carbon-stack",
            "dk/dkos/dkify-cli/release-hardening",
            "dk/dkos/hydrogen/agent-roster",
            "dk/dkos/hydrogen/agent-namespace-registry",
        ]:
            assert SessionName.parse(raw).violations() == [], raw

    @pytest.mark.parametrize(
        "raw,expected_fragment",
        [
            ("DK/dkos/dkify-cli/release", "org 'DK'"),
            ("dk/dkos/Dkify Upgrade/release", "project 'Dkify Upgrade'"),
            ("dk/dkos/dkify-cli/Release Hardening", "focus 'Release Hardening'"),
            ("dk/dkos/dkify_cli/release", "project 'dkify_cli'"),
        ],
    )
    def test_case_and_spacing_are_reported(self, raw, expected_fragment):
        """`"Dkify upgrade"` required shell quoting merely to address it (rule 4)."""
        problems = SessionName.parse(raw).violations()
        assert any(expected_fragment in p for p in problems), problems

    def test_an_over_long_project_is_reported(self):
        problems = SessionName.parse("dk/dkos/a-project-name-far-too-long/release").violations()
        assert any("budget is 20" in p for p in problems)

    def test_focus_is_bounded_by_the_total_not_the_segment_budget(self):
        """A long `focus` is legal until the whole name blows the 64-character budget. This is
        the reinterpretation documented on `MAX_SEGMENT_LENGTH`; if the plan is later amended
        to mean something else, this is the test that should change."""
        ok = SessionName.parse("dk/dkos/carbon-stack/contract-v2-with-dkify-cli")
        assert len(ok.focus) > 20 and ok.violations() == []

        too_long = SessionName.parse(
            "dk/dkos/carbon-stack/" + "contract-v2-with-dkify-cli-and-then-some-more"
        )
        assert len(str(too_long)) > MAX_NAME_LENGTH
        assert any("the whole name" in p for p in too_long.violations())


# ------------------------------------------------------------------------- the registry


class TestRegistryLoading:
    def test_an_absent_registry_is_not_an_error(self, tmp_path, monkeypatch):
        """An unconfigured machine is a normal state. Raising here would make every other
        doctor check unreachable on a machine that has simply not opted in."""
        monkeypatch.setenv("DK_NAMESPACE", str(tmp_path / "nope.yaml"))
        reg = Registry.load()
        assert reg.exists is False
        assert reg.projects() == []
        assert reg.resolve(tmp_path) is None

    def test_env_override_wins(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DK_NAMESPACE", str(tmp_path / "custom.yaml"))
        assert registry_path() == tmp_path / "custom.yaml"

    def test_a_future_version_refuses_rather_than_guessing(self, tmp_path, monkeypatch):
        path = tmp_path / "namespace.yaml"
        path.write_text(yaml.safe_dump({"version": 2, "orgs": {}}))
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        with pytest.raises(RegistryError, match="version"):
            Registry.load()

    def test_malformed_yaml_names_the_file(self, tmp_path, monkeypatch):
        path = tmp_path / "namespace.yaml"
        path.write_text("orgs: [this is a list, not a mapping]")
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        with pytest.raises(RegistryError, match="orgs"):
            Registry.load()

    def test_a_repos_string_is_refused(self, tmp_path, monkeypatch):
        """`repos` being a list is the entire point of the schema (plan 4.3). A string would
        silently index one character per path."""
        path = tmp_path / "namespace.yaml"
        path.write_text(
            yaml.safe_dump(
                {"version": 1, "orgs": {"dk": {"projects": {"x": {"repos": "~/Code/x"}}}}}
            )
        )
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        with pytest.raises(RegistryError, match="must be a list"):
            Registry.load()

    def test_a_repo_claimed_twice_is_refused(self, tmp_path, monkeypatch):
        """Two projects claiming one path makes resolution order-dependent, which means the
        answer would depend on dict iteration. Better to refuse the file."""
        path = tmp_path / "namespace.yaml"
        path.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "orgs": {
                        "dk": {
                            "projects": {
                                "one": {"repos": ["~/Code/shared"]},
                                "two": {"repos": ["~/Code/shared"]},
                            }
                        }
                    },
                }
            )
        )
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        with pytest.raises(RegistryError, match="claimed by both"):
            Registry.load()

    def test_the_program_layer_is_optional_not_padded(self, registry):
        """Plan 4.3: `blai` has no `programs:` key at all, and must not acquire an empty one."""
        blai = [c for c in registry.projects() if c.org == "blai"]
        assert blai and all(c.programs == () for c in blai)
        assert all(c.prefix.count("/") == 1 for c in blai)

        dk = [c for c in registry.projects() if c.org == "dk"]
        assert dk and all(c.programs == ("dkos",) for c in dk)


class TestResolution:
    """Plan 4.4 — repo path to org/program?/project."""

    def test_a_registered_repo_resolves(self, registry, tmp_path):
        coords = registry.resolve(tmp_path / "Code" / "dkify")
        assert coords == Coordinates("dk", "dkify-cli", ("dkos",))
        assert coords.prefix == "dk/dkos/dkify-cli"

    def test_a_worktree_resolves_to_the_same_project_as_its_main_checkout(
        self, registry, tmp_path
    ):
        """The multi-repo alignment layer, plan 4.3. `~/Code/carbon` and `~/Code/carbon-clerk`
        are two paths and one project. This is what stops project membership being inferred
        from the working directory."""
        main = registry.resolve(tmp_path / "Code" / "carbon")
        worktree = registry.resolve(tmp_path / "Code" / "carbon-clerk")
        assert main == worktree == Coordinates("dk", "carbon-stack", ("dkos",))

    def test_a_path_inside_a_repo_resolves_to_that_repo(self, registry, tmp_path):
        assert registry.resolve(tmp_path / "Code" / "dkify" / "src" / "dkify") == Coordinates(
            "dk", "dkify-cli", ("dkos",)
        )

    def test_a_non_git_project_resolves_by_absolute_path(self, registry, tmp_path):
        """`hydrogen` is not a git repository; the plan names it as the fallback case."""
        assert registry.resolve(tmp_path / "hydrogen") == Coordinates(
            "dk", "hydrogen", ("dkos",)
        )

    def test_an_unregistered_path_resolves_to_nothing(self, registry, tmp_path):
        assert registry.resolve(tmp_path / "Code" / "some-other-repo") is None

    def test_the_longest_registered_ancestor_wins(self, tmp_path, monkeypatch):
        """A repo nested inside another registered repo belongs to the inner one. Without
        longest-match this is decided by dict order."""
        path = tmp_path / "namespace.yaml"
        path.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "orgs": {
                        "dk": {
                            "projects": {
                                "outer": {"repos": [str(tmp_path / "w")]},
                                "inner": {"repos": [str(tmp_path / "w" / "nested")]},
                            }
                        }
                    },
                }
            )
        )
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        reg = Registry.load()
        assert reg.resolve(tmp_path / "w" / "nested" / "src").project == "inner"
        assert reg.resolve(tmp_path / "w" / "other").project == "outer"

    def test_repos_for_lists_every_path_a_project_owns(self, registry, tmp_path):
        """The allowlist the cross-repo-edit trigger (plan 6.2) is checked against."""
        owned = registry.repos_for(Coordinates("dk", "carbon-stack", ("dkos",)))
        assert owned == sorted([tmp_path / "Code" / "carbon", tmp_path / "Code" / "carbon-clerk"])

    def test_knows_answers_for_a_name_with_no_path(self, registry):
        assert registry.knows(Coordinates("dk", "dkify-cli", ("dkos",)))
        assert not registry.knows(Coordinates("dk", "dkify", ("dkos",)))
        assert not registry.knows(Coordinates("dk", "dkify-cli"))


class TestDerive:
    """Plan 4.4 steps 1–5, end to end."""

    def test_landing_repo_is_the_git_toplevel(self, tmp_path):
        import subprocess

        repo = tmp_path / "repo"
        (repo / "src").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        assert landing_repo(repo / "src") == repo.absolute()

    def test_landing_repo_falls_back_to_the_path_when_not_a_repo(self, tmp_path):
        plain = tmp_path / "hydrogen"
        plain.mkdir()
        assert landing_repo(plain) == plain.absolute()

    def test_derive_returns_the_three_machine_knowable_segments(self, registry, tmp_path):
        (tmp_path / "Code" / "dkify").mkdir(parents=True)
        assert derive(tmp_path / "Code" / "dkify", registry) == Coordinates(
            "dk", "dkify-cli", ("dkos",)
        )

    def test_derive_refuses_to_guess(self, registry, tmp_path):
        """Plan 4.4 step 3 is the load-bearing one. A guessed project is the `Dkify upgrade`
        failure restated with more confidence."""
        stranger = tmp_path / "Code" / "unregistered"
        stranger.mkdir(parents=True)
        with pytest.raises(UnknownRepo) as excinfo:
            derive(stranger, registry)
        assert excinfo.value.path == stranger.absolute()

    def test_compose_adds_only_the_focus(self, registry, tmp_path):
        (tmp_path / "Code" / "dkify").mkdir(parents=True)
        coords = derive(tmp_path / "Code" / "dkify", registry)
        name = compose(coords, "agent-namespace-registry")
        assert str(name) == "dk/dkos/dkify-cli/agent-namespace-registry"
        assert name.violations() == []

    def test_compose_carries_role_and_instance(self, registry, tmp_path):
        coords = Coordinates("blai", "vertex")
        assert str(compose(coords, "deploy-app", role="advisor")) == (
            "blai/vertex/deploy-app+advisor"
        )
        assert str(compose(coords, "deploy-app", instance=2)) == "blai/vertex/deploy-app#2"


class TestEntrySnippet:
    """Plan 4.4 step 3's 'offer to add the entry'."""

    def test_snippet_for_a_programmed_org_round_trips_through_the_loader(
        self, tmp_path, monkeypatch
    ):
        """The snippet is only useful if pasting it produces a registry that resolves. This
        asserts that rather than asserting on the text."""
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        snippet = entry_snippet(
            Coordinates("dk", "dkify-cli", ("dkos",)), tmp_path / "Code" / "dkify"
        )
        path = tmp_path / "namespace.yaml"
        path.write_text(snippet)
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        assert Registry.load().resolve(tmp_path / "Code" / "dkify") == Coordinates(
            "dk", "dkify-cli", ("dkos",)
        )

    def test_snippet_for_an_org_without_programs_round_trips(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        snippet = entry_snippet(Coordinates("blai", "vertex"), tmp_path / "Code" / "vertex-exp")
        path = tmp_path / "namespace.yaml"
        path.write_text(snippet)
        monkeypatch.setenv("DK_NAMESPACE", str(path))
        reg = Registry.load()
        assert reg.resolve(tmp_path / "Code" / "vertex-exp") == Coordinates("blai", "vertex")
        assert "programs" not in snippet

    def test_a_home_relative_path_is_written_back_with_a_tilde(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        snippet = entry_snippet(Coordinates("blai", "vertex"), tmp_path / "Code" / "vertex-exp")
        assert "~/Code/vertex-exp" in snippet
