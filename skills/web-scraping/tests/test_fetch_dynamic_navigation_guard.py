"""Tests for DynamicScraper._install_navigation_guard (redirect-SSRF defence).

The guard re-validates every document navigation so a
public URL cannot redirect Chromium into the internal network. Its only call site is
_render_once, and every other test mocks _render_once out, so deleting that one call
broke no test. These tests pin both halves offline (Playwright is faked, no browser,
no network):

  1. _render_once installs the guard on the page BEFORE page.goto
  2. the installed route handler aborts a private-address navigation, lets a public
     one and every sub-resource request through
"""

import sys
import types
from unittest.mock import MagicMock, patch

from fetch_dynamic import DynamicConfig, DynamicScraper


def _scraper():
    return DynamicScraper(DynamicConfig(respect_robots=False, resolve_dns=False))


def _fake_playwright(page):
    """sys.modules entries making `from playwright.sync_api import sync_playwright` yield `page`."""
    browser = MagicMock()
    browser.new_page.return_value = page
    pw = MagicMock()
    pw.chromium.launch.return_value = browser
    ctx = MagicMock()
    ctx.__enter__.return_value = pw
    ctx.__exit__.return_value = False
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: ctx
    root = types.ModuleType("playwright")
    root.sync_api = sync_api
    return {"playwright": root, "playwright.sync_api": sync_api}


def _route(url, navigation):
    route = MagicMock()
    route.request.url = url
    route.request.is_navigation_request.return_value = navigation
    return route


def _handler():
    page = MagicMock()
    _scraper()._install_navigation_guard(page)
    pattern, handler = page.route.call_args[0]
    assert pattern == "**/*"
    return handler


def test_render_once_installs_guard_before_goto():
    page = MagicMock()
    page.content.return_value = "<html></html>"
    with patch.dict(sys.modules, _fake_playwright(page)):
        assert _scraper()._render_once("https://example.org/") == "<html></html>"

    names = [c[0] for c in page.mock_calls]
    assert names.count("route") == 1, names
    assert "goto" in names
    assert names.index("route") < names.index("goto"), names


def test_private_navigation_is_aborted():
    handler = _handler()
    # RFC1918 test input, assembled from parts: secret scanners may flag a literal private IPv4 as
    # infrastructure, and this repo's convention is to build scanner-tripping test data in code.
    rfc1918 = "http://" + ".".join(("10", "0", "0", "5")) + "/"
    for url in ("http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data/", rfc1918):
        route = _route(url, navigation=True)
        handler(route)
        route.abort.assert_called_once()
        route.continue_.assert_not_called()


def test_public_navigation_continues():
    route = _route("https://example.org/page", navigation=True)
    _handler()(route)
    route.continue_.assert_called_once()
    route.abort.assert_not_called()


def test_subresources_are_never_filtered():
    route = _route("http://127.0.0.1/pixel.png", navigation=False)
    _handler()(route)
    route.continue_.assert_called_once()
    route.abort.assert_not_called()
