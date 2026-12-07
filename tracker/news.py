"""News mentions of tracked players.

Sources (SPEC 3c), in order:
  1. School athletics news: the softball RSS feed and the softball news page.
  2. Conference news feeds (awards and weekly honors).
  3. National softball outlets: Softball America (On3), D1Softball, Softball on SI
     and ESPN. Each is read through its own feed or site search where it has one,
     otherwise its softball listing page. See NATIONAL below.
Google News RSS search is not used: news.google.com's robots.txt asks robots not
to read it, and the spec says to respect robots.txt. Paywalls, logins and robot
checks are never worked around: for a members-only article the build keeps the
headline and link and writes the summary from what is publicly visible.

An item is kept only if the article names the player AND mentions at least one
of: softball, her school, the team nickname or the conference. National softball
outlets mention "softball" on every page, so for them the second part must be her
school, nickname or conference.
Summaries are written by the build from facts (who, which school, which source);
article text is never copied.
"""

from __future__ import annotations

import html as htmllib
import json
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin, urlparse

from bs4 import BeautifulSoup

from . import fetch
from .rosters import normalize_name

ARTICLE_RX = re.compile(r"/news/(20\d\d)/(\d{{1,2}})/(\d{1,2})/[^/?#]+")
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
    # The article's public topic tags (e.g. D1Softball tags each story with the players
    # and teams in it). They're shown on the page, even when the story is members-only.
    tags = [m["content"] for m in soup.find_all("meta", property="article:tag") if m.get("content")]
    tags += [a.get_text(" ", strip=True) for a in soup.select('a[rel~="tag"], a[href*="/tag/"]')]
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
    text = " ".join(main.get_text(" ", strip=True).split())
    if tags:
        text += " Tags: " + " ; ".join(dict.fromkeys(t for t in tags if t))
    return {"title": htmllib.unescape(title), "text": text, "date": when}


def player_names(player: dict) -> list[str]:
    return [player["name"]] + list(player.get("aliases", []))


def mentions(text: str, player: dict, school_name: str, school: dict, national: bool = False) -> bool:
    norm = " " + normalize_name(text) + " "
    names = {normalize_name(n) for n in player_names(player)}
    if not any(f" {n} " in norm for n in names if n):
        return False
    context = {normalize_name(school_name), normalize_name(school.get("nickname", "")),
               normalize_name(school.get("conference", ""))}
    if not national:
        context.add("softball")
    return any(c and f" {c} " in norm for c in context)


# ---------------------------------------------------------------------------
# National softball outlets (checked after the school and conference feeds).
# Each function returns candidate articles; every one is then read and checked
# with mentions(..., national=True) like any other item.

SOFTBALL_AMERICA = "Softball America"
D1SOFTBALL = "D1Softball"
SOFTBALL_ON_SI = "Softball on SI"
ESPN = "ESPN"
NATIONAL = [SOFTBALL_AMERICA, D1SOFTBALL, SOFTBALL_ON_SI, ESPN]
ON3_ARTICLE_RX = re.compile(r"^/softball/news/[^/]+/?$")


ON3_SOFTBALL_SITE = "401"  # On3's id for Softball America in its sitemap paths


def _softball_america(players, schools, cutoff, backfill, log) -> list[dict]:
    """No feed or search is open to robots, so read the softball listing page every
    week; for the backfill, Softball America's monthly article sitemaps."""
    items, seen = [], set()
    try:
        page = fetch.get("https://www.on3.com/softball/")
        soup = BeautifulSoup(page.text, "html.parser")
        for a in soup.find_all("a", href=True):
            full = urljoin(page.url, a["href"]).split("#")[0].split("?")[0]
            if urlparse(full).netloc.endswith("on3.com") and ON3_ARTICLE_RX.match(urlparse(full).path) \
                    and full not in seen:
                seen.add(full)
                items.append({"title": a.get_text(" ", strip=True), "url": full, "date": None})
    except fetch.FetchError as exc:
        log.append(f"news {SOFTBALL_AMERICA}: listing not read ({exc})")
        return items  # a robot check here means the sitemaps will be refused too
    if backfill:
        try:
            index = BeautifulSoup(fetch.get("https://www.on3.com/sitemap.xml").text, "xml")
        except fetch.FetchError as exc:
            log.append(f"news {SOFTBALL_AMERICA}: sitemap not read ({exc})")
            return items
        rx = re.compile(rf"/sitemap-articles/{ON3_SOFTBALL_SITE}/(20\d\d)/(\d{{1,2}})/\d+\.xml$")
        for loc in index.find_all("loc"):
            m = rx.search(loc.get_text(strip=True))
            if not m or (int(m.group(1)), int(m.group(2))) < (cutoff.year, cutoff.month):
                continue
            try:
                sm = BeautifulSoup(fetch.get(loc.get_text(strip=True)).text, "xml")
            except fetch.FetchError as exc:
                log.append(f"news {SOFTBALL_AMERICA}: monthly sitemap not read ({exc})")
                continue
            for u in sm.find_all("url"):
                l, mod = u.find("loc"), u.find("lastmod")
                if l and l.get_text(strip=True) not in seen:
                    seen.add(l.get_text(strip=True))
                    items.append({"title": "", "url": l.get_text(strip=True),
                                  "date": _parse_date(mod.get_text(strip=True)) if mod else None})
    return items


