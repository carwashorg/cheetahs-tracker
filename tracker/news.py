"""News mentions of tracked players.

Sources (SPEC 3c), in order:
  1. School athletics news: the softball RSS feed and the softball news page.
  2. Conference news feeds (awards and weekly honors).
Google News RSS search is not used: news.google.com's robots.txt asks robots not
to read it, and the spec says to respect robots.txt. Paywalled and login sites
are never read.

An item is kept only if the article text names the player AND mentions at least
one of: softball, her school, the team nickname or the conference.
Summaries are written by the build from facts (who, which school, which source);
article text is never copied.
"""

from __future__ import annotations

import html as htmllib
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import fetch
from .rosters import normalize_name

ARTICLE_RX = re.compile(r"/news/(20\d\d)/(\d{1,2})/(\d{1,2})/[^/?#]+")
# PrestoSports (junior colleges): /sports/sball/2025-26/releases/20250602nof4qp
PRESTO_RX = re.compile(r"/sports/sball/20\d\d-\d\d/releases/(20\d\d)(\d\d)(\d\d)[a-z0-9]+$")
CONF_RSS = {
    "Big West": "https://bigwest.org/rss.aspx?path=softball",
    "MAC": "https://getsomemaction.com/rss.aspx?path=softball",
    "Big East": "https://www.bigeast.com/rss.aspx?path=softball",
    "Ivy League": "https://ivyleague.com/rss.aspx?path=softball",
    "ACC": "https://theacc.com/rss.aspx?path=softball",
    "Big Ten": "https://bigten.org/rss.aspx?path=softball",
    "MVC": "https://mvc-sports.com/rss.aspx?path=softball",
}
HONOR_RX = re.compile(
    r"player of the (week|year)|pitcher of the (week|year)|freshman of the (week|year)|"
    r"rookie of the (week|year)|all-american|all-conference|all-region|all-tournament|"
    r"no-hitter|no hitter|perfect game|walk-off|walkoff|grand slam|record|named .* team|honor",
    re.I)


def _parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        d = parsedate_to_datetime(text)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass
    try:
        d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def rss_items(url: str) -> list[dict]:
    page = fetch.get(url)
    soup = BeautifulSoup(page.text, "xml")
    items = []
    for it in soup.find_all("item"):
        title = htmllib.unescape(it.title.get_text(strip=True)) if it.title else ""
        link = it.link.get_text(strip=True) if it.link else ""
        when = _parse_date(it.pubDate.get_text(strip=True) if it.pubDate else None)
        if title and link:
            items.append({"title": title, "url": link, "date": when})
    return items


def listing_items(url: str) -> list[dict]:
    """Article links on a school's softball news page (URLs carry the date)."""
    page = fetch.get(url)
    soup = BeautifulSoup(page.text, "html.parser")
    items, seen = [], set()
    for a in soup.find_all("a", href=True):
        full = urljoin(page.url, a["href"]).split("#")[0]
        path = urlparse(full).path
        m = ARTICLE_RX.search(path) or PRESTO_RX.search(path)
        if not m or full in seen:
            continue
        seen.add(full)
        title = a.get_text(" ", strip=True) or a.get("aria-label", "")
        try:
            when = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, tzinfo=timezone.utc)
        except ValueError:
            when = None
        items.append({"title": title, "url": full, "date": when})
    return items


def article(url: str) -> dict:
    page = fetch.get(url, ttl=30 * 86400)  # articles rarely change
    soup = BeautifulSoup(page.text, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "noscript"]):
        tag.decompose()
    title = ""
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"]
    elif soup.find("h1"):
        title = soup.find("h1").get_text(" ", strip=True)
    when = None
    for prop in ("article:published_time", "og:updated_time"):
        m = soup.find("meta", property=prop)
        if m and m.get("content"):
            when = _parse_date(m["content"])
            break
    main = soup.find("article") or soup.find("main") or soup.body or soup
    return {"title": htmllib.unescape(title), "text": " ".join(main.get_text(" ", strip=True).split()), "date": when}


def mentions(text: str, player: dict, school_name: str, school: dict) -> bool:
    norm = " " + normalize_name(text) + " "
    names = {normalize_name(player["name"])} | {normalize_name(a) for a in player.get("aliases", [])}
    if not any(f" {n} " in norm for n in names if n):
        return False
    context = {"softball", normalize_name(school_name), normalize_name(school.get("nickname", "")),
               normalize_name(school.get("conference", ""))}
    return any(c and f" {c} " in norm for c in context)


def summarize(player_names: list[str], school_names: list[str], source: str, title: str) -> str:
    who = " and ".join(player_names)
    kind = "honor" if HONOR_RX.search(title) else "story"
    schools = " and ".join(sorted(set(school_names)))
    return f"{source} {kind} that mentions {who} ({schools})."


def _near_dup(a: str, b: str) -> bool:
    return SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio() > 0.9


def collect(players: list[dict], schools: dict, log: list[str], max_age_days: int,
            per_source_limit: int = 30) -> list[dict]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max_age_days)
    by_school: dict[str, list[dict]] = {}
    for p in players:
        by_school.setdefault(p["school"], []).append(p)

    candidates: dict[str, dict] = {}  # url -> {title, date, source, school}

    def add(items, source, school_name):
        items = sorted(items, key=lambda i: i["date"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        for it in items[:per_source_limit]:
            if it["date"] and it["date"] < cutoff:
                continue
            candidates.setdefault(it["url"], {**it, "source": source, "school": school_name})

    conferences_done = set()
    for school_name, plist in by_school.items():
        school = schools.get(school_name, {})
        label = f"{school_name} Athletics"
        for url in school.get("rss", []):
            try:
                add(rss_items(url), label, school_name)
                log.append(f"news {school_name}: read RSS {url}")
            except fetch.FetchError as exc:
                log.append(f"news {school_name}: RSS failed: {exc}")
        for url in school.get("news_pages", []):
            try:
                add(listing_items(url), label, school_name)
                log.append(f"news {school_name}: read news page {url}")
            except fetch.FetchError as exc:
                log.append(f"news {school_name}: news page failed: {exc}")
        conf = school.get("conference")
        if conf in CONF_RSS and conf not in conferences_done:
            conferences_done.add(conf)
            try:
                add(rss_items(CONF_RSS[conf]), conf, None)
                log.append(f"news {conf}: read conference RSS")
            except fetch.FetchError as exc:
                log.append(f"news {conf}: conference RSS failed: {exc}")

    out = []
    for url, c in candidates.items():
        try:
            art = article(url)
        except fetch.FetchError as exc:
            log.append(f"news: article skipped ({exc})")
            continue
        hit = [p for p in players if mentions(art["text"] + " " + (c["title"] or ""), p, p["school"],
                                               schools.get(p["school"], {}))]
        if not hit:
            continue
        title = c["title"] if len(c["title"] or "") > 15 else (art["title"] or c["title"])
        when = c["date"] or art["date"]
        if when and when < cutoff:
            continue
        out.append({
            "title": title.strip(),
            "url": url,
            "source": c["source"],
            "date": when.isoformat() if when else None,
            "players": [p["slug"] for p in hit],
            "summary": summarize([p["name"] for p in hit], [p["school"] for p in hit], c["source"], title),
            "honor": bool(HONOR_RX.search(title or "")),
        })
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    deduped = []
    for item in out:
        if any(item["url"] == d["url"] or _near_dup(item["title"], d["title"]) for d in deduped):
            continue
        deduped.append(item)
    log.append(f"news: {len(candidates)} articles checked, {len(deduped)} mention tracked players")
    return deduped
