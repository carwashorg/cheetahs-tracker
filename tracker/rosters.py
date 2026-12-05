"""Find tracked players on their schools' official roster pages.

Works with Sidearm Sports sites (most schools) and other common athletics
site layouts by looking for player links on the roster page, then reading the
player's bio page for position, class year, jersey number and headshot.
"""

from __future__ import annotations

import base64
import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup, Tag

from . import fetch


def normalize_name(name: str) -> str:
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z ]", " ", name.lower())
    return " ".join(name.split())


@dataclass
class RosterEntry:
    name: str
    url: str
    row_text: str = ""


@dataclass
class RosterResult:
    roster_url: str
    season_label: str | None = None
    entries: list[RosterEntry] = field(default_factory=list)
    error: str | None = None


_ROSTER_LINK = re.compile(r"/roster/(?!season|\d{4}/?$)[^?#]+", re.I)


def _season_label(soup: BeautifulSoup) -> str | None:
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for text in (title, soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else ""):
        m = re.search(r"\b(20\d\d(?:[-–]\d\d)?)\b", text)
        if m:
            return m.group(1)
    return None


def _row_text(a: Tag) -> str:
    """Text of the roster row or card that holds this player link."""
    node = a
    for _ in range(6):
        if node.parent is None:
            break
        node = node.parent
        if node.name in ("tr", "li") or (
            node.name == "div" and len(node.get_text(" ", strip=True)) > 40
        ):
            break
    return " ".join(node.get_text(" ", strip=True).split())[:300]


def _name_from_url(url: str) -> str | None:
    """'/roster/chiqui-vazquez/9140' -> 'Chiqui Vazquez'."""
    m = re.search(r"/roster/(?:player/)?([a-z'-]+)(?:/\d+)?/?$", url.split("?")[0], re.I)
    if not m:
        return None
    words = [w for w in m.group(1).split("-") if w]
    return " ".join(w.capitalize() for w in words) if 2 <= len(words) <= 4 else None


def read_roster(roster_url: str) -> RosterResult:
    result = RosterResult(roster_url=roster_url)
    try:
        page = fetch.get(roster_url)
    except fetch.FetchError as exc:
        result.error = str(exc)
        return result

    soup = BeautifulSoup(page.text, "html.parser")
    result.season_label = _season_label(soup)
    seen: dict[str, RosterEntry] = {}

    # 1. Structured data (JSON-LD Person entries), when the site provides it.
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        stack = list(items)
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if item.get("@type") == "Person" and item.get("name") and item.get("url"):
                    url = urljoin(page.url, item["url"])
                    seen.setdefault(url, RosterEntry(item["name"], url))
                stack.extend(v for v in item.values() if isinstance(v, (dict, list)))
            elif isinstance(item, list):
                stack.extend(item)

    # 2. Player links on the page.
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not _ROSTER_LINK.search(href) or "/coaches/" in href or "/staff/" in href:
            continue
        label = (
            a.get_text(" ", strip=True) or a.get("aria-label", "") or a.get("title", "")
        )
        label = re.sub(r"^(view )?(full )?bio( for)?\s*", "", label, flags=re.I)
        label = re.sub(r"\s*-\s*view (full )?(profile|bio)$", "", label, flags=re.I).strip()
        url = urljoin(page.url, href)
        looks_like_name = (
            2 <= len(normalize_name(label).split()) <= 4
            and not re.search(r"\d|jersey|number|profile|bio\b", label, re.I)
        )
        if not looks_like_name:
            label = _name_from_url(url) or ""
            if not label:
                continue
        if url not in seen:
            seen[url] = RosterEntry(label, url, _row_text(a))
        else:
            if looks_like_name and seen[url].name == _name_from_url(url):
                seen[url].name = label  # prefer the name as the page writes it
            if not seen[url].row_text:
                seen[url].row_text = _row_text(a)

    result.entries = list(seen.values())
    if not result.entries:
        result.error = "roster page loaded but no player links were recognized"
    return result


@dataclass
class Match:
    status: str  # "found", "possible", "not_found", "error"
    entry: RosterEntry | None = None
    candidates: list[RosterEntry] = field(default_factory=list)


def match_player(names: list[str], roster: RosterResult) -> Match:
    if roster.error and not roster.entries:
        return Match("error")
    wanted = {normalize_name(n) for n in names}

    def forms(entry: RosterEntry) -> set[str]:
        n = normalize_name(entry.name)
        out = {n}
        if "," in entry.name:  # "Choi, Karina"
            last, _, first = entry.name.partition(",")
            out.add(normalize_name(f"{first} {last}"))
        slug = _name_from_url(entry.url)
        if slug:
            out.add(normalize_name(slug))
        words = n.split()
        if len(words) == 2:
            out.add(f"{words[1]} {words[0]}")
        return out

    for entry in roster.entries:
        if forms(entry) & wanted:
            return Match("found", entry)

    candidates = []
    for entry in roster.entries:
        got = normalize_name(entry.name).split()
        for want in wanted:
            w = want.split()
            same_last = bool(got and w and w[-1] in got) or (
                bool(w) and w[-1] in normalize_name(entry.url.rsplit("/roster/", 1)[-1])
            )
            close = difflib.SequenceMatcher(None, " ".join(got), want).ratio() >= 0.8
            if same_last or close:
                candidates.append(entry)
                break
    return Match("possible" if candidates else "not_found", candidates=candidates)


# --- bio page ------------------------------------------------------------

_LABELS = {
    "position": ["position", "pos", "pos."],
    "class_year": ["class", "academic year", "year", "cl", "cl."],
    "jersey": ["jersey number", "jersey", "number", "no", "no."],
    "hometown": ["hometown"],
    "high_school": ["high school", "previous school", "last school"],
}


