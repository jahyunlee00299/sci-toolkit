"""Tests for RateLimiter/ResponseCache wiring into fetch_dynamic.DynamicScraper.

fetch_dynamic
rendered every URL with Playwright directly and had no rate limiting, no
response cache, and no --delay/--retries CLI surface — unlike fetch_static's
PoliteHttpClient path. These tests exercise DynamicScraper.render() with
_render_once mocked out (no real Chromium/network needed) so cache hits,
retry/backoff, and per-domain spacing are verified offline.
"""

from unittest.mock import patch

import pytest

from _common import ScrapeError
from fetch_dynamic import DynamicConfig, DynamicScraper, _build_parser


def _scraper(**overrides):
    config = DynamicConfig(respect_robots=False, resolve_dns=False, **overrides)
    return DynamicScraper(config)


# --------------------------------------------------------------------------
# ResponseCache wiring
# --------------------------------------------------------------------------

def test_render_uses_cache_on_second_call(tmp_path):
    scraper = _scraper(use_cache=True, min_delay=0.0)
    scraper.cache.cache_dir = tmp_path
    scraper.cache.cache_dir.mkdir(parents=True, exist_ok=True)

    with patch.object(scraper, "_render_once", return_value="<html>1</html>") as mocked:
        first = scraper.render("https://example.org/page")
        second = scraper.render("https://example.org/page")

    assert first == "<html>1</html>"
    assert second == "<html>1</html>"
    mocked.assert_called_once()  # second call was served from cache


def test_no_cache_disables_reuse(tmp_path):
    scraper = _scraper(use_cache=False, min_delay=0.0)
    scraper.cache.cache_dir = tmp_path

    with patch.object(scraper, "_render_once", return_value="<html>x</html>") as mocked:
        scraper.render("https://example.org/page")
        scraper.render("https://example.org/page")

    assert mocked.call_count == 2


# --------------------------------------------------------------------------
# RateLimiter wiring
# --------------------------------------------------------------------------

def test_render_calls_rate_limiter_wait(tmp_path):
    scraper = _scraper(use_cache=False, min_delay=5.0)
    scraper.cache.cache_dir = tmp_path

    with patch.object(scraper.limiter, "wait") as mocked_wait, \
         patch.object(scraper, "_render_once", return_value="<html></html>"):
        scraper.render("https://example.org/page")

    mocked_wait.assert_called_once_with("https://example.org/page")


# --------------------------------------------------------------------------
# Retry / backoff
# --------------------------------------------------------------------------

def test_render_retries_transient_failure_then_succeeds(tmp_path):
    scraper = _scraper(use_cache=False, min_delay=0.0, max_retries=2, retry_backoff=0.0)
    scraper.cache.cache_dir = tmp_path

    calls = {"n": 0}

    def flaky(url):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ScrapeError("transient render failure")
        return "<html>ok</html>"

    with patch.object(scraper, "_render_once", side_effect=flaky), \
         patch("fetch_dynamic.time.sleep") as mocked_sleep:
        html = scraper.render("https://example.org/page")

    assert html == "<html>ok</html>"
    assert calls["n"] == 3
    assert mocked_sleep.call_count == 2


def test_render_gives_up_after_max_retries(tmp_path):
    scraper = _scraper(use_cache=False, min_delay=0.0, max_retries=1, retry_backoff=0.0)
    scraper.cache.cache_dir = tmp_path

    with patch.object(scraper, "_render_once", side_effect=ScrapeError("still broken")), \
         patch("fetch_dynamic.time.sleep"):
        with pytest.raises(ScrapeError, match="still broken"):
            scraper.render("https://example.org/page")


def test_safety_gate_failure_is_never_retried(tmp_path):
    """A permanently unsafe/robots-blocked URL must not consume the retry budget."""
    scraper = _scraper(use_cache=False, min_delay=0.0, max_retries=3)
    scraper.config.respect_robots = False  # isolate the scheme gate specifically

    with patch.object(scraper, "_render_once") as mocked:
        with pytest.raises(ScrapeError):
            scraper.render("file:///etc/passwd")

    mocked.assert_not_called()


# --------------------------------------------------------------------------
# CLI surface
# --------------------------------------------------------------------------

def test_cli_has_delay_retries_no_cache_flags():
    parser = _build_parser()
    args = parser.parse_args([
        "https://example.org", "--delay", "2.5", "--retries", "5", "--no-cache",
    ])
    assert args.delay == 2.5
    assert args.retries == 5
    assert args.no_cache is True


def test_cli_defaults_match_polite_http_client_defaults():
    parser = _build_parser()
    args = parser.parse_args(["https://example.org"])
    assert args.delay == 1.0
    assert args.retries == 3
    assert args.no_cache is False
