"""Cursor pagination traversal — with a fake http layer (no network)."""

from plane.pagination import paginate, collect


class FakeHttp:
    """Serves canned pages keyed by the cursor in the query string."""

    def __init__(self, pages):
        self.pages = pages   # list of dicts (envelopes) or a bare list
        self.calls = []

    def get(self, path, *, fields=None, expand=None):
        self.calls.append(path)
        if isinstance(self.pages, list) and self.pages and isinstance(self.pages[0], dict) and "results" in self.pages[0]:
            # multi-page: pick by how many calls so far
            idx = len(self.calls) - 1
            return self.pages[idx]
        return self.pages  # bare list endpoint


def test_traverses_all_pages():
    pages = [
        {"results": [1, 2], "next_page_results": True, "next_cursor": "20:1:0"},
        {"results": [3, 4], "next_page_results": True, "next_cursor": "20:2:0"},
        {"results": [5], "next_page_results": False, "next_cursor": ""},
    ]
    http = FakeHttp(pages)
    assert collect(http, "work-items/") == [1, 2, 3, 4, 5]
    assert len(http.calls) == 3


def test_stops_on_no_next():
    pages = [{"results": [1], "next_page_results": False}]
    http = FakeHttp(pages)
    assert collect(http, "x/") == [1]
    assert len(http.calls) == 1


def test_tolerates_bare_list_endpoint():
    http = FakeHttp([{"id": "a"}, {"id": "b"}])
    out = list(paginate(http, "states/"))
    assert [o["id"] for o in out] == ["a", "b"]
    assert len(http.calls) == 1  # no cursor loop for a bare list
