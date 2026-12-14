# Runbook: the hub's stage environment

4 November 2026 · feature `019-open-work-closeout` · the environment the brief `_attic/open-work-2026-11-04.md` brought up

Stage is one single-node k3s guest, `hub-k3s`, on compute-node, running the hub's `stage` overlay (`k8s/overlays/stage`) in
namespace `dk-stage`, reached as `*.stage.example.com` through the old cluster's Traefik
(`infra/edge/hub-stage.yaml`). Every command that **changes** something below names the person who runs it; an
agent runs only the read-only ones. No secret value appears in this file, and none should ever be pasted into it.

| Thing | Where | Reached as |
|---|---|---|
| `hub-k3s` guest | compute-node `vmbr1` `198.51.100.15` (eth0), LAN `192.0.2.15` (eth1, management) | `ssh -J compute-node dk@198.51.100.15` |
| LiteLLM gateway | compute-node `198.51.100.14`, `infra/compute-node/compose.yaml`, port 4000 on all interfaces | `ssh -J compute-node dk@198.51.100.14` |
| Edge (TLS, route) | edge-node's cluster, namespace `hub-stage` | `ssh edge-node 'kubectl -n hub-stage …'` |
| Public route | DNS `*.stage.example.com` → `192.0.2.10` (edge-node DNAT) → `198.51.100.11` (Traefik) → `192.0.2.15:80` | `https://api.stage.example.com` |

## 1. Read the state (anyone, read-only)

```bash
# stage health, through the edge: 200 {"status":"ready","disabled":["runner_unreachable"]} is the known-good answer
curl -s -w ' HTTP %{http_code}\n' https://api.stage.example.com/v1/health/ready

# cluster state (from a workstation; the guest has no route from the LAN except its management NIC)
ssh -J compute-node dk@198.51.100.15 'sudo k3s kubectl -n dk-stage get pods,deploy,svc,ingressroute'

# the gateway's containers
ssh -J compute-node dk@198.51.100.14 'cd /srv/dk/infra/compute-node && sudo docker ps'

# the wildcard certificate (READY True, secret stage-wildcard-tls)
ssh edge-node 'kubectl -n hub-stage get certificate stage-wildcard --no-headers'

# what the edge forwards to right now (must be the management address, 192.0.2.15)
ssh edge-node 'kubectl -n hub-stage get endpoints hub-k3s -o jsonpath="{.subsets[*].addresses[*].ip}"'

# the app declaration against the pinned platform
./.venv/bin/dkify app check   # or: uv run --project packages/py/dkify dkify app check
```

## 2. Apply the edge file (Operator, on edge-node) — done 2026-11-04

`infra/edge/hub-stage.yaml` was corrected on 2026-11-04 to name the serving backend `192.0.2.15`
(`.dk/specs/019-open-work-closeout/verification/T006.md`). The live cluster already serves that address, so applying
the file is a no-op that makes the committed file and the cluster agree, and it is how any later edge change lands:

```bash
ssh edge-node 'kubectl -n hub-stage diff -f -' < infra/edge/hub-stage.yaml   # read-only: shows what would change
ssh edge-node 'kubectl apply -f -' < infra/edge/hub-stage.yaml                # Operator
```

Infrastructure is GitOps-only (`infra/README.md`): nothing applies this from CI. Applied 2026-11-04 on Operator's
instruction (`endpoints/hub-k3s configured`, the rest `unchanged`; `.dk/specs/019-open-work-closeout/verification/T013.md`).

## 3. Add the management address to the k3s certificate (Operator, on the guest) — done 2026-11-04

