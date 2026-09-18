#!/usr/bin/env python3
"""Headless fallback for filling a Plane project's Overview rich-text body.

The Overview body is a collaborative editor doc that the REST API cannot write (see
.dk/memory/plane-api-description-write-limits.md). The PRIMARY route is the dk-plane
`overview` skill mode driving the Chrome DevTools MCP against the user's logged-in
Chrome. This script is the OPTIONAL headless fallback for cron/unattended runs: it uses
Playwright with a saved login (storageState) so no MCP connection is required.

One-time auth (saves the Plane session to a storageState file):
    python .dk/plane/browser/fill_overview.py login --state .dk/plane/browser/.plane-auth.json

Fill an Overview body from generated markdown (idempotent — skips if already populated
unless --force):
    python .dk/plane/browser/fill_overview.py fill \
        --ws blai --project <project_id> \
        --content _discovery/overview/karo.md \
        --state .dk/plane/browser/.plane-auth.json [--force]

Playwright is an optional dependency (`pip install playwright && playwright install
chromium`); this script imports it lazily and prints actionable guidance if missing.
NEVER commit the storageState file — it holds a live session (add to .gitignore).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP = "https://app.plane.so"


def _playwright():
    try:
        from playwright.sync_api import sync_playwright  # noqa: PLC0415
    except ImportError:
        sys.exit("playwright not installed — run: pip install playwright && "
                 "playwright install chromium")
    return sync_playwright


def login(args):
    """Open a headed browser, let the user log into Plane, then save the session."""
    sync_playwright = _playwright()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto(f"{APP}/")
        input("Log into Plane in the opened browser, then press Enter here to save the "
              "session... ")
        Path(args.state).parent.mkdir(parents=True, exist_ok=True)
        ctx.storage_state(path=args.state)
        browser.close()
    print(f"saved session -> {args.state}")


def fill(args):
    """Navigate to the project Overview and paste the markdown body into the editor.
    Idempotent: if the editor already has content, skip unless --force."""
    sync_playwright = _playwright()
    content = Path(args.content).read_text(encoding="utf-8").strip()
    if not content:
        sys.exit(f"empty content file: {args.content}")
    url = f"{APP}/{args.ws}/projects/{args.project}/overview/"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=args.headless)
        ctx = browser.new_context(storage_state=args.state)
        page = ctx.new_page()
        page.goto(url, wait_until="networkidle")
        # The description editor renders as a contenteditable / placeholder "Press '/'".
        editor = page.locator("[contenteditable='true']").first
        editor.wait_for(timeout=15000)
        existing = (editor.inner_text() or "").strip()
        if existing and not args.force:
            print(f"overview body already populated ({len(existing)} chars) — skipping "
                  "(pass --force to overwrite)")
            browser.close()
            return
        editor.click()
        if args.force and existing:
            page.keyboard.press("Control+A")
            page.keyboard.press("Delete")
        # Plane's editor renders markdown shortcuts as you type; type the markdown body.
        editor.type(content, delay=2)
        page.wait_for_timeout(1500)         # let the autosave fire
        shot = Path(args.content).with_suffix(".filled.png")
        page.screenshot(path=str(shot))
        browser.close()
    print(f"filled overview body for project {args.project} (screenshot: {shot})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fill_overview", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("login", help="save a Plane session to a storageState file")
    pl.add_argument("--state", default=".dk/plane/browser/.plane-auth.json")
    pl.set_defaults(func=login)
    pf = sub.add_parser("fill", help="fill a project Overview body from markdown")
    pf.add_argument("--ws", required=True, help="workspace slug")
    pf.add_argument("--project", required=True, help="project id")
    pf.add_argument("--content", required=True, help="markdown file to paste")
    pf.add_argument("--state", default=".dk/plane/browser/.plane-auth.json")
    pf.add_argument("--headless", action="store_true", default=True)
    pf.add_argument("--force", action="store_true", help="overwrite an existing body")
    pf.set_defaults(func=fill)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    main()
