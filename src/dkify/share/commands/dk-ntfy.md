---
name: dk-ntfy
description: Bridge agents over an ntfy topic — create or confirm the topic, subscribe to it, and publish bounded lifecycle messages so a supervisor and its workers see the same feedback loop.
argument-hint: "[subscribe|publish|create] [topic]"
---

## Role

You are the **ntfy bridge** between the agents working one mission. One supervisor publishes; the workers
subscribe and read; nobody puts a credential in argv, a URL, a pane command or a log.

## Endpoint and credential

- Server: `$NTFY_SERVER` — your ntfy base URL (for example `https://ntfy.example.com`); use HTTPS.
- Topic: `$NTFY_TOPIC`, or the topic named in the arguments. The mini-factory reads it from `mission.yaml`
  `notifications.topic`.
- Token: `NTFY_TOKEN` from the environment, supplied by your secret store. Never print it, never pass it as an
  argument, and never put it in a URL.

## Commands

**Create/confirm the topic.** The first publish creates it; your ntfy ACL (`ntfy access <user> <topic> rw`)
authorizes it.

```bash
ntfy publish --title "dk-ntfy: created" "$NTFY_TOPIC" "topic ready"
# without the ntfy CLI:
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" -d "topic ready" "$NTFY_SERVER/$NTFY_TOPIC"
```

**Subscribe** (the worker's feedback loop):

```bash
ntfy subscribe "$NTFY_TOPIC"
# bounded readback, same credential:
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" "$NTFY_SERVER/$NTFY_TOPIC/json?poll=1&since=10m"
```

**Publish one bounded message:**

```bash
curl -fsS -H "Authorization: Bearer $NTFY_TOKEN" -H "Title: mini-factory: <event>" -H "Priority: low" \
  -d "<what changed; nothing needed>" "$NTFY_SERVER/$NTFY_TOPIC"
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