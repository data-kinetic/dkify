# Isolated Carbon staging [NOLOG][TENISO]

User approved full implementation 2026-09-14. Preserve dev/prod and existing worktrees.

- [ ] Alchemy: carbon-stg on Penguin, independent CNPG5Gi/roles/backups/secrets, Doppler carbon-penguin-stg/stg; provider-only copies from carbon-platform/stg. API NodePort31082 and public api.staging.datakinetic.com. Stg deployment source staging only; dev/prod retain main.
- [ ] dkify2.2.0rc2: atomic max-concurrent1, duplicate identity, capacity refusal, credential isolation, storage admission; verify/publish exact artifacts preservingrc1.
- [ ] Carbon: reviewed PR167 integration, staging branch/publisher/deploy guards, private ARC Debian runtime using same pinned tools/wheel as E2B, TLS/API-only access and PVC10Gi, secret allowlists.
- [ ] Vercel: no-hype-ai-linked account existing project, staging branch domain app.staging.datakinetic.com, isolated Clerk/API callbacks/CORS.
- [ ] Private disposable data-kinetic/carbon-dkify-stg-acceptance, dedicated staging GitHub App161456086, app webhook signature delivery, supported org/project/repo enrollment.
- [ ] E2B: existing stg token, new template fromrc2 and checksum dependency closure includingpackaging, explicit target/receipt flags, fresh readiness before secret config.
- [ ] Live API/frontend/local/E2B/ARC execution, failure/restart/lease/cancel/replay/tenant/grant expiry-revocation acceptance. Record actual evidence/BLOCKERS/manifest. Stable2.2.0 remains separate.

Resources API250m/256Mi ->1CPU/512Mi; PG250m/512Mi ->500m/1Gi; ARC1CPU/2Gi ->2CPU/4Gi; TLS25m/64Mi ->100m/128Mi. PVC sizes are not enforced local-path quotas; guard disk consumption. No restored legacy staging data; no production mutations.
