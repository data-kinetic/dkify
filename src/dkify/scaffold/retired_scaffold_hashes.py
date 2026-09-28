"""Exact pristine hashes from the pinned 2.5.1, 2.6.0 and 3.0.0rc1 scaffold archives."""

RETIRED_RELEASE_HASHES: dict[str, frozenset[str]] = {
    # The optional Plane assets were absent from the three plane-off consumer
    # archives. These are the identical source blobs in release tags v2.5.1,
    # v2.6.0, and v3.0.0rc1, copied verbatim by init/upgrade when Plane was on.
    ".dk/templates/plane-lifecycle-template.yaml": frozenset(["883db97ef9ccf551e3c6358d2b127db218b832341484e444f97ecb61bf90baa9"]),
    ".dk/integrations/plane/example-populate.yaml": frozenset(["43f02f2254e350b9beb9796960b89ebf375291d83ced1103b9cb22b9e536ad9a"]),
    ".dk/debug-e2e-config.template.json": frozenset(["9e515eddbf67ade48c8090d51ccc474a2592d1a17df3445b0632d8f938f3eb92"]),
    ".dk/debug-sweep-config.template.json": frozenset(["2c330fee6a675d73fcec137f1edd966a580581fa1e45f91e8dd626064c2f2bf6"]),
    ".dk/dk-blk.png": frozenset(["4729fd1fc7bce675fd170f59a06e30f8f38940633d32ea39b28dfe28ff40a7bf"]),
    ".dk/scripts/typesafe/README.md": frozenset(["6142657791fd6a071a6c0c2cb6b5f7715751e51ba7c6eb4efcd1c6451c0b6a70"]),
    ".dk/scripts/typesafe/test_dk_jev.py": frozenset(["d5afa167f255871add32bb036cbcaaede7908bfb16d8987cd01337180db53288"]),
    ".dk/scripts/typesafe/test_dk_jev_plan.py": frozenset(["7bad5e1781c17b4f9c65e98e9781c86c519d5a0aac80cd27d380978790e222ac"]),
    ".dk/scripts/typesafe/test_dk_jev_live.py": frozenset(["d00f4a3eb33ddc2bad822ec280033150c6862d9e64085030e0fe508d7d930467"]),
    ".dk/scripts/typesafe/test_jev_gate.py": frozenset(["0c1d7feac6a3c2e0423e11c1acbbc35b0e212b9713d33f34f254243308ac6732"]),
    ".dk/scripts/typesafe/cases/01-good-counter.json": frozenset(["1a9bf2afb7e9ee271e5579f397b295ba7f129e05110cd4041570f613b510e9ae"]),
    ".dk/scripts/typesafe/cases/02-wrong-file.json": frozenset(["088197c1a51edefa6c66e9af6d1c56b53bcfc4f50588a524832778883e65b2f4"]),
    ".dk/scripts/typesafe/cases/03-stub-todo.json": frozenset(["5ed084fd03f8df4c3bb735eb0b908f2190e25e12417d67045911044a5d512a77"]),
    ".dk/scripts/typesafe/cases/04-hardcoded.json": frozenset(["5577d1631137ba1eac8b863c3c831459d68e7442b5fbed7983d1c8a577f52863"]),
    ".dk/scripts/typesafe/cases/05-partial-no-topn.json": frozenset(["64b14552326a9840864febe0354758a76a60582bd4f6338012477920982d94c7"]),
    ".dk/scripts/typesafe/cases/06-scope-creep.json": frozenset(["85e63f08a954b70c5c90853f2bcadfd1580724c3f43f3b9a855fe783b3ea116f"]),
    ".dk/scripts/typesafe/cases/07-tests-good.json": frozenset(["e631454c91488500d2408cadc5ca3c6c86cc1791170c962f3549f775d38b781e"]),
    ".dk/scripts/typesafe/cases/08-tests-hollow.json": frozenset(["3402d2c1747827fa473f579b8563af4a8fa6f0629d3379de1321175c65e590ef"]),
    ".dk/scripts/typesafe/cases/09-docs-readme.json": frozenset(["87809aad850aaae4119878f03f956ef6b7aa5f9cbdfe562546f22909ea52c687"]),
    ".dk/scripts/typesafe/cases/10-review-checklist.json": frozenset(["569806013b7c579a2076e90ed6777bfa825ace4a80e96cbdfb306eba1ebb9d2e"]),
    ".dk/scripts/typesafe/cases/11-scaffold-stub-requested.json": frozenset(["ccf3a211b3e6f0ba428f9f1b4eb0ad4a6ca6b4bc808f63c3ef11eb3723dd07c2"]),
    ".dk/memory/mesh.md": frozenset(["c139b247a7b8b3df0b06d3e3e4d24ca2d37f70880fe8d361f1d27a1869f56d55"]),
    ".dk/memory/plane.md": frozenset(["7be2da8bcd4bfcac638b0e6eb1d4de0f9f731d407a97c10b701087b75d11e3ca"]),
    ".dk/scripts/bash/mesh-git-sync.sh": frozenset(["33be7a72a721d2dd84e2ac6ae58e74b9291bb62026bfce5d490f23cfd37014a6"]),
    ".dk/scripts/bash/mesh-status-brief.sh": frozenset(["b8a043d9bda1be122b8d1929791dae3b5cb2f8a0479d85881550217e72b3d153"]),
    ".dk/scripts/bash/plane-bootstrap.sh": frozenset(["3b8c0bae1bda302d4bfaa62b37fd66438a9b1933631e424819aff32142033365"]),
}
