# Shared make definitions — the interpreter, the machine-global services, the help renderer.
#
# WHY THIS FILE EXISTS: the single Makefile this was split out of named one venv per pack at
# the top (PY for cf, GTM_PY for gtm) and every new pack meant another such line. Packs that
# never got one — cap, kw, board, pitch — ended up running their tests under cf's venv via a
# hand-typed PYTHONPATH, which is undocumented and unreproducible. There is exactly one
# interpreter variable here now, and every suite runs under it — see .dk/make/suites.mk.
#
# WHAT DK_VENV DOES NOT COVER. Make is not the only caller. Any shell script that spells an
# interpreter path of its own keeps pointing at the old one after DK_VENV moves, and it will
# not fail loudly — it will run a different Python than the one that produced the figures. The
# shipped `.dk/scripts/bash/setup-runtime.sh` builds exactly the venv DK_VENV names, and a pack
# script that needs an interpreter should ask for `$(PY)` rather than spell one.
#
# SCOPE: services are machine-global, not per-repo. Postgres (dk-postgres:5544) and Metabase
# (dk-metabase:3300) are defined in ~/.dk/services/docker-compose.yml and are only ever
# touched through `dkify services`. Nothing here runs a docker-wide command — this machine
# carries containers from other projects, and `docker stop $(docker ps -q)` in an agent's
# hands is how you take down somebody else's stack.

# Repo root resolved from this file's own path, not from CURDIR, so a recipe that changes
# directory can still name the interpreter. $(lastword $(MAKEFILE_LIST)) is this file only
# while it is being read — which is why this pair sits at the very top.
DK_MAKE_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
REPO_ROOT   := $(abspath $(DK_MAKE_DIR)/../..)

# ONE interpreter for every pack. .dk/.venv does not exist yet; cf's venv is the fallback
# because it is the fattest of the two that do. Pack files use $(PY) — or $(PY_ABS) when the
# recipe cds — and never spell a venv path of their own.
#
# DK_VENV is the knob; PY is derived and is NOT a knob. `?=` here was a live hazard: make
# imports the environment, so a stray `PY` in a shell — or a .envrc, or a CI job that exported
# it for something else — silently redirected every target in the repo, and
# `PY=/nonexistent/python make -n test` printed `/nonexistent/python -m pytest` without a
# murmur. `override` refuses the environment *and* the command line, so the two spellings can
# never disagree about which interpreter ran the tests. Point somewhere else with
# `make DK_VENV=/path/to/venv test`.
DK_VENV    ?= .dk/.venv
override PY := $(DK_VENV)/bin/python
PY_ABS     := $(if $(filter /%,$(PY)),$(PY),$(REPO_ROOT)/$(PY))

# The two importable trees every suite gets on PYTHONPATH on top of its own runtime.
DK_SHARED := $(REPO_ROOT)/.dk/shared
DK_BASE   := $(REPO_ROOT)/.dk/runtime-base

