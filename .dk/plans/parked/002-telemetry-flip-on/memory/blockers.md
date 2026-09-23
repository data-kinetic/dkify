# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->

Known external blockers (from the coordination brief, live-verified 2026-09-07):

- **monorepo#69** — harness route answers 404, not 401 → `events.py` stays inert (US-1)
- **dk-alchemy#1705** — no per-org ingest tenancy → `otlp.enabled` stays `false` (US-2)
- **monorepo#65** — no machine-to-machine auth; credentials unobtainable → live
  acceptance blocked (US-3)
## B002 — G2 gate not met: dk-alchemy#1705 has no recorded acceptance (2026-09-07)
**Workaround**: none. T020 is the G2 verification step — it re-reads #1705's
acceptance and records it as D013's G2 portion, which is the FR-011 merge rule that
T021–T024 land on. Re-verified live 2026-09-07 07:44-05:00 via
`gh issue view 1705 -R data-kinetic/dk-alchemy`: state **OPEN**, `closedAt` n/a,
updatedAt 2026-09-07T02:25:14Z, and all three acceptance boxes in the issue body
unchecked (query isolation between two orgs' senders; route distinguishes tenants
without a dkify-sent tenant attribute; documented org→credential/tenant mapping).
The D-MT-01 reconciliation (R1) has nothing to reconcile against until that
acceptance exists, so `decisions.md` D013's G2 record and the coordination map's G2
row must stay unverified — recording them now would falsify the gate and let T021–T024
land unproven (FR-011/US-5/FR-008). No dkify-side change is possible or honest at
this state.
**Status**: Active
**Affects**: T020 (directly); transitively T021, T022, T023, T024 (Phase 5 merge
rule), T027, T028, T029, T030 (Phase 6/7 dependency chain)
## B003 — T021 ticked done but the default flip never landed in code (2026-09-07)
**Workaround**: none at the record level. T021's commit (513ad3e) changed ONLY
`tasks.md` — `config.default_telemetry_block()` still ships
`otlp.enabled: false`, and `test_default_telemetry_block_is_dormant_and_fresh`
pins it off. Discovered while implementing T022. T022 is built against the
SHIPPED DEFAULT as its discriminator (`default_telemetry_block()`), so it is
correct and verified on both sides of the flip: while the default carries otlp
off, `enable` never touches OTLP (pre-flip behavior unchanged); the post-flip
path (both sinks consented) is unit-tested with the default flipped in-process.
Nothing on the dkify side re-fakes or duplicates the flip — it belongs in T021's
record, not T022's.
**Status**: Active
**Affects**: T021 (recorded done, work absent); transitively T022 (done,
flip-ready), T023, T024, T025 — the Phase 5 exit gate "enable on a scratch
project writes both sinks" and any migration test premised on the flipped
default cannot pass until T021's flip actually lands.
## B004 — T023 blocked: T021's flip is still absent from the tree (2026-09-07)
**Workaround**: none. T023's entire content is "replace the off-by-design/#1597
info finding with the live-state description" — but the post-flip live state it
must describe does not exist in the code, because T021's flip never landed.
Re-verified at HEAD (2026-09-07 11:53-05:00) before writing anything:
- `git show 513ad3e` (T021's commit) changes ONLY `tasks.md` — one box ticked,
  zero code.
- `src/dkify/config.py:70-75` still ships `"otlp": {"enabled": False, ...}`, and
  its docstring still says `otlp.enabled` "stays false until the OTLP tenancy
  partition (dk-alchemy#1597) lands".
- `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh`
  PASSES at HEAD, pinning the shipped default to `otlp.enabled: False` (the
  `[VERSN]` pin for the consent block).
- `tests/test_doctor.py::test_otlp_off_is_explained_when_telemetry_is_enabled`
  and `test_dk045_includes_the_probe_observation_from_probes_jsonl` PASS at
  HEAD, pinning the "#1597 / off by design" DK045 wording this task is meant to
  remove.
So the task's own acceptance — doctor describing the LIVE state, no "#1597"
caveat — is unsatisfiable in a tree where the flip is absent: shipping that
wording now would make `doctor` (contract: no silent or unexplained state,
FR-013) describe a state the code does not ship, falsifying the diagnostic and
papering over the missing T021 work (the B001/B003 class). Landing the flip
inside T023's record would violate the one-task-per-run rule and B003's explicit
instruction that the flip "belongs in T021's record, not T022's" (nor T023's).
No code was changed for T023.
**Unblock**: T021's actual flip lands in `config.default_telemetry_block()`
(`otlp.enabled: true`, nothing else in the block changes) with its pinning test
updated; then T023's doctor change has a real state to describe on both sides of
the gate. The G2 prerequisite (D013 recorded against a real dk-alchemy#1705
acceptance, B002) must be settled for the flip to be honest at review time, per
the FR-011 merge rule.
**Status**: Active
**Affects**: T023 (directly); transitively T024 (migration tests premised on the
flipped default), T025/T026/T027 (close-out wording/grep), T030 (final grep).
## B005 — T024 blocked: migration tests premised on a flipped default that is still absent (2026-09-07)
**Workaround**: none. T024's entire contract is FR-006/SC-002 migration tests for the
FLIPPED default ("Post-flip `status` otlp line describes live state, not '#1597'"; an
enabled project's consent carries over unchanged; explicit `otlp.enabled: false` stays
off; no duplicate sink record; `DK_TELEMETRY=0` still suppresses everything) — but the
flip it tests has not landed. Re-verified at HEAD (2026-09-07 11:58-05:00):
- `src/dkify/config.py:73` still ships `"otlp": {"enabled": False, ...}`, and the
  `default_telemetry_block()` docstring still says otlp "stays false until the OTLP
  tenancy partition (dk-alchemy#1597) lands".
- `git show 513ad3e` (T021's commit) changes ONLY `tasks.md` — `config.py` untouched
  (empty diff), so the FR-005 flip never landed in code.
- `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh`
  PASSES at HEAD, pinning the shipped default to `otlp.enabled: False` — the exact
  default T024's migration tests must assume flipped.
- `git show f70aa63` (T023's commit) also changes ONLY blockers/tasks — the doctor
  live-state change T023 was to ship is absent too.
- Coordination map `docs/telemetry-rollout-coordination.md` §3 G2 row still shows
  dk-alchemy#1705 **OPEN**; D013's G2 portion was never recorded → FR-011 merge rule
  ("T021–T024 land only when D013 is recorded against a live-verified #1705 acceptance")
  is unsatisfied.
So T024's own acceptance cannot pass in a tree where the flipped default does not exist
(SC-002 is defined over the post-flip default; B003/B004 warned exactly that "any
migration test premised on the flipped default cannot pass until T021's flip actually
lands"). Shipping "post-flip" tests now would either fail against the shipped false
default or require in-process-flipping inside the test — which would paper over the
absent T021 work (the B001/B003 ledger-corruption class). Landing the flip inside T024's
record would violate the one-task-per-run rule and B003's explicit instruction that the
flip belongs in T021's record. No code was changed for T024.
**Unblock**: T021's actual flip lands in `config.default_telemetry_block()`
(`otlp.enabled: true`, nothing else in the block changes) with `test_default_telemetry_block_is_dormant_and_fresh` updated; T023's doctor live-state text lands; and the G2 prerequisite (D013 recorded against a real dk-alchemy#1705 acceptance, B002) is settled to satisfy the FR-011 merge rule. Only then do T024's migration tests have a real post-flip default to assert against.
**Status**: Active
**Affects**: T024 (directly); transitively T027 (grep test needing the live-state wording), T030 (final grep/verification).
## B006 — T025 blocked: the close-out doc would falsify a flip that is still absent from the tree (2026-09-07)
**Workaround**: none. T025's entire content is "replace the 'Why it is not on' section
(lines ~24–40) of `docs/telemetry.md` with the live state: default flipped, tenancy
per-org-safe, gate/deferral behavior; no 'gated'/'off by default until…' caveat remains"
— but the flipped, per-org-safe live state it must describe does not exist in the code,
because T021's flip never landed (B003) and the G2 tenancy gate is still open (B002).
Re-verified at HEAD (2026-09-07 12:18-05:00) before writing anything:
- `src/dkify/config.py:73` still ships `"otlp": {"enabled": False, ...}`, pinned by
  `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh`
  (PASSES at HEAD). The docstring still says otlp.enabled "stays false until the OTLP
  tenancy partition (dk-alchemy#1597) lands".
- `src/dkify/doctor.py:593-600` still reports "telemetry.otlp.enabled is false — OTLP
  egress is off by design"; `src/dkify/telemetry/cli.py:237,342` still say egress
  "stays off until dk-alchemy#1597". T023's doctor live-state change is absent from the
  tree (also recorded done in the ledger, B001/B003 class).
- `docs/telemetry.md:24-40` still contains the full "Why it is not on" section — the
  exact prose T025 is to replace. The doc truthfully matches the shipped code today.
- Coordination map G2 row still shows dk-alchemy#1705 **OPEN**; D013's G2 portion was
  never recorded → the FR-011 merge rule ("T021–T024 land only when D013 is recorded
  against a live-verified #1705 acceptance") is unsatisfied, so the tenancy safety the
  new doc would assert is unproven.
Rewriting `docs/telemetry.md` now to say "default flipped, tenancy per-org-safe" and to
drop every "gated"/"off by default until #1597" line would make the doc describe a state
the shipped binary does not produce (it ships `otlp.enabled: false`) and a tenancy
guarantee (dk-alchemy#1705) for which no acceptance exists — the B001/B003
ledger-corruption class, plus a US-5/FR-013 violation (no silent or unexplained state:
doctor already calls the current state "off by design", and the doc would contradict it).
Landing the flip inside T025's record would violate the one-task-per-run rule and B003's
explicit instruction that the flip belongs in T021's record (nor T023's, nor T025's). No
code or doc was changed for T025.
**Unblock**: T021's actual flip lands in `config.default_telemetry_block()`
(`otlp.enabled: true`, nothing else in the block changes) with its pinning test updated;
T023's doctor live-state text lands; and the G2 prerequisite (D013 recorded against a
real dk-alchemy#1705 acceptance, B002) is settled to satisfy the FR-011 merge rule. Only
then does `docs/telemetry.md` have a real live state to describe, and the doc can truthfully
drop the "Why it is not on" prose.
**Status**: Active
**Affects**: T025 (directly); transitively T027 (grep test needing the live-state wording), T030 (final grep/verification).
## B007 — T026 blocked: the span contract would falsify a flip and a tenancy that are still absent (2026-09-07)
**Workaround**: none. T026's entire content is "drop the 'gated on dk-alchemy#1597' lines
(28–29) from the OTLP span contract; describe the live transport and credential-scoped
tenancy" — but the flipped, per-org-safe live state it must describe does not exist in
the code, because T021's flip never landed (B003) and the G2 tenancy gate is still open
(B002). Re-verified at HEAD (2026-09-07 12:24-05:00) before writing anything:
- `src/dkify/config.py:70-75` still ships `"otlp": {"enabled": False, ...}`, and its
  docstring (`config.py:64`) still says `otlp.enabled` "stays false until the OTLP
  tenancy partition (dk-alchemy#1597) lands". `src/dkify/telemetry/exporter.py:97` and
  `src/dkify/telemetry/__init__.py:20` likewise still say OTLP stays off until
  dk-alchemy#1597. Pinned by
  `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh`
  (PASSES at HEAD).
- The contract's Delivery lines 28–29 (
  `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md`) truthfully read "[future]
  OTLP/HTTP protobuf … — gated on dk-alchemy#1597; `telemetry.otlp.enabled` stays
  `false` until then". The task DROPS those honest lines and asserts a live transport.
- Coordination map `docs/telemetry-rollout-coordination.md` §3 G2 row still shows
  dk-alchemy#1705 **OPEN** ("no per-org partition"); D013's G2 portion (the recorded
  acceptance of #1705, the FR-011 merge rule) was never recorded.
Rewriting the contract to say "the live transport and credential-scoped tenancy" — with no
"gated on"/"stays false" caveat — would make the contract describe a state the shipped
binary does not produce (it ships `otlp.enabled: false`, so no live OTLP transport
exists) and a tenancy guarantee (dk-alchemy#1705) for which no acceptance exists and which
D-MT-01/R1 says sender-side attributes cannot honour while a shared credential exists.
That is the B001/B003 ledger-corruption class the Phase-6 header itself warns against
("the record tells the truth", FR-010/SC-005), plus a US-5/FR-013 "no silent or
unexplained state" violation, and it lands a Phase-6 close-out task before the Phase-5
G2 merge rule (FR-011) is satisfied. No edit to `otlp-spans.md` was made — any partial
rewrite that kept an honest "not live yet" caveat would be a different task, not T026.
**Unblock**: T021's actual flip lands in `config.default_telemetry_block()`
(`otlp.enabled: true`, nothing else in the block changes) with its pinning test updated;
T023's doctor live-state text lands; and the G2 prerequisite (D013 recorded against a
real dk-alchemy#1705 acceptance, B002) is settled to satisfy the FR-011 merge rule. Only
then does `otlp-spans.md` have a real live transport and tenancy to describe, and the
contract can truthfully drop the "gated on #1597" lines.
**Status**: Active
**Affects**: T026 (directly); transitively T027 (grep test needing the live-state wording) and T030 (final grep/verification).
## B008 — T027 blocked: the grep test targets a live state that is still absent from the tree (2026-09-07)
**Workaround**: none. T027's entire content is "grep test — `doctor` output, `telemetry
status`, both docs searched for `gated on` → zero hits; DK045 asserts the live-state
wording (SC-005)" — but the flipped, live state it must assert does not exist in the
code, because T021's flip never landed (B003) and T023's doctor live-state text never
landed (B004), for exactly the reasons B004–B007 documented for T023–T026; the G2
tenancy gate is still open (B002). Re-verified at HEAD (2026-09-07 12:29-05:00) before
writing anything:
- `grep -rn "gated on"` returns live hits in all four targets the task's grep must
  search: `docs/telemetry.md:145` ("merge-gated on a live 401-not-404 probe of the
  harness-runs route"), `otlp-spans.md:28` ("[future] OTLP/HTTP protobuf … — gated on
  dk-alchemy#1597"), `src/dkify/doctor.py:600` ("no action — tracked as
  data-kinetic/dk-alchemy#1597"), `docs/telemetry-rollout-coordination.md:48,78,94`.
- `src/dkify/config.py:70-75` still ships `"otlp": {"enabled": False, ...}` — the FR-005
  flip never landed in code (B003); `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh` PASSES, pinning the shipped default off.
- `src/dkify/doctor.py:593-600` still reports "telemetry.otlp.enabled is false — OTLP
  egress is off by design … dk-alchemy#1597"; `tests/test_doctor.py::test_otlp_off_is_explained_when_telemetry_is_enabled` (line 807) PASSES, pinning that "#1597 / off
  by design" DK045 wording — the exact wording T027's DK045-live-state assertion is to
  replace. (Both pins re-run green at HEAD this session.)
- `src/dkify/telemetry/cli.py:237,342` still say egress "stays off until dk-alchemy#1597"
  — `telemetry status` output would still hit the grep too.
- Coordination map `docs/telemetry-rollout-coordination.md` §3 G2 row still shows
  dk-alchemy#1705 **OPEN**; D013's G2 portion (the recorded #1705 acceptance, the FR-011
  merge rule) was never recorded → the tenancy safety SC-005 presumes is unproven.

Writing T027's grep test now would either (a) fail immediately against the shipped tree
(six+ live "gated on" hits; a red gate cannot land and would misattribute the failure to
T027 rather than to T021's absent flip), or (b) to make it pass, require shipping
"live-state" wording in doctor/status/docs that the shipped binary does not produce —
the B001/B003 ledger-corruption class B004–B007 were written to stop, plus a
US-5/FR-013 "no silent or unexplained state" violation (doctor still truthfully calls
the current state "off by design"). Landing the flip or the doctor text inside T027's
record would violate the one-task-per-run rule and B003's explicit instruction that the
flip belongs in T021's record (nor T023's, nor T027's). No code or doc was changed for
T027.
**Unblock**: T021's actual flip lands in `config.default_telemetry_block()`
(`otlp.enabled: true`, nothing else in the block changes) with its pinning test updated;
T023's doctor live-state text lands (replacing the "#1597 / off by design" DK045
finding); T024's migration tests pass against the flipped default; T025/T026 then drop
the doc caveats truthfully. Only then does `doctor` output, `telemetry status`, and both
docs have zero real "gated on" hits for T027's grep to assert, and DK045 a real live
state to assert (SC-005). The G2 prerequisite (D013 recorded against a live-verified
dk-alchemy#1705 acceptance, B002) must be settled first for the flip to be honest at
review time, per the FR-011 merge rule.
**Status**: Active
**Affects**: T027 (directly); transitively T028 (depends on T027), T029, T030 (final
grep/verification).
## B009 — T028 blocked: it must record a flip and an acceptance that are still absent from the tree (2026-09-07)
**Workaround**: none. T028's third requirement — "the flip and its acceptance recorded" in
`docs/telemetry-rollout-coordination.md` — cannot be performed honestly, because neither
the flip nor the acceptance exists anywhere in the tree, for the same root cause that
blocked T021-T027 (B002, B004-B008):
- The flip never landed: `src/dkify/config.py` `default_telemetry_block()` still ships
  `"otlp": {"enabled": False, ...}` (verified at HEAD this session), and the pinning test
  `tests/test_telemetry_consent.py::test_default_telemetry_block_is_dormant_and_fresh`
  (lines 45-62) asserts exactly that — still GREEN. T021 was ticked `[x]` in `tasks.md`
  but its commit changed only `tasks.md` + blocker records, no `config.py`.
- The G2 acceptance was never recorded: dk-alchemy#1705 is still **OPEN**
  (`gh issue view 1705 -R data-kinetic/dk-alchemy` → `state: OPEN`, `closedAt: null`,
  updatedAt 2026-09-07T02:25:14Z) with its three acceptance boxes unchecked, so decision
  D013's G2 portion was never recorded (B002). The FR-011 merge rule requires D013
  recorded against a live-verified #1705 acceptance BEFORE the flip can land or be
  recorded.
Recording "the flip and its acceptance" in the coordination map now would falsify the
record (FR-010/SC-005 "the record tells the truth"), violate US-5/FR-013 ("no silent or
unexplained state"), and violate FR-011 — the B001/B003 ledger-corruption class this
feature's Phase-6 header and B002-B008 exist to stop. The other two requirements are
already satisfied or outside dkify's control: the map's gate rows are already verified
today (2026-09-07, within `mesh.stale_days`=7 — re-probed this session: health 200,
harness route bogus-bearer → 404, #1705 OPEN), and `dkify mesh check` reports 7 other
projects stale + 1 external handoff gone quiet that dkify-as-one-member cannot make clean
unilaterally. No edit was made to `docs/telemetry-rollout-coordination.md` — any refresh
is a no-op (dates already today) and any "flip/acceptance recorded" wording would be
false.
**Unblock**: dk-alchemy#1705's acceptance lands and is recorded as D013's G2 portion
against the live verification, AND T021's actual flip lands in
`config.default_telemetry_block()` (`otlp.enabled: true`) with its pinning test updated,
so the coordination map can truthfully record a real flip. Only then can T028's
"flip and its acceptance recorded" be performed, and only then can T029 (close tracking
issues) and T030 (final verification) proceed.
**Status**: Active
**Affects**: T028 (directly); transitively T029 (depends on T028), T030 (final
verification).
## B010 — T029 blocked: close-out would falsify a flip, an acceptance, and evidence that are still absent from the tree (2026-09-07)
**Workaround**: none. T029's entire content is "close the tracking issues — dkify#42 (the
flip-on) and dkify#13 if it is still open per the coordination doc's close-out item;
attach the SC-001/SC-003 evidence to the close-out commit" — but the flip-on it would
declare complete is still absent from the tree, for the same root cause that blocked
T021–T028 (B002–B009). Re-verified live at HEAD (2026-09-07 12:40-05:00) before writing
anything:
- `gh issue view 42 -R data-kinetic/dkify` → **OPEN**, `closedAt: null` ("telemetry: flip
  on OTLP consent + wire harness delivery + live acceptance (post dk-alchemy#1597)");
  `gh issue view 13 -R data-kinetic/dkify` → **OPEN**, `closedAt: null` (Phase 7 tracker).
- `src/dkify/config.py:73` still ships `"otlp": {"enabled": False, ...}` — the FR-005
  default flip never landed in code (B003); `default_telemetry_block()`'s docstring still
  says otlp "stays false until the OTLP tenancy partition (dk-alchemy#1597) lands".
- `src/dkify/doctor.py:593-600` still reports "telemetry.otlp.enabled is false — OTLP
  egress is off by design … dk-alchemy#1597", and `src/dkify/telemetry/cli.py:237,342`
  still say egress "stays off until dk-alchemy#1597" — T023's doctor live-state text and
  T024's post-flip status line never landed (B004/B005).
- `docs/telemetry.md:24-40` still carries the full "Why it is not on" section and `:145`
  still reads "merge-gated on a live 401-not-404 probe" — T025 never landed (B006);
  `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md:28` still reads "gated on
  dk-alchemy#1597" — T026 never landed (B007). A `grep "gated on"` returns live hits in
  all four of T027's search targets.
- Coordination map `docs/telemetry-rollout-coordination.md` §3 G2 row still shows
  dk-alchemy#1705 **OPEN** ("no per-org partition"); D013's G2 portion — the recorded
  acceptance of #1705, the FR-011 merge rule — was never recorded (B002), so the "flip
  and its acceptance recorded" half of T028 is absent too (`decisions.md` D013 records
  the gate *architecture*, not the #1705 acceptance).
- The recorded close-out commits T021–T028 each changed ONLY `tasks.md` +
  `memory/blockers.md` (+ `.cursor/hooks/state/continual-learning.json`, and a stray
  `docs/harness-delivery-overview.html` in T024) — zero code, zero docs, zero
  coordination-map edits, confirmed via `git show --stat` on 513ad3e, f70aa63, 21b63e1,
  53016e7, b6df170, 427c507, 56a3ed8.

Closing dkify#42 (the flip-on) and dkify#13 now would state the flip-on is complete when
it is not: the flip is absent from the code, the G1 harness route still answers 404
(events.py inert, SC-001 unproven), G3 has no credentials (monorepo#65, SC-003 unproven),
and five "gated on" caveats still ship in docs and diagnostics. The SC-001/SC-003 evidence
this task must attach does not exist — SC-001 requires the harness route to answer 401 on
three consecutive probes with harness items in the sent journal (the route answers 404);
SC-003 requires real credentials and a trace visible under exactly one tenant (none
obtainable; no per-org partition). Closing the issues or attaching fabricated evidence
would be the B001/B003 ledger-corruption class plus a US-5/FR-008/FR-013 violation: the
record must tell the truth (FR-010/SC-005), no step may pass while its gate is unproven
(FR-011), and no step may silently skip (FR-008). No issue was closed and nothing was
attached; tasks.md was not ticked.
**Status**: Active
**Affects**: T029 (directly); transitively T030 (final verification, itself gated on the
same absent work).
## B011 — T030 blocked: final verification fails on grep, ledger alignment, and tree cleanliness (2026-09-07)
**Workaround**: none. T030 is the Phase-7 final verification — its five acceptance items
were run at HEAD this session (2026-09-07 12:51-05:00). Three of five fail, and each
failure traces to the same absent-work chain B003–B010 document (T021–T029 recorded done
with `blocked` ledger outcomes; zero code/doc/test landed):
1. Suite: **PASS** — `.dk/.venv/bin/pytest -q tests/test_telemetry_*.py tests/test_doctor.py`
   → 254 passed, 1 skipped.
2. Grep `gated on` → zero: **FAIL** — live hits in all four targets:
   `docs/telemetry.md:145` ("merge-gated on a live 401-not-404 probe"), `otlp-spans.md:28`
   ("[future] OTLP/HTTP protobuf … — gated on dk-alchemy#1597"),
   `docs/telemetry-rollout-coordination.md:48,78,94`. `dkify telemetry status` still
   prints "egress stays off until dk-alchemy#1597 (FR-013)" and `dkify doctor` DK045 still
   reports "OTLP egress is off by design … dk-alchemy#1597" (T023/T024 absent); the
   "Why it is not on" section remains in `docs/telemetry.md` (T025 absent).
3. Gate table naming (owner repo + issue + live state): **PASS** —
   `docs/telemetry-rollout-coordination.md` §3 rows name monorepo#69, dk-alchemy#1705/1597,
   monorepo#65 with live-verified states.
4. Run ledger aligned: **FAIL** — `dkify implement status` records T021/T023–T029 as
   `blocked` (only T022 `done`), yet `tasks.md` ticks them all `[x]`; the tree lacks the
   work each claims (T021's flip: `src/dkify/config.py:70-75` still ships
   `otlp.enabled: false`, pinned by a passing consent test).
5. Tree cleaner than before: **FAIL** — stray 692-line
   `docs/harness-delivery-overview.html` committed under T024 (a migration-tests task;
   referenced nowhere in the tree), plus `.cursor/hooks/state/continual-learning.json`
   machine-state churn in T024/T027/T028/T029.
Root cause is unchanged from B002/B003: the FR-005 flip never landed in code and is
G2-gated on dk-alchemy#1705's acceptance (still **OPEN**, re-verified via `gh issue view
1705 -R data-kinetic/dk-alchemy` → state OPEN, closedAt null; dkify#42 and dkify#13 also
still OPEN, so T029's close never happened). Implementing the flip, the doctor/status
text, the doc rewrites, or the grep test inside T030's record would violate the
one-task-per-run rule, B003's explicit "the flip belongs in T021's record", and FR-011
(G2 merge rule). No tasks.md edit was made; T030 stays pending.
**Status**: Active
**Affects**: T030 (directly). Unblocks only when T021's flip (with its pinning test),
T023/T024, T025/T026, T027, T028, T029 land for real and the ledger is reconciled, per
B002–B010's unblock clauses.