def _labeled_values(soup: BeautifulSoup) -> dict[str, str]:
    found: dict[str, str] = {}
    lookup = {lab: key for key, labs in _LABELS.items() for lab in labs}
    for el in soup.find_all(["dt", "th", "span", "small", "div", "strong", "b", "li", "p"]):
        own = el.get_text(" ", strip=True)
        if not own or len(own) > 60:
            continue
        label, _, rest = own.partition(":")
        key = lookup.get(label.strip().lower())
        if not key or key in found:
            continue
        value = rest.strip()
        if not value:
            sib = el.find_next_sibling()
            value = sib.get_text(" ", strip=True) if sib else ""
        if value and len(value) < 80:
            found[key] = value
    return found


def _headshot(soup: BeautifulSoup, page_url: str, names: list[str]) -> str | None:
    """Pick the most likely roster headshot for this player on her bio page."""
    name_sets = [normalize_name(n).split() for n in names]

    def decoded(url: str) -> str:
        """Image proxies often hide the real file name in base64."""
        out = unquote(unquote(url))
        for part in re.findall(r"[A-Za-z0-9_-]{24,}", url):
            try:
                out += " " + base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode("utf-8", "ignore")
            except ValueError:
                pass
        return out

    def score(url: str, alt: str = "") -> int:
        text = normalize_name(decoded(url))
        alt_n = normalize_name(alt)
        pts = 0
        for words in name_sets:
            if words and words[-1] in text:
                pts = max(pts, 3 if words[0] in text else 1)
        if alt_n and any(w and w[-1] in alt_n for w in name_sets):
            pts += 2 if any(w and w[0] in alt_n and w[-1] in alt_n for w in name_sets) else 1
        if re.search(r"crop|headshot|roster", url, re.I):
            pts += 1
        return pts

    candidates: list[tuple[int, str]] = []
    og = soup.find("meta", property="og:image")
    if og and og.get("content") and score(og["content"]) >= 3:
        candidates.append((score(og["content"]), og["content"]))
    for img in soup.find_all("img"):
        alt = img.get("alt", "")
        urls = []
        for attr in ("url", "data-src", "data-lazy-src", "src", "data-srcset", "srcset"):
            val = (img.get(attr) or "").strip()
            if val and not val.startswith("data:"):
                urls.append(val.split(",")[0].split()[0])
        if img.parent is not None and img.parent.name == "picture":
            for source in img.parent.find_all("source"):
                val = (source.get("srcset") or source.get("data-srcset") or "").strip()
                if val and not val.startswith("data:"):
                    urls.append(val.split(",")[0].split()[0])
        for u in urls:
            sc = score(u, alt)
            if sc >= 2:
                candidates.append((sc, u))
    if not candidates:
        return None
    best = max(candidates, key=lambda c: c[0])[1]
    return urljoin(page_url, best)


def read_bio(url: str, names: list[str], row_text: str = "") -> dict:
    info: dict = {"bio_url": url}
    try:
        page = fetch.get(url)
    except fetch.FetchError as exc:
        info["bio_error"] = str(exc)
        return info
    soup = BeautifulSoup(page.text, "html.parser")
    info.update(_labeled_values(soup))
    if "jersey" not in info:
        for el in soup.find_all(class_=re.compile(r"jersey|number", re.I)):
            text = re.sub(r"jersey\s*(number|no\.?)?", "", el.get_text(" ", strip=True), flags=re.I)
            m = re.fullmatch(r"#?\s*(\d{1,2})", text.strip())
            if m:
                info["jersey"] = m.group(1)
                break
    if "jersey" not in info:
        m = re.search(r"#\s?(\d{1,2})\b", row_text) or re.search(
            r"^\s*(\d{1,2})\b", row_text
        )
        if m:
            info["jersey"] = m.group(1)
    if "position" not in info:
        m = re.search(r"\b(RHP|LHP|P|C|1B|2B|3B|SS|INF|IF|OF|UTL|UT|DP)(?:\s*/\s*[A-Z0-9]{1,3})*\b", row_text)
        if m:
            info["position"] = m.group(0)
    if "jersey" in info:
        info["jersey"] = info["jersey"].lstrip("#").strip()
    info["headshot_url"] = _headshot(soup, page.url, names)
    return info


def debug_bio(url: str, names: list[str]) -> str:
    """Short description of a bio page's structure, for fixing the parser."""
    try:
        page = fetch.get(url)
    except fetch.FetchError as exc:
        return f"error: {exc}"
    soup = BeautifulSoup(page.text, "html.parser")
    lines = []
    for el in soup.find_all(string=re.compile(r"^\s*(Position|Class|Academic Year|Year|Jersey|Number|Hometown|Pos\.?|Cl\.?|No\.?)\s*:?\s*$", re.I)):
        parent = el.parent.parent if el.parent is not None else None
        if parent is not None:
            lines.append("LABEL: " + re.sub(r"\s+", " ", str(parent))[:400])
    for img in soup.find_all("img")[:40]:
        if any(n.split()[-1].lower() in (img.get("alt") or "").lower() for n in names):
            lines.append("IMG: " + re.sub(r"\s+", " ", str(img.parent))[:2500])
    for el in soup.find_all(class_=re.compile(r"jersey|number", re.I))[:5]:
        lines.append("NUM: " + re.sub(r"\s+", " ", str(el))[:300])
    og = soup.find("meta", property="og:image")
    lines.append(f"OG: {og.get('content') if og else None}")
    return "\n".join(lines[:80])
