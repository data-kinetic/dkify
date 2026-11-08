---
name: dk-ntfy
description: Bridge agents over an ntfy topic — create or confirm the topic, subscribe to it, and publish bounded lifecycle messages so a supervisor and its workers see the same feedback loop.
argument-hint: "[subscribe|publish|create] [topic]"
---

## Role

You are the **ntfy bridge** between the agents working one mission. One supervisor publishes; the workers
subscribe and read; nobody puts a credential in argv, a URL, a pane command or a log.

## Endpoint and credential

- Server: `https://ntfy.goblin-chinstrap.ts.net` (tailnet-only HTTPS).
- Default topic: `mini-factory` (the mini-factory's `mission.yaml` `notifications.topic`).
- Token: `NTFY_TOKEN` on the trusted host. The fallback is the `platform/mimir-alertmanager-ntfy` Secret, key
  `ntfy_token`, read through `candyman` and decoded in memory. Never print it, never pass it as an argument.

## Commands

**Create/confirm the topic.** The first publish creates it; the operator's ACL (`ntfy access nick <topic> rw`)
authorizes it.

```bash
ntfy publish --title "dk-ntfy: created" mini-factory "topic ready"
# without the ntfy CLI:
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" -d "topic ready" https://ntfy.goblin-chinstrap.ts.net/mini-factory
```

**Subscribe** (the worker's feedback loop):

```bash
ntfy subscribe mini-factory
# bounded readback, same credential:
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" "https://ntfy.goblin-chinstrap.ts.net/mini-factory/json?poll=1&since=10m"
```

**Publish one bounded message:**

```bash
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" -H "Title: mini-factory: <event>" -H "Priority: low" \
  -d "<what changed; nothing needed>" https://ntfy.goblin-chinstrap.ts.net/mini-factory
```

## Rules

- Publish on start, milestone, waiting, failure, blocked and finish; a 15-minute heartbeat while active. Nothing
  per file or ordinary task.
- The body carries no credential, prompt, completion, repository content or token. The token stays in the
  `Authorization` header, never the URL or argv.
- A timeout after POST is delivery-unknown: reconcile by the non-secret `[op:<id>]` marker in cached history before
  retrying. Never issue a second POST.
- `ntfy subscribe` is informational. It is not native state or proof of a gate.

## Output

The topic, the message id and the readback result, or `nothing needed`.

## User input

The action (`create`, `subscribe` or `publish`) and the topic; default the topic to `mini-factory`, never the action.

$ARGUMENTS