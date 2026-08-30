# Test suites — one target per registered tree, one aggregate that runs every one of them.
#
# WHY THIS FILE EXISTS. `make test` used to be a cf target, and cf's alone: it cd'd into
# .dk/packs/cf/runtime and ran pytest there. Six other trees have suites — cap, gtm, pitch, board,
# ops and .dk/shared — and none of them ran. An agent or a human ran `make test`, watched
# cf's suite pass, and reported the work verified. In a repo whose whole
# argument is that a number you have not re-derived is not a number you know, a green light
# covering one seventh of the evidence is the worst kind of defect: it does not fail, it
# reassures. Same in .github/workflows/ci.yml, which pinned working-directory to .dk/packs/cf/runtime.
#
# WHY IT IS INCLUDED LAST, BY NAME. The rules below are built from $(DK_SUITES), which is only
# complete once every pack file has run its $(call dk-pack,...). A static pattern rule's target
# list is expanded when the rule is *read*, so this file has to be read after all of them —
# hence the third, explicit include in the Makefile rather than another entry in the glob.

# ==== Tests ==================================================================

DK_TEST_TARGETS := $(addprefix test-,$(DK_SUITES))

.PHONY: $(DK_TEST_TARGETS)
$(DK_TEST_TARGETS): test-%:
# pytest runs with its CWD inside the suite's own tree so it takes that pyproject.toml as its
# rootdir. From the repo root it would collect all seven trees into one session and drop each
# one's [tool.pytest.ini_options] on the floor. Because the recipe cds, the interpreter is
# named absolutely — $(PY_ABS), still derived from the one DK_VENV in common.mk.
#
# No -q here, deliberately. cap, ops and cf already carry `-q` in addopts; a second -q makes
# pytest -qq, which suppresses the `50 passed` line — the per-suite evidence this whole file
# exists to put in front of a reader. Pass extras with ARGS=... if you want them.
	@cd $(REPO_ROOT)/$(DK_SUITE_DIR_$*) && \
	  PYTHONPATH="$(REPO_ROOT)/$(DK_SUITE_DIR_$*):$(DK_SHARED):$(DK_BASE)" \
	  $(PY_ABS) -m pytest $${ARGS:-}

.PHONY: test
test: lint-make lint-suites ## Run EVERY suite (one alone: make test-cf). Fails if any fails.
# Not `test: $(DK_TEST_TARGETS)`. Make stops the chain at the first failing prerequisite, so a
# broken cap suite would mean gtm, pitch, board, ops and shared never ran and nobody could tell
# from the output whether they would have passed. Every suite runs; the summary at the end says
# which ones did; a single failure still fails the target.
	@bad=""; total=0; \
	for s in $(DK_SUITES); do \
	  total=$$((total + 1)); \
	  printf "\n$(DIM)── %s ──$(RST)\n" "$$s"; \
	  if $(MAKE) --no-print-directory test-$$s; then :; else bad="$$bad $$s"; fi; \
	done; \
	printf "\n$(DIM)── suites ──$(RST)\n"; \
	for s in $(DK_SUITES); do \
	  case " $$bad " in \
	    *" $$s "*) printf "  $(RED)✗$(RST) %s\n" "$$s" ;; \
	    *)         printf "  $(GRN)✓$(RST) %s\n" "$$s" ;; \
	  esac; \
	done; \
	if [ -n "$$bad" ]; then \
	  n=$$(set -- $$bad; echo $$#); \
	  printf "$(RED)✗ %d of %d suites failed:$(RST)%s\n" "$$n" "$$total" "$$bad" >&2; \
	  exit 1; \
	fi; \
	printf "$(GRN)✓$(RST) all %d suites passed\n" "$$total"

# ==== Guards on the build files themselves ===================================

.PHONY: lint-make
lint-make: ## Fail if two .dk/make files define the same target
# The namespacing above stops two packs fighting over `test`, but cf still owns a dozen bare
# names (publish, verify, report, check...) and the next pack to want `publish` would take it
# with nothing but a warning on stderr — the exact failure that hid five test suites. Make has
# no switch to promote that warning, so the duplicate is found here instead, and `make test`
# depends on it. Single-target lines only: nothing in .dk/make/ declares `a b:` on one line,
# and a scanner that guesses at the hard cases is a scanner people stop believing.
	@dups=$$(awk '/^[A-Za-z0-9_][A-Za-z0-9_.%-]*[[:space:]]*:([^=]|$$)/ { \
	                 n = $$0; sub(/[[:space:]]*:.*$$/, "", n); print n, FILENAME }' \
	              $(wildcard .dk/make/*.mk) \
	         | sort | awk '{ c[$$1]++; w[$$1] = w[$$1] " " $$2 } \
	                       END { for (t in c) if (c[t] > 1) printf "  %s ←%s\n", t, w[t] }'); \
	if [ -n "$$dups" ]; then \
	  printf "$(RED)✗ a target is defined in more than one .dk/make file:$(RST)\n%s\n" "$$dups" >&2; \
	  printf "  Make would keep the last one read and only warn. Namespace it (test-cf) or\n" >&2; \
	  printf "  merge the recipes — a silently shadowed target is a target that stops running.\n" >&2; \
	  exit 1; \
	fi; \
	printf "$(GRN)✓$(RST) no duplicate targets across .dk/make/\n"

.PHONY: lint-suites
lint-suites: ## Fail if a tests/ directory on disk has no registered runner
# The headline defect in reverse. `make test` running everything registered is worth nothing if
# the eighth pack lands with a suite and no .dk/make/<slug>.mk — the aggregate would go green
# again while a whole tree went unrun, and nothing about the output would look different. So
# the disk is the source of truth and the registry has to match it.
#
# THE VENDORED TREES ARE IN THE GLOB, and were not. `.dk/distributor/` ships 27 test modules and
# `.dk/plane/` ships 18 — a provider layer that talks to three paid APIs, a router, the gates,
# and the whole Plane sync engine. Both vendor into every project that enables the feature, and
# this loop covered neither, so the guard whose entire job is finding a tests/ directory with no
# runner was silent about the two largest instances of exactly that. 45 modules, landing in a
# project, reporting as tested by never running. They are not `*/runtime` trees, hence the two
# extra literal paths rather than a wider wildcard: a wildcard broad enough to catch them also
# catches .dk/.venv and every pack's own tests/ twice.
	@missing=""; \
	for d in $(REPO_ROOT)/.dk/packs/*/runtime $(REPO_ROOT)/.dk-*/runtime \
	         $(REPO_ROOT)/.dk/distributor $(REPO_ROOT)/.dk/plane; do \
	  [ -d "$$d/tests" ] || continue; \
	  rel=$${d#$(REPO_ROOT)/}; \
	  case " $(DK_SUITE_DIRS) " in *" $$rel "*) ;; *) missing="$$missing $$rel" ;; esac; \
	done; \
	if [ -n "$$missing" ]; then \
	  printf "$(RED)✗ a test suite exists on disk with nothing to run it:$(RST)%s\n" "$$missing" >&2; \
	  printf "  Add .dk/make/<slug>.mk with \$$(call dk-pack,<slug>,<dir>) so 'make test'\n" >&2; \
	  printf "  covers it. Until then it is untested code that reports as tested.\n" >&2; \
	  exit 1; \
	fi; \
	printf "$(GRN)✓$(RST) every tests/ directory has a registered runner\n"
