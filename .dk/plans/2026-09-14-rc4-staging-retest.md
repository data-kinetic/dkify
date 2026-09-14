# rc4 staging retest [NOLOG]

The user authorized completing the pilot release against isolated Carbon staging.
Rc3 live execution found dynamic Goose review, nested reviewer environment, and
ARC storage traversal failures. Preserve rc3 artifacts and failed attempts.

1. Integrate reviewed, dependency-complete fixes with regression and actual Goose
   rendering coverage; keep resource enforcement and credential allowlists.
2. Publish a new immutable 2.2.0rc4 wheel/source/image through mandatory gates.
3. Build E2B and ARC from the exact published wheel and tool closure, deploy only
   carbon-stg with matched source/image receipts, and repeat affected acceptance.
4. Retain explicit retry lineage, task changes, gate/review evidence, events and
   terminal receipts across local/E2B/ARC; do not waive review or merge work.
5. Update release evidence and remaining blockers. Stable2.2.0 is separate and
   requires testing its own exact artifacts; never replace prior releases.
