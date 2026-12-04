import importlib.util
import io
import json
import logging
import sys
import tempfile
import time
import unittest
from email.message import Message
from pathlib import Path
from types import ModuleType
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch


def load_trakt():
    # Load the actual plugin module without starting the MoviePilot host.
    app = ModuleType("app")
    app_log = ModuleType("app.log")
    app_log.logger = logging.getLogger(__name__)
    media = ModuleType("cloudsubscribe.core.media")
    media.TMDB_SOURCE = "tmdb"
    media.coerce_media_source = lambda source: source
    source = Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribe/core/trakt.py"
    spec = importlib.util.spec_from_file_location("cloudsubscribe.core.trakt", source)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app": app, "app.log": app_log, media.__name__: media}):
        spec.loader.exec_module(module)
    return module


trakt = load_trakt()


def entry(kind, tmdb_id):
    return {kind: {"ids": {"tmdb": tmdb_id}, "title": f"Title {tmdb_id}"}}


class WatchlistPaginationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "trakt.json"
        self.state.write_text(json.dumps({
            "client_id": "test-key",
            "access_token": "test-token",
            "expires_at": int(time.time()) + 3600,
            "synced": {"shows": ["1"], "movies": ["1"]},
        }), encoding="utf-8")

    def server(self, pages):
        def urlopen(request, *, timeout):
            url = urlsplit(request.full_url)
            query = parse_qs(url.query)
            kind = url.path.rsplit("/", 1)[-1]
            page = int(query.get("page", ["1"])[0])
            if "page" in query:
                self.assertEqual(query["limit"], ["250"])
                self.assertEqual(query["extended"], ["full"])
            payload, page_count = pages[kind, page]
            if isinstance(payload, Exception):
                raise payload
            response = io.BytesIO(json.dumps(payload).encode())
            response.headers = Message()
            if page_count is not None:
                response.headers["x-pagination-page-count"] = str(page_count)
            return response
        return patch.object(trakt.urllib.request, "urlopen", side_effect=urlopen)

    def test_sync_associates_new_items_on_page_two_for_both_media_types(self):
        pages = {
            ("shows", 1): ([entry("show", 1)], 2),
            ("shows", 2): ([entry("show", 1), entry("show", 2)], 2),
            ("movies", 1): ([entry("movie", 1)], 2),
            ("movies", 2): ([entry("movie", 3)], 2),
        }
        associated = []

        def subscribe(kind, item):
            associated.append((kind, item["tmdb_id"]))
            return True

        with self.server(pages):
            summary = trakt.run_watchlist_sync(subscribe, self.state)
        self.assertEqual(associated, [("shows", 2), ("movies", 3)])
        self.assertEqual(summary["added"], 2)
        self.assertEqual(summary["skipped"], 3)

    def test_default_association_budget_stays_at_ten_across_pages(self):
        pages = {
            ("shows", 1): ([entry("show", 1)], 2),
            ("shows", 2): ([entry("show", i) for i in range(2, 14)], 2),
            ("movies", 1): ([], 0),
        }
        associated = []

        def subscribe(kind, item):
            associated.append(item["tmdb_id"])
            return True

        with self.server(pages):
            summary = trakt.run_watchlist_sync(subscribe, self.state)
            self.assertEqual(summary["added"], 10)
            self.assertEqual(associated, list(range(2, 12)))
            associated.clear()
            summary = trakt.run_watchlist_sync(subscribe, self.state)
        self.assertEqual(summary["added"], 2)
        self.assertEqual(associated, [12, 13])

    def test_retains_successful_page_if_later_request_fails(self):
        first = [entry("movie", 2)]
        pages = {("movies", 1): (first, 2), ("movies", 2): (URLError("offline"), None)}
        with self.server(pages), self.assertLogs(trakt.logger, level="WARNING") as logs:
            self.assertEqual(trakt.TraktClient(self.state).watchlist("movies"), first)
        self.assertIn("page=2", logs.output[0])

    def test_stops_when_pagination_header_is_missing(self):
        first = [entry("movie", 2)]
        with self.server({("movies", 1): (first, None)}) as mock:
            self.assertEqual(trakt.TraktClient(self.state).watchlist("movies"), first)
        mock.assert_called_once()
