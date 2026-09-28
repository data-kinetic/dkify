#!/usr/bin/env python3
"""Record a redacted live `POST /v1/run-sync` exchange against DK-OS staging. [NOLOG]

Opt-in, and run by someone who holds a staging credential with `dkos:runs:write` (US-13,
FR-039). It drives the REAL client — `dkify.operational_sync.enqueue` then `sync` — and
records every request and response for three cases:

  (a) a new run is stored: 200, `replayed: false`;
  (b) the identical bytes re-sent under the same key: 200, `replayed: true` (the row is
      put back to `pending` locally, as a receipt lost on the way back would leave it);
  (c) the same key with other bytes: 409 `idempotency_key_reused`, which the drain holds
      as `conflicted` and names in the report's `held` list.

It refuses unless `DK_API_BASE` is DK-OS staging (`https://api.staging.datakinetic.com`)
and the checkout it is run from is enrolled with that endpoint. The checkout's own queue
is never touched: the runs are queued in a scratch store bound to the checkout's
enrollment, with run ids of their own.

    DK_API_BASE=https://api.staging.datakinetic.com \\
        .dk/.venv/bin/python scripts/record-dkos-run-sync-live.py --image <DK-OS image SHA>

DK-OS does not report its image over the API, so the operator reads it from the cluster
(the `api` pod's image) and passes it. The recording is written to
`fixtures/contracts/dkos-run-sync/live-staging-<date>.json` and a row naming the date, the
image and the dkify version is added to that directory's README.

Redaction follows `v1.json`: the bearer is `Bearer <REDACTED>`, mutation ids are
`<mutation:N>`, the User-Agent is `dkify/<version>`. `GET /v1/session` answers with the
principal and its memberships, so that body is not recorded — only its status. A recording
that contains the token anywhere is refused before it is written.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures/contracts/dkos-run-sync"
README = FIXTURES / "README.md"
SCHEMA = "dk.dkos-run-sync.live.v1"
STAGING_HOST = "api.staging.datakinetic.com"
STAGING_BASE = f"https://{STAGING_HOST}"
#: Recorded request headers, in canonical case — the set `v1.json` records.
RECORDED = ("Accept", "Authorization", "Content-Type", "Idempotency-Key", "User-Agent", "X-DKOS-Org")
SESSION_BODY = "<REDACTED: principal and memberships>"
CASES = ("a", "b", "c")
#: The README table the script appends to; one row per recording.
TABLE_HEADING = "## Live staging recordings"
IMAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/+-]{5,}")


class Refused(SystemExit):
    """The script will not run, or will not keep what it recorded. One line, with the remedy."""

    def __init__(self, message: str):
        super().__init__(f"record-dkos-run-sync-live: {message}")


def staging_base(value: str | None) -> str:
    """`DK_API_BASE` normalized, or `Refused` unless it is DK-OS staging over https."""
    if not value:
        raise Refused(f"DK_API_BASE is not set; this script records only against {STAGING_BASE}")
    parts = urlsplit(value.strip())
    if (parts.scheme != "https" or parts.hostname != STAGING_HOST or parts.port not in (None, 443)
            or parts.username or parts.password or parts.path.strip("/") or parts.query or parts.fragment):
        raise Refused(f"DK_API_BASE is {value!r}, not DK-OS staging; this script records only against "
                      f"{STAGING_BASE}")
    return STAGING_BASE


class _Recorder:
    """Every HTTP request dkify makes, with the answer `dkos.request` returned for it."""

    def __init__(self):
        self.seen: list[dict] = []

    def __enter__(self):
        from dkify import dkos

        self._dkos, self._urlopen, self._request = dkos, urllib.request.urlopen, dkos.request

        def urlopen(req, *args, **kwargs):
            self.seen.append({"method": req.get_method(), "path": urlsplit(req.full_url).path,
                              "headers": dict(req.header_items()), "body": req.data, "response": None})
            return self._urlopen(req, *args, **kwargs)

        def request(*args, **kwargs):
            before = len(self.seen)
            status, body = self._request(*args, **kwargs)
            for seen in self.seen[before:]:
                seen["response"] = {"status": status, "body": body}
            return status, body

        urllib.request.urlopen, dkos.request = urlopen, request
        return self

    def __exit__(self, *exc):
        urllib.request.urlopen, self._dkos.request = self._urlopen, self._request


class _Names:
    """Mutation ids recorded as `<mutation:N>`, numbered in order of first appearance."""

    def __init__(self):
        self.names: dict[str, str] = {}

    def learn(self, mutation_id: str) -> None:
        self.names.setdefault(mutation_id, f"<mutation:{len(self.names) + 1}>")

    def __call__(self, value):
        if isinstance(value, dict):
            return {k: self(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self(v) for v in value]
        return self.names.get(value, value) if isinstance(value, str) else value


def _redact(seen: dict, names: _Names, token: str) -> dict:
    headers = {name.lower(): value for name, value in seen["headers"].items()}
    body = json.loads(seen["body"]) if seen["body"] else None
    if isinstance(body, dict) and isinstance(body.get("mutation_id"), str):
        names.learn(body["mutation_id"])
    recorded = {}
    for name in RECORDED:
        value = headers.get(name.lower())
        if value is None:
            continue
        if name == "Authorization":
            if value != f"Bearer {token}":
                raise Refused("a request carried a bearer other than the bound credential's")
            value = "Bearer <REDACTED>"
        elif name == "User-Agent":
            value = re.sub(r"^dkify/\S+$", "dkify/<version>", value)
        recorded[name] = value
    response = dict(seen["response"] or {"status": 0, "body": None})
    if seen["path"].rstrip("/").endswith("/v1/session"):
        response["body"] = SESSION_BODY
    return {"request": names({"method": seen["method"], "path": seen["path"], "headers": recorded, "body": body}),
            "response": names(response)}


def _run(run_id: str):
    from dkify.ledger.schema import Run

    now = datetime.now(UTC).replace(microsecond=0)
    return Run(run_id=run_id, command="dk-implement", kind="task", task_id="T001", started_at=now,
               ended_at=now, outcome="done")


def record(binding: dict, token: str, *, image: str, today: str, scratch: Path) -> dict:
    """Drive (a), (b) and (c) through `operational_sync` with `binding`, in `scratch`.

    `binding` is the checkout's registered enrollment; `token` is its bearer, used only to
    prove the recording does not contain it."""
    from dkify import __version__, dkos
    from dkify import operational_sync as s
    from dkify.store.db import open_store

    dkos._CONFIRMED.clear()
    original = s.load_binding
    s.load_binding = lambda _root, include_pending=False: binding
    names, interactions = _Names(), []
    run_id = f"live-{today}-{uuid.uuid4().hex[:12]}"
    try:
        with _Recorder() as recorder:
            capabilities = dkos.request(binding["api_base"], token, "GET", "capabilities",
                                        org_slug=binding.get("org_slug"))[0]

            def step(case, name, setup, prepare):
                prepare()
                before = len(recorder.seen)
                report = s.sync(scratch)
                interactions.append({"case": case, "name": name, "setup": setup,
                                     "exchanges": [_redact(r, names, token) for r in recorder.seen[before:]],
                                     "handled": names(report)})

            def first():
                if not s.enqueue(scratch, _run(run_id), detach=False):
                    raise Refused("the run was not queued: the enrollment does not accept it")

            def lose_receipt():
                with open_store(scratch) as connection:
                    connection.execute("UPDATE operational_run_sync SET state='pending', receipt=NULL "
                                       "WHERE state='accepted'")

            def reuse_key():
                from dkify.run_sync import content_hash

                with open_store(scratch) as connection:
                    row = connection.execute("SELECT binding, payload FROM operational_run_sync "
                                             "WHERE state='accepted'").fetchone()
                    payload = json.loads(row["payload"])
                    run = {**payload["run"], "attempt": payload["run"].get("attempt", 1) + 1}
                    other = {**payload, "run": run, "content_hash": content_hash(run)}
                    connection.execute("INSERT INTO operational_run_sync(id,binding,payload) VALUES(?,?,?)",
                                       (content_hash([row["binding"], other]), row["binding"], json.dumps(other)))

            step("a", "a new run is stored", f"enqueue {run_id}", first)
            step("b", "the identical bytes re-sent are replayed",
                 "the accepted row is put back to pending, as a lost receipt leaves it", lose_receipt)
            step("c", "the same key with other bytes is refused, and held",
                 "queue the same mutation_id with run.attempt + 1 (and its content_hash)", reuse_key)
    finally:
        s.load_binding = original
    recording = {
        "schema": SCHEMA,
        "recorded": {"date": today, "host": urlsplit(binding["api_base"]).hostname, "api_base": binding["api_base"],
                     "org": binding.get("org_slug"), "dkos_image": image, "dkify_version": __version__},
        "client": {"name": "dkify", "implementation": "dkify.operational_sync.sync"},
        "coverage": {
            "capabilities_status": capabilities,
            "envelopes": "bare run: no feature section",
            "note": ("GET /v1/capabilities answered 200: the destination's feature support is not exercised here"
                     if capabilities == 200 else
                     f"GET /v1/capabilities answered {capabilities} authenticated, so only bare-run envelopes "
                     "are covered"),
        },
        "redaction": {
            "Authorization": "Bearer <REDACTED> — the bearer token is never recorded [NOLOG]",
            "mutation_id": "<mutation:N>, numbered in order of first appearance",
            "User-Agent": "dkify/<version> — the client sends `dkify/` + its release",
            "GET /v1/session": "body not recorded: it names the principal and its memberships",
        },
        "interactions": interactions,
    }
    if token in json.dumps(recording):
        raise Refused("the bearer token reached the recording; nothing was written")
    return recording


def problems(recording: dict) -> list[str]:
    """What a recording fails to show; empty when (a), (b) and (c) are all there."""
    found = []
    by_case = {i.get("case"): i for i in recording.get("interactions", [])}
    if recording.get("schema") != SCHEMA:
        found.append(f"schema is {recording.get('schema')!r}, not {SCHEMA}")
    if (recording.get("recorded") or {}).get("host") != STAGING_HOST:
        found.append(f"recorded against {(recording.get('recorded') or {}).get('host')!r}, not {STAGING_HOST}")
    for key in ("date", "dkos_image", "dkify_version"):
        if not (recording.get("recorded") or {}).get(key):
            found.append(f"recorded.{key} is missing")

    def post(case):
        exchanges = [e for e in (by_case.get(case) or {}).get("exchanges", []) if e["request"]["method"] == "POST"]
        return exchanges[0] if len(exchanges) == 1 else None

    a, b, c = (post(case) for case in CASES)
    for case, exchange in zip(CASES, (a, b, c), strict=True):
        if exchange is None:
            found.append(f"({case}) does not hold exactly one POST /v1/run-sync")
    if a and not (a["response"]["status"] == 200 and (a["response"]["body"] or {}).get("replayed") is False):
        found.append(f"(a) answered {a['response']}, not 200 with replayed: false")
    if b and not (b["response"]["status"] == 200 and (b["response"]["body"] or {}).get("replayed") is True):
        found.append(f"(b) answered {b['response']}, not 200 with replayed: true")
    if a and b and a["request"] != b["request"]:
        found.append("(b) did not re-send (a)'s request byte for byte")
    if c:
        if not (c["response"]["status"] == 409
                and (c["response"]["body"] or {}).get("reason") == "idempotency_key_reused"):
            found.append(f"(c) answered {c['response']}, not 409 idempotency_key_reused")
        if a and (c["request"]["headers"].get("Idempotency-Key") != a["request"]["headers"].get("Idempotency-Key")
                  or c["request"]["body"] == a["request"]["body"]):
            found.append("(c) is not (a)'s key with other bytes")
        held = (by_case["c"].get("handled") or {}).get("held") or []
        run_id = c["request"]["body"]["run"]["run_id"]
        if {"run_id": run_id, "state": "conflicted", "reason": "idempotency_key_reused"} not in held:
            found.append(f"(c)'s report does not hold {run_id} as conflicted with idempotency_key_reused")
    for exchange in (e for i in recording.get("interactions", []) for e in i["exchanges"]):
        if exchange["request"]["headers"].get("Authorization") not in (None, "Bearer <REDACTED>"):
            found.append("an Authorization header is not redacted")
            break
    return found


def readme_row(recording: dict, filename: str) -> str:
    recorded = recording["recorded"]
    return (f"| {recorded['date']} | `{filename}` | `{recorded['dkos_image']}` | {recorded['dkify_version']} "
            f"| {recording['coverage']['envelopes']} (capabilities {recording['coverage']['capabilities_status']}) |")


def add_readme_row(text: str, row: str, filename: str) -> str:
    """`text` with `row` in the live-recordings table, replacing the row for `filename`."""
    if TABLE_HEADING not in text:
        raise Refused(f"{README} has no {TABLE_HEADING!r} section")
    head, _, rest = text.partition(TABLE_HEADING)
    lines = rest.split("\n")
    table = [n for n, line in enumerate(lines) if line.startswith("|")]
    if len(table) < 2:
        raise Refused(f"the {TABLE_HEADING!r} section has no table")
    rows = [n for n in table[2:] if f"`{filename}`" in lines[n]]
    if rows:
        lines[rows[0]] = row
    else:
        lines.insert(table[-1] + 1, row)
    return head + TABLE_HEADING + "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--image", required=True, help="the DK-OS api image observed on staging (tag or digest)")
    parser.add_argument("--checkout", type=Path, default=Path.cwd(),
                        help="the enrolled checkout whose binding and credential are used (default: cwd)")
    parser.add_argument("--out", type=Path, help="default: fixtures/contracts/dkos-run-sync/live-staging-<date>.json")
    args = parser.parse_args(argv)
    base = staging_base(os.environ.get("DK_API_BASE"))
    if not IMAGE.fullmatch(args.image):
        raise Refused(f"--image {args.image!r} does not look like an image tag or digest")

    from dkify import auth
    from dkify.credential_store import CredentialStoreError
    from dkify.enrollment import load_binding

    binding = load_binding(args.checkout)
    if not binding:
        raise Refused(f"{args.checkout} has no completed enrollment: `dkify mesh enroll` it with DK-OS staging")
    if str(binding.get("api_base") or "").rstrip("/") != base:
        raise Refused(f"{args.checkout} is enrolled with {binding.get('api_base')!r}, not {base}")
    try:
        token = auth.bound_credential(profile=binding["profile"], org_id=binding["org_id"],
                                      api_base=binding["api_base"]).token
    except CredentialStoreError as exc:
        raise Refused(f"no usable credential in profile {binding['profile']!r} ({exc}) — run `dkify auth login`") \
            from None
    today = datetime.now(UTC).date().isoformat()
    out = args.out or FIXTURES / f"live-staging-{today}.json"
    with tempfile.TemporaryDirectory(prefix="dkify-live-run-sync-") as scratch:
        recording = record(binding, token, image=args.image, today=today, scratch=Path(scratch))
    text = json.dumps(recording, indent=2) + "\n"
    found = problems(recording)
    if found:
        failed = out.with_name(out.stem + ".failed.json")
        failed.write_text(text)
        print(f"record-dkos-run-sync-live: the exchange did not show (a), (b) and (c); kept for review at "
              f"{failed} and NOT added to the README:", file=sys.stderr)
        for problem in found:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    out.write_text(text)
    if out.parent.resolve() == FIXTURES.resolve():
        README.write_text(add_readme_row(README.read_text(), readme_row(recording, out.name), out.name))
    print(f"recorded {out} ({recording['coverage']['note']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
