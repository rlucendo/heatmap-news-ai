"""Shared fixtures: edition 0, the rubric, an index built from edition 0, and a browser
(Chromium through Playwright) with built sites to open in it."""

import copy
import functools
import json
import threading
from collections.abc import Callable, Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, sync_playwright

from pipeline.build_site import build
from pipeline.validate import load_rubric

ROOT = Path(__file__).resolve().parent.parent
EDITION_0_PATH = ROOT / "data" / "editions" / "2026-12-21.json"

INDEX_FIELDS = (
    "id",
    "short_name",
    "title",
    "org",
    "date",
    "type",
    "horizon",
    "entities",
    "tags",
    "relevance",
)


@pytest.fixture(scope="session")
def _edition_0() -> dict:
    return json.loads(EDITION_0_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def edition(_edition_0) -> dict:
    """A fresh copy of edition 0 that each test can modify."""
    return copy.deepcopy(_edition_0)


@pytest.fixture(scope="session")
def rubric() -> dict:
    return load_rubric()


@pytest.fixture
def index(_edition_0) -> dict:
    """An index of edition 0, built the way the brief describes data/index.json."""
    records = [
        {
            **{field: item[field] for field in INDEX_FIELDS},
            "edition_id": _edition_0["edition_id"],
            "summary": item["summary"][:160],
        }
        for item in _edition_0["items"]
    ]
    return {"schema_version": 1, "generated_at": "2026-12-21T08:00:00+01:00", "items": records}


# Browser tests

DESKTOP = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@functools.cache
def _serve(directory: str) -> str:
    handler = functools.partial(_QuietHandler, directory=directory)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/"


@pytest.fixture(scope="session")
def serve_site(tmp_path_factory) -> Callable[..., str]:
    """Build a site from the given editions, serve it and return its URL.

    Never from the repo's data/, which changes with every edition.
    """

    def _site(name: str, *editions: dict) -> str:
        root = tmp_path_factory.mktemp(name)
        data_dir = root / "data"
        (data_dir / "editions").mkdir(parents=True)
        for edition in editions:
            (data_dir / "editions" / f"{edition['edition_id']}.json").write_text(json.dumps(edition))
        out = root / "site"
        build(out, data_dir)
        return _serve(str(out))

    return _site


@pytest.fixture(scope="session")
def site_url(serve_site, _edition_0) -> str:
    """A site with edition 0 only."""
    return serve_site("edition-0", _edition_0)


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def open_page(browser):
    """Open a URL (on a desktop or a phone) and collect console errors, which fail the test."""
    pages: list[tuple[Page, list[str]]] = []

    def _open(url: str, phone: bool = False, wait_for: str = "#box > *") -> Page:
        if phone:
            page = browser.new_page(viewport=PHONE, is_mobile=True, has_touch=True, timezone_id="UTC")
        else:
            page = browser.new_page(viewport=DESKTOP, timezone_id="UTC")
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(url)
        # Not wait_for_function(): it runs text as code, and the policy of the site forbids it.
        page.locator(wait_for).first.wait_for(state="attached")
        pages.append((page, errors))
        return page

    yield _open
    for page, errors in pages:
        page.close()
        assert errors == []


def block_titles(page: Page) -> list[str]:
    """The blocks of the map with their counts, such as "Tools 7"."""
    return [" ".join(title.split()) for title in page.locator("#box .grp").all_inner_texts()]