def _d1softball(players, schools, cutoff, backfill, log) -> list[dict]:
    """D1Softball runs WordPress. Every week: its main feed plus the feed of stories
    tagged with each player's name. For the backfill, also its public site search,
    which matches exact phrases: her name together with her school or nickname, so a
    hit already passes the name rule even when the story itself is for members only.
    The site asks robots to wait 10 seconds between pages, so searches are kept few."""
    try:
        items = rss_items("https://d1softball.com/feed/")
    except fetch.FetchError as exc:
        log.append(f"news {D1SOFTBALL}: feed not read ({exc})")
        return []
    after = cutoff.strftime("%Y-%m-%dT%H:%M:%S")
    for p in players:
        school = schools.get(p["school"], {})
        for name in player_names(p):
            # Stories tagged with her name. No tag yet just means nothing to read.
            tag = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            try:
                items += rss_items(f"https://d1softball.com/tag/{tag}/feed/")
            except fetch.FetchError:
                pass
            if not backfill:
                continue
            for ctx in {p["school"], school.get("nickname", "")} - {""}:
                q = quote(f'"{name}" "{ctx}"')
                url = (f"https://d1softball.com/wp-json/wp/v2/posts?search={q}&after={after}"
                       f"&per_page=50&_fields=date_gmt,link,title")
                try:
                    rows = json.loads(fetch.get(url).text)
                except (fetch.FetchError, ValueError) as exc:
                    log.append(f"news {D1SOFTBALL}: search failed for {name} ({exc})")
                    continue
                for r in rows if isinstance(rows, list) else []:
                    items.append({"title": htmllib.unescape(r["title"]["rendered"]), "url": r["link"],
                                  "date": _parse_date(r["date_gmt"] + "+00:00"),
                                  "site_search": p["slug"]})
    return items