The k3s server runs with no options (`systemctl cat k3s` → `k3s server`), so its serving certificate carries the node
IP `198.51.100.15`, the cluster names and `hub-k3s` — not `192.0.2.15` (read 2026-11-04 from the `k3s-serving`
secret's `listener.cattle.io/cn-*` annotations). A kubeconfig fetched over the management address therefore fails
certificate validation. k3s adds a SAN from `/etc/rancher/k3s/config.yaml` and regenerates the serving certificate on
restart; nothing else changes.

```bash
ssh -J compute-node dk@198.51.100.15
# 1. declare the SAN (the file does not exist yet)
sudo install -d -m 0755 /etc/rancher/k3s
printf 'tls-san:\n  - 192.0.2.15\n' | sudo tee /etc/rancher/k3s/config.yaml
# 2. restart the server — workloads keep running; the API is unavailable for the restart (seconds)
sudo systemctl restart k3s
# 3. check the SAN is served
openssl s_client -connect 192.0.2.15:6443 </dev/null 2>/dev/null | openssl x509 -noout -ext subjectAltName
# 4. check a kubeconfig that names the management address works from a workstation
sudo sed 's/127.0.0.1/192.0.2.15/' /etc/rancher/k3s/k3s.yaml   # copy to ~/.kube/hub-k3s.yaml on the workstation
```
Then, on the workstation: `KUBECONFIG=~/.kube/hub-k3s.yaml kubectl -n dk-stage get pods` must answer without
`--insecure-skip-tls-verify`. The kubeconfig holds a client credential: it lives in `~/.kube`, never in this repo.

Done 2026-11-04 (steps 1–3): the file was written, k3s restarted at 07:28 UTC with no pod restarts, and the served
certificate now carries `IP Address:192.0.2.15`. The SAN appears a few seconds after the restart, on the listener's
first connections, so a check run in the same second as the restart can still show the old certificate. Step 4 (the
workstation kubeconfig) is Operator's when he wants one.

## 4. DNS: the wildcard is the scheme (Operator, in the zone) — the three flat records were deleted 2026-11-04

The records that exist (read 2026-11-03): `*.stage.example.com` and `stage.example.com` → `192.0.2.10`,
plus three flat records `hub-api`, `hub-litellm`, `hub-argocd` → `192.0.2.10`. The wildcard is the scheme: every
stage name is `<service>.stage.example.com`, routed by Host at the edge. The three flat records resolve to the same
edge but match no route, so they serve nothing; they are to be **deleted**, not kept "just in case". The zone is the
Route53 zone cert-manager's DNS-01 account issues from (`infra/edge/hub-stage.yaml`); list before deleting:

The three records were confirmed on 2026-11-04 (`dig`: A, TTL 60, `192.0.2.10`; nameservers `awsdns-*`), and the
deletion is a ready change batch, `infra/dns/delete-flat-hub-records.json`. The workstation's AWS CLI must be logged
in first (`aws login`, or the profile that owns the zone); the agent did not borrow cert-manager's credential.

```bash
ZONE=$(aws route53 list-hosted-zones-by-name --dns-name example.com --query 'HostedZones[0].Id' --output text)
aws route53 list-resource-record-sets --hosted-zone-id "$ZONE" \
  --query "ResourceRecordSets[?starts_with(Name, 'hub-')]"                                   # read-only: exactly the three
aws route53 change-resource-record-sets --hosted-zone-id "$ZONE" \
  --change-batch file://infra/dns/delete-flat-hub-records.json                             # Operator, or the agent on his word
dig +short hub-api.example.com hub-litellm.example.com hub-argocd.example.com   # empty after the TTL (60 s)
```
Ran 2026-11-04 with profile `ops-profile` after `aws login`: change `C0000000EXAMPLE00001` reached `INSYNC`, the
`hub-*` listing is empty, the two `stage` records are untouched (checklist row 3, done). The profile is the account root;
checklist row 6 asks for an IAM identity before the next zone change.

A new stage service needs **no DNS change**: an IngressRoute in `dk-stage` matching its Host is enough.

## 5. What stage does not have yet

| Gap | Today | Owner · when |
|---|---|---|
| Postgres backup | none; `postgres:16.4` StatefulSet, PVC `data-postgres-0` 10 Gi on `local-path`, 1 Gi memory limit, single node | Operator · before any soak that claims durability (brief item 12; tracked in `common/errata/open-work-dispositions-2026-11-04.md`) |
| Argo ownership | Argo is installed on the guest but no `Application` exists (read 2026-11-04); the overlay was applied by hand with `kubectl` | **Decided 2026-11-04: Argo from `main`** (D-20261104-argo-owns-stage). Operator applies `infra/argocd/os-api-stage.yaml` per § 7 |
| The image pin | hand-written in `k8s/overlays/stage/kustomization.yaml` (`sha256:e3d0f649…`), the digest the publish verdict named; it drifts from `main`'s verdict silently until the updater exists | parked (`common/parked-items.md`: updater and `dk` tenant row) |
| LiteLLM TLS | plain `http://198.51.100.14:4000` on the LAN; `env.ts` refuses that URL outside `DK_ENV=local`, which is why stage makes no model calls yet | parked (`common/parked-items.md`: LiteLLM under a TLS name) |
| DSN source of truth | `dk-database` and `dk-migrator` Secrets generated in-cluster; Doppler `dk/stg_osapi` holds Clerk keys only | **Decided 2026-11-04** (D-20261104-credential-homes): a credential for an in-cluster resource is born and stays in the cluster; a credential for an external service (Clerk, GitHub, the registry) lives in Doppler. The DSNs move to Doppler the day Postgres becomes a managed database, by the same rule |

## 6. Moving the stage pin by hand (Operator, until the updater exists)

The pin is the one line in `k8s/overlays/stage/kustomization.yaml` (`images[0].digest`). Change it only to a digest a
`verdict-<sha>` artifact of a successful `publish.yml` run names, in a reviewed PR, then on the guest:

```bash
ssh -J compute-node dk@198.51.100.15 'sudo k3s kubectl apply -k -' < <(kubectl kustomize k8s/overlays/stage)   # Operator
ssh -J compute-node dk@198.51.100.15 'sudo k3s kubectl -n dk-stage rollout status deploy/os-api'
curl -s https://api.stage.example.com/v1/health/ready
```

## 7. Let Argo own stage (Operator, on the guest) — deferred to `common/pre-production-checklist.md` row 2

Argo (`argocd` namespace: server, repo-server, applicationset and notifications controllers, dex, redis) is already
running on the guest. The repository is private, so Argo needs a **read-only** credential before the Application can
sync. Use a fine-grained GitHub token on the `dkify` account scoped to `data-kinetic/dk` with *Contents: read* and
nothing else; it is pasted from a file, never from a chat, and never into this repository.

```bash
ssh -J compute-node dk@198.51.100.15
# 1. the repository credential (the token is read from a file you delete afterwards)
sudo k3s kubectl -n argocd create secret generic repo-dk \
  --from-literal=type=git --from-literal=url=https://github.com/data-kinetic/dk.git \
  --from-literal=username=dkify --from-file=password=/tmp/ops/argocd-token && shred -u /tmp/ops/argocd-token
sudo k3s kubectl -n argocd label secret repo-dk argocd.argoproj.io/secret-type=repository
# 2. the Application (from the workstation: paste the file over ssh)
ssh -J compute-node dk@198.51.100.15 'sudo k3s kubectl apply -f -' < infra/argocd/os-api-stage.yaml
# 3. it converges on what main says; the running digest is the overlay's pin, so the first sync changes nothing
ssh -J compute-node dk@198.51.100.15 'sudo k3s kubectl -n argocd get application os-api-stage -o jsonpath="{.status.sync.status} {.status.health.status}{\"\n\"}"'
```
`Synced Healthy` closes item 1 of the dispositions errata. From then on, § 6's hand apply is not used: a pin change is
a PR to `main`, and Argo applies it. Prune stays off until every object in `dk-stage` is rendered by the overlay.

## 8. Credentials (Operator) — the replacement and revocation are deferred to `common/pre-production-checklist.md` row 1

Decided 2026-11-04 (D-20261104-runtime-image-credential): **no personal token pushes or pulls images.**

| Use | Credential | Where |
|---|---|---|
| Pushing `os-api` and, with intent 018 W2, the runtime image | the publishing workflow's own `GITHUB_TOKEN` with `packages: write` (`.github/workflows/publish.yml` already logs in to `ghcr.io` that way) | GitHub Actions only |
| Pulling images on `hub-k3s` | a **classic** PAT with `read:packages` only, on the `dkify` account (fine-grained tokens cannot read GHCR), stored as the `ghcr-pull` Secret | `dk-stage` namespace |
| Reading the repository for Argo | a fine-grained token, *Contents: read* on `data-kinetic/dk`, on the `dkify` account (§ 7) | `argocd` namespace |

**Order matters.** The `ghcr-pull` Secret read on 2026-11-04 logs in as `data-kinetic`, so treat it as made from the
pasted PAT until shown otherwise: replace it **before** that PAT is revoked, or the next pod restart cannot pull.

```bash
# on the guest; the new token is read from a file you delete afterwards
sudo k3s kubectl -n dk-stage create secret docker-registry ghcr-pull --docker-server=ghcr.io \
  --docker-username=dkify --docker-password="$(cat /tmp/ops/ghcr-pull-token)" --dry-run=client -o yaml \
  | sudo k3s kubectl apply -f - && shred -u /tmp/ops/ghcr-pull-token
# prove the pull still works, then revoke the pasted PAT at github.com/settings/tokens
sudo k3s kubectl -n dk-stage rollout restart deploy/os-api && sudo k3s kubectl -n dk-stage rollout status deploy/os-api
```

## Rollback

- Edge: re-apply the previous commit's `infra/edge/hub-stage.yaml` the same way (§2).
- SAN: remove `/etc/rancher/k3s/config.yaml` and restart k3s; the certificate is regenerated without it.
- Pin: re-apply the previous digest (§6, or a PR once Argo owns stage). A rollback is a pin change like any other.
- Argo: `kubectl -n argocd delete application os-api-stage` leaves every object in `dk-stage` in place (no cascade
  finalizer is set); the namespace goes back to hand applies.