# ---- Pack registry ----------------------------------------------------------
# (`----`, not `====`: the help renderer treats `# ==== ` as a heading for the target group
# that follows, and this block defines a macro rather than heading any targets.)
#
# Every tree with a tests/ directory registers itself from its own .dk/make/<slug>.mk with one
# line, before anything else in that file:
#
#     $(call dk-pack,cap,.dk/packs/cap/runtime)
#
# A third argument names the services the pack declares, so `make provision` can derive its
# own slug list rather than hardcoding one:
#
#     $(call dk-pack,gtm,.dk/packs/gtm/runtime,postgres metabase)
#
# suites.mk (included last, by name, from the Makefile) turns the registry into one
# `test-<slug>` target each and one `test` that runs the lot. Adding a pack is therefore a new
# file, never an edit to a file the other packs share — which is the whole reason the single
# 231-line Makefile was split.
#
# WHY A MACRO AND NOT JUST A VARIABLE. `make test` used to be one pack's target, defined in
# cf.mk under the bare name `test`. Pack files arrive through a glob include, so the second
# pack to define `test:` would have won it outright — make resolves duplicate recipes for the
# same target by keeping the last one read and *warning*, exit code 0:
#
#     .dk/make/zzprobe.mk:3: warning: overriding commands for target `test'
#     .dk/make/cf.mk:92: warning: ignoring old commands for target `test'
#
# A warning on stderr, in a repo whose agents read the exit code, is not a failure — it is a
# suite that stops running while `make test` stays green. dk-pack makes the same collision an
# $(error) at parse time, before a single test is collected. Bare target names that packs
# still own (cf has a dozen) are covered separately by `make lint-make`.
#
# The body is one logical line, continued. It has to be: a `define` whose lines each expand to
# nothing still leaves its newlines behind in the caller's parse, and make reports the second
# one as `missing separator`. The backslashes make the whole expansion a single (empty) line.
#
# $(call dk-pack,<slug>,<dir with the tests, relative to the repo root>)
define dk-pack
$(if $(filter $(1),$(DK_SUITES)),$(error [DK-MAKE] suite slug '$(1)' is registered twice — by $(DK_SUITE_DIR_$(1)) and by $(2). Two files under .dk/make/ claim it, and make would have settled the duplicate targets with a warning and silently run only one of them))\
$(eval DK_SUITES += $(1))\
$(eval DK_SUITE_DIR_$(1) := $(2))\
$(eval DK_SUITE_DIRS += $(2))\
$(if $(findstring postgres,$(3)),$(eval DK_PROVISION_SLUGS += $(1)))
endef

PG_PORT     ?= 5544
MB_PORT     ?= 3300
PG_CONTAINER := dk-postgres
MB_CONTAINER := dk-metabase
PROJECT     ?= {{PROJECT}}