def _softball_on_si(players, schools, cutoff, backfill, log) -> list[dict]:
    """The softball RSS feed every week; for the backfill, the quarterly article sitemaps."""
    items = [{**i, "url": i["url"].split("?")[0]} for i in rss_items("https://www.si.com/onsi/softball/feed")]
    if backfill:
        q, y = (cutoff.month - 1) // 3 + 1, cutoff.year
        now = datetime.now(timezone.utc)
        while (y, q) <= (now.year, (now.month - 1) // 3 + 1):
            url = f"https://www.si.com/onsi/softball/articles-sitemap.xml?quarter_year=q{q}y{y}"
            try:
                soup = BeautifulSoup(fetch.get(url).text, "xml")
                for u in soup.find_all("url"):
                    loc = u.find("loc")
                    mod = u.find("lastmod")
                    if loc:
                        items.append({"title": "", "url": loc.get_text(strip=True),
                                      "date": _parse_date(mod.get_text(strip=True)) if mod else None})
            except fetch.FetchError as exc:
                log.append(f"news {SOFTBALL_ON_SI}: sitemap not read ({exc})")
            q, y = (1, y + 1) if q == 4 else (q + 1, y)
    return items


def _espn(players, schools, cutoff, backfill, log) -> list[dict]:  # noqa: ARG001
    """ESPN's college softball news list, plus the search behind espn.com's search box
    for each player's name. ESPN's own /college-softball/ page currently returns
    "not found", so the news list is read from the service that feeds ESPN's pages."""
    items = []
    try:
        data = json.loads(fetch.get(
            "https://site.api.espn.com/apis/site/v2/sports/baseball/college-softball/news?limit=50").text)
        for a in data.get("articles", []):
            href = (a.get("links", {}).get("web", {}) or {}).get("href")
            if href:
                items.append({"title": a.get("headline", ""), "url": href, "date": _parse_date(a.get("published"))})
    except (fetch.FetchError, ValueError) as exc:
        log.append(f"news {ESPN}: news list not read ({exc})")
    for p in players:
        for name in player_names(p):
            url = f"https://site.web.api.espn.com/apis/search/v2?query={quote(chr(34) + name + chr(34))}&limit=25"
            try:
                data = json.loads(fetch.get(url).text)
            except (fetch.FetchError, ValueError) as exc:
                log.append(f"news {ESPN}: search failed for {name} ({exc})")
                continue
            for group in data.get("results", []):
                if group.get("type") != "article":
                    continue
                for c in group.get("contents", []):
                    href = (c.get("link") or {}).get("web")
                    title = c.get("displayName", "")
                    # The search is fuzzy (it ignores quotes and matches last names alone),
                    # so only read written stories whose listing has her full name.
                    blurb = (title + " " + str(c.get("description", ""))).lower()
                    if href and "/video/" not in href and name.lower() in blurb:
                        items.append({"title": title, "url": href, "date": _parse_date(c.get("date"))})
    return items


NATIONAL_FETCHERS = {
    SOFTBALL_AMERICA: _softball_america,
    D1SOFTBALL: _d1softball,
    SOFTBALL_ON_SI: _softball_on_si,
    ESPN: _espn,
}


def summarize(names: list[str], school_names: list[str], source: str, title: str,
              members_only: bool = False) -> str:
    who = " and ".join(names)
    kind = "honor" if HONOR_RX.search(title) else "story"
    schools = " and ".join(sorted(set(school_names)))
    tail = " Members-only article; the headline and link are shown." if members_only else ""
    return f"{source} {kind} that mentions {who} ({schools}).{tail}"


def _near_dup(a: str, b: str) -> bool:
    return SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio() > 0.9


def collect(players: list[dict], schools: dict, log: list[str], max_age_days: int,
            per_source_limit: int = 30, backfill_since: datetime | None = None,
            only_sources: set[str] | None = None) -> list[dict]:
    """Find news items. backfill_since: one-time deep search back to that date
    (no per-source limit, archive pages and sitemaps too). only_sources limits a run
    to "school" (school + conference feeds) and/or named national outlets."""
    now = datetime.now(timezone.utc)
    cutoff = backfill_since or (now - timedelta(days=max_age_days))
    limit = None if backfill_since else per_source_limit
    by_school: dict[str, list[dict]] = {}
    for p in players:
        by_school.setdefault(p["school"], []).append(p)

    def wanted(name):
        return only_sources is None or name in only_sources

    candidates: dict[str, dict] = {}  # url -> {title, date, source, school}
    counts: dict[str, int] = {}

    def add(items, source, school_name, national=False):
        items = sorted(items, key=lambda i: i["date"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        for it in items[:limit]:
            if it["date"] and it["date"] < cutoff:
                continue
            c = candidates.setdefault(it["url"], {**it, "source": source, "school": school_name,
                                                  "national": national})
            if it.get("site_search"):
                c.setdefault("site_search_hits", set()).add(it["site_search"])

    conferences_done = set()
    for school_name, plist in by_school.items() if wanted("school") else []:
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

    for source in NATIONAL:
        if not wanted(source):
            continue
        try:
            found = NATIONAL_FETCHERS[source](players, schools, cutoff, bool(backfill_since), log)
        except fetch.FetchError as exc:
            log.append(f"news {source}: not read ({exc})")
            continue
        before = len(candidates)
        add(found, source, None, national=True)
        log.append(f"news {source}: {len(found)} listings, {len(candidates) - before} new to check")

    out = []
    for url, c in candidates.items():
        try:
            art = article(url)
        except fetch.FetchError as exc:
            log.append(f"news: article skipped ({exc})")
            continue
        text = art["text"] + " " + (c["title"] or "")
        hit = [p for p in players if mentions(text, p, p["school"], schools.get(p["school"], {}),
                                               national=c["national"])]
        members_only = False
        if c.get("site_search_hits"):
            # The site's own search matched her name and school in the full article,
            # but the public page may only show a teaser (members-only story).
            extra = [p for p in players if p["slug"] in c["site_search_hits"] and p not in hit]
            members_only = bool(extra)
            hit += extra
        if not hit:
            continue
        counts[c["source"]] = counts.get(c["source"], 0) + 1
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
            "summary": summarize([p["name"] for p in hit], [p["school"] for p in hit], c["source"], title,
                                 members_only),
            "honor": bool(HONOR_RX.search(title or "")),
        })
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    deduped = []
    for item in out:
        if any(item["url"] == d["url"] or _near_dup(item["title"], d["title"]) for d in deduped):
            continue
        deduped.append(item)
    log.append(f"news: {len(candidates)} articles checked, {len(deduped)} mention tracked players "
               f"({', '.join(f'{k}: {v}' for k, v in counts.items()) or 'none'})")
    return deduped
