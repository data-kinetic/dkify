# {{PROJECT}} — task runner for humans and agents.
#
# This file is an entrypoint, not a task runner. Everything it can do lives in .dk/make/:
# common.mk holds the one interpreter, the machine-global service targets and the help
# renderer; one <slug>.mk per pack holds that pack's own targets. It was one 231-line file
# with a venv path hardcoded per pack and no concept of a pack at all, which meant the
# seventh pack could not be added without editing the file all six others share.
#
# Every target is idempotent and safe to re-run. Targets that destroy data require
# CONFIRM=yes, so an agent cannot delete anything by pattern-matching a target name.
#
# SCOPE: this repo only ever touches the two dkify shared containers (dk-postgres,
# dk-metabase) via `dkify services`. Those are machine-global, defined in
# ~/.dk/services/docker-compose.yml — there is no repo-level compose file, and nothing here
# runs a docker-wide command. This machine has containers from other projects, and
# `docker stop $(docker ps -q)` in an agent's hands is how you take down somebody else's stack.
#
#   make help          what you can run
#   make status        where everything stands
#   make up            start Postgres (+ Metabase with METABASE=1)

SHELL       := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

# Three includes, in three phases, and the order is load-bearing.
#
#   common.mk   definitions: the interpreter, the colours, the help renderer, the dk-pack
#               macro. By name and first, because every pack file consumes it.
#   <slug>.mk   one per pack, glob order. Each registers itself with $(call dk-pack,...) and
#               defines its own targets. They may depend on common.mk but never on each other
#               — an alphabetical accident is not an ordering guarantee anyone should have to
#               reason about.
#   suites.mk   by name and last, because it builds `test-<slug>` and the `test` aggregate out
#               of the completed registry. A static pattern rule's target list is expanded when
#               the rule is read, so read this early and it would generate rules for however
#               many packs happened to have registered by then — silently, and green.
include .dk/make/common.mk
include $(filter-out .dk/make/common.mk .dk/make/suites.mk,$(wildcard .dk/make/*.mk))
include .dk/make/suites.mk