# Colours only when attached to a terminal, so logs stay clean.
ifneq (,$(findstring xterm,$(TERM)))
  GRN := \033[32m
  YEL := \033[33m
  RED := \033[31m
  DIM := \033[2m
  RST := \033[0m
endif

.PHONY: help
help: ## Show this help
	@echo "{{PROJECT}} — make <target>"
	@echo
	@awk 'BEGIN {FS = ":.*?## "} \
	     /^# ==== / { h = substr($$0, 8); sub(/[= ]+$$/, "", h); \
	                  printf "\n$(DIM)%s$(RST)\n", h } \
	     /^[a-zA-Z0-9_-]+:.*?## / { printf "  $(GRN)%-20s$(RST) %s\n", $$1, $$2 }' \
	     $(MAKEFILE_LIST)
	@printf "\n$(DIM)Per-suite test targets$(RST)\n"
	@printf "  $(GRN)%-20s$(RST) %s\n" "test-<slug>" "One suite on its own — slug is one of:"
	@printf "  %-20s $(DIM)%s$(RST)\n" "" "$(DK_SUITES)"
	@printf "\n  $(DIM)Destructive targets need CONFIRM=yes.$(RST)\n"
	@printf "  $(DIM)Metabase is opt-in: METABASE=1 make up$(RST)\n"
	@printf "  $(DIM)One interpreter for every suite: DK_VENV=$(DK_VENV)$(RST)\n"

# ==== Docker / services lifecycle ============================================

.PHONY: docker-check
docker-check: ## Verify the Docker daemon is reachable
	@docker info >/dev/null 2>&1 || { \
	  printf "$(RED)✗ Docker daemon is not reachable.$(RST)\n" >&2; \
	  printf "  Start Docker Desktop, then re-run.\n" >&2; exit 1; }
	@printf "$(GRN)✓$(RST) docker %s\n" "$$(docker info --format '{{.ServerVersion}}')"

.PHONY: up
up: docker-check ## Start Postgres (METABASE=1 also starts Metabase)
ifdef METABASE
	@dkify services up metabase
else
	@dkify services up
endif
	@$(MAKE) --no-print-directory wait-pg
	@$(MAKE) --no-print-directory status

.PHONY: down
down: ## Stop the dkify containers (data volumes are preserved)
	@dkify services down
	@printf "$(GRN)✓$(RST) stopped. Volumes kept — use 'make nuke CONFIRM=yes' to remove them.\n"

.PHONY: restart
restart: down up ## Stop then start

.PHONY: status
status: ## Show services, ports and provisioned databases
	@printf "$(DIM)── services ──$(RST)\n"
	@dkify services status 2>/dev/null || printf "$(YEL)!$(RST) dkify services unavailable\n"
	@printf "$(DIM)── ports ──$(RST)\n"
	@$(call port_status,$(PG_PORT),postgres)
	@$(call port_status,$(MB_PORT),metabase)
	@printf "$(DIM)── our containers only ──$(RST)\n"
	@docker ps -a --filter "name=$(PG_CONTAINER)" --filter "name=$(MB_CONTAINER)" \
	   --format '  {{.Names}}\t{{.Status}}' 2>/dev/null || true

# $(call port_status,<port>,<label>)
define port_status
	if nc -z 127.0.0.1 $(1) 2>/dev/null; then \
	  printf "  $(GRN)✓$(RST) %-9s 127.0.0.1:%s\n" "$(2)" "$(1)"; \
	else \
	  printf "  $(YEL)·$(RST) %-9s 127.0.0.1:%s (down)\n" "$(2)" "$(1)"; \
	fi
endef

.PHONY: wait-pg
wait-pg: ## Block until Postgres accepts connections (60s timeout)
	@printf "  waiting for postgres"
	@for i in $$(seq 1 60); do \
	  if nc -z 127.0.0.1 $(PG_PORT) 2>/dev/null; then printf " $(GRN)ready$(RST)\n"; exit 0; fi; \
	  printf "."; sleep 1; \
	done; \
	printf " $(RED)timeout$(RST)\n" >&2; \
	printf "  check 'make logs'\n" >&2; exit 1

.PHONY: logs
logs: ## Tail logs for our containers (N=200 lines)
	@docker logs --tail $${N:-200} -f $(PG_CONTAINER) 2>&1 || \
	  printf "$(YEL)!$(RST) %s is not running\n" "$(PG_CONTAINER)"

.PHONY: metabase
metabase: docker-check ## Start Metabase and print its URL
	@dkify services metabase

.PHONY: psql
psql: ## Open a psql shell on the shared Postgres
	@dkify services psql

.PHONY: provision
provision: wait-pg ## Create the database + role for every pack that needs one (idempotent)
# Derived from the registry, not hardcoded. This target named one pack outright, so a second
# pack that needed Postgres was provisioned by whoever happened to remember — and a pack whose
# database is missing does not fail, it falls back to SQLite and reports figures computed from
# an empty store. The slug list comes from each pack's own `requires.services`, via the third
# argument to dk-pack, so it cannot drift from the manifest.
	@if [ -z "$(strip $(DK_PROVISION_SLUGS))" ]; then \
	  printf "$(DIM)no pack declares a database$(RST)\n"; exit 0; fi
	@for slug in $(DK_PROVISION_SLUGS); do \
	  dkify services provision $(PROJECT) $$slug || exit 1; \
	  printf "$(GRN)✓$(RST) provisioned $(PROJECT)/$$slug\n"; \
	done

.PHONY: nuke
nuke: ## DESTRUCTIVE: stop containers AND delete data volumes (CONFIRM=yes)
	@if [ "$${CONFIRM:-}" != "yes" ]; then \
	  printf "$(RED)Refusing.$(RST) This deletes the Postgres and Metabase volumes.\n" >&2; \
	  printf "  Re-run with: make nuke CONFIRM=yes\n" >&2; exit 2; fi
	@dkify services down
	@docker volume rm -f dk-pg-data dk-metabase-data 2>/dev/null || true
	@printf "$(GRN)✓$(RST) volumes removed. 'make up && make provision' to rebuild.\n"

# ==== Housekeeping ===========================================================

.PHONY: clean
clean: ## Remove caches and test artifacts (never touches data or secrets)
	@find . -name __pycache__ -type d -not -path "*/.venv/*" -exec rm -rf {} + 2>/dev/null || true
	@find . -name .pytest_cache -type d -not -path "*/.venv/*" -exec rm -rf {} + 2>/dev/null || true
	@printf "$(GRN)✓$(RST) caches cleared\n"
