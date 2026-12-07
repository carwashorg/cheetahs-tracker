"""Polite, cached web fetching.

Every request the tracker makes goes through `get()`. It:
- identifies itself with a clear user-agent,
- waits about 2 seconds between requests to the same website (longer if the
  site's robots.txt asks for a longer "crawl-delay"),
- checks robots.txt and skips pages the site asks robots not to read,
- caches responses on disk so re-runs don't hit sites again,
- never tries to get around a login, paywall or CAPTCHA.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.robotparser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import requests

USER_AGENT = (
    "CheetahsAlumniTracker/0.1 "
    "(personal fan site; +https://github.com/carwashorg/cheetahs-tracker)"
)
DELAY_SECONDS = 2.0
TIMEOUT_SECONDS = 30
CACHE_DIR = Path(os.environ.get("TRACKER_CACHE_DIR", ".cache/http"))
CACHE_TTL_SECONDS = int(os.environ.get("TRACKER_CACHE_TTL", str(6 * 3600)))

# Domains listed here are treated as blocked. Used to test fallbacks on purpose,
# e.g. TRACKER_BLOCK_DOMAINS="gocreighton.com,gopoly.com".
BLOCKED_DOMAINS = {
    d.strip().lower()
    for d in os.environ.get("TRACKER_BLOCK_DOMAINS", "").split(",")
    if d.strip()
}

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en"})
_last_request: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_crawl_delay: dict[str, float] = {}  # domain -> seconds the site asks robots to wait


class FetchError(Exception):
    """A page could not be fetched. The message says why."""


@dataclass
class Page:
    url: str
    status: int
    text: str
    from_cache: bool


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower()


def _wait_turn(domain: str) -> None:
    last = _last_request.get(domain)
    if last is not None:
        wait = max(DELAY_SECONDS, _crawl_delay.get(domain, 0)) - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_request[domain] = time.monotonic()


def _robots_allows(url: str) -> bool:
    parts = urlparse(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        parser = urllib.robotparser.RobotFileParser()
        try:
            _wait_turn(parts.netloc.lower())
            resp = _session.get(base + "/robots.txt", timeout=TIMEOUT_SECONDS)
            if resp.status_code >= 400:
                parser = None  # no robots.txt: everything allowed
            else:
                parser.parse(resp.text.splitlines())
        except requests.RequestException:
            parser = None
        _robots[base] = parser
        if parser is not None:
            try:
                delay = parser.crawl_delay(USER_AGENT)
            except Exception:  # noqa: BLE001 - odd robots.txt; keep the default
                delay = None
            if delay:
                _crawl_delay[parts.netloc.lower()] = min(float(delay), 30.0)
    parser = _robots[base]
    return True if parser is None else parser.can_fetch(USER_AGENT, url)


def _cache_path(url: str) -> Path:
    return CACHE_DIR / (hashlib.sha256(url.encode()).hexdigest() + ".json")


def get(url: str, *, use_cache: bool = True, ttl: int | None = None) -> Page:
    """Fetch a page politely. Raises FetchError with a readable reason."""
    domain = _domain(url)
    if domain in BLOCKED_DOMAINS or domain.removeprefix("www.") in BLOCKED_DOMAINS:
        raise FetchError(f"{domain} is blocked by TRACKER_BLOCK_DOMAINS (test setting)")

    cache_file = _cache_path(url)
    if use_cache and cache_file.exists():
        cached = json.loads(cache_file.read_text())
        if time.time() - cached["fetched_at"] < (ttl if ttl is not None else CACHE_TTL_SECONDS):
            return Page(cached["url"], cached["status"], cached["text"], True)

    if not _robots_allows(url):
        raise FetchError(f"robots.txt on {domain} asks robots not to read {url}")

    resp = None
    for attempt in range(3):  # retry slow or flaky sites, with growing waits
        _wait_turn(domain)
        try:
            resp = _session.get(url, timeout=TIMEOUT_SECONDS * (attempt + 1))
            if resp.headers.get("x-amzn-waf-action") or resp.headers.get("cf-mitigated"):
                # An "are you a robot" check. The tracker never tries to get around these.
                raise FetchError(f"{domain} asked for a robot check, so it was not read "
                                 "(the site keeps its last good copy)")
            if resp.status_code in (405, 503) and attempt < 2:
                # Some sites (e.g. PrestoSports junior-college sites) turn visitors away
                # now and then when busy. Wait a while and ask once or twice more.
                time.sleep(20 * (attempt + 1))
                continue
            break
        except requests.RequestException as exc:
            if attempt == 2:
                raise FetchError(
                    f"could not reach {domain} after 3 tries: {exc.__class__.__name__}"
                ) from exc
            time.sleep(5 * (attempt + 1))

    if resp.status_code in (401, 403, 429):
        raise FetchError(f"{domain} refused the request (HTTP {resp.status_code})")
    if resp.status_code >= 400:
        raise FetchError(f"{url} returned HTTP {resp.status_code}")
    lowered = resp.text[:5000].lower()
    if "captcha" in lowered or "are you a robot" in lowered:
        raise FetchError(f"{domain} showed a robot check; not attempting to bypass it")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(
        json.dumps(
            {"url": resp.url, "status": resp.status_code, "text": resp.text,
             "fetched_at": time.time()}
        )
    )
    return Page(resp.url, resp.status_code, resp.text, False)
