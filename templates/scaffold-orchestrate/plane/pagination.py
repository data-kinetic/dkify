"""Cursor pagination traversal (discovery doc 03).

Plane cursors are `value:offset:is_prev`; responses carry next_cursor /
next_page_results. Start with no cursor, loop while next_page_results is true,
feed next_cursor back, hold per_page constant.
"""

from __future__ import annotations

import urllib.parse


def paginate(http, path, *, fields=None, expand=None, per_page=100, max_pages=10_000):
    """Yield each item across all pages of a list endpoint.

    Tolerates non-paginated list endpoints that return a bare list.
    """
    cursor = None
    pages = 0
    while True:
        pages += 1
        if pages > max_pages:  # runaway guard
            return
        page_path = _with_query(path, per_page=per_page, cursor=cursor)
        resp = http.get(page_path, fields=fields, expand=expand)
        if isinstance(resp, list):          # endpoint not paginated
            yield from resp
            return
        if not isinstance(resp, dict):
            return
        for item in resp.get("results", []) or []:
            yield item
        if not resp.get("next_page_results"):
            return
        cursor = resp.get("next_cursor")
        if not cursor:
            return


def collect(http, path, **kw):
    return list(paginate(http, path, **kw))


def _with_query(path, *, per_page, cursor):
    params = {"per_page": per_page}
    if cursor:
        params["cursor"] = cursor
    sep = "&" if "?" in path else "?"
    return path + sep + urllib.parse.urlencode(params)
