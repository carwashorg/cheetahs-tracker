"""Team schedules and results, with a chain of sources.

Order (SPEC 3b):
  1. School athletics schedule page (Sidearm nextgen page data, or the schedule table)
  2. The same site's alternate schedule view (grid table, or the other season label)
  3. Keep the last good schedule on file (the build log says so)

Every page must show the right school (see wrong_school). Sidearm "nextgen" sites'
text-only view (/schedule/text/<season>) is not used: in Dec 2026 it served other
schools' schedules (Akron's showed Kansas, Mississippi State and USC Upstate).
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from . import fetch, nuxt
from .rosters import normalize_name
from .util import CENTRAL, num, slugify

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
TZ_WORDS = {"et": "America/New_York", "est": "America/New_York", "edt": "America/New_York",
            "ct": "America/Chicago", "cst": "America/Chicago", "cdt": "America/Chicago",
            "mt": "America/Denver", "mst": "America/Denver", "mdt": "America/Denver",
            "pt": "America/Los_Angeles", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles"}


# --- small parsers --------------------------------------------------------

def parse_time(text: str) -> tuple[time | None, str | None]:
    """'6:00 pm' / '1 p.m.' / '3:00 PM EST' / 'TBA' -> (time, tz name or None)."""
    if not text:
        return None, None
    t = text.lower().replace(".", "")
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b(?:\s*([a-z]{2,3})\b)?", t)
    if not m:
        return None, None
    h, mi = int(m.group(1)) % 12, int(m.group(2) or 0)
    if m.group(3) == "pm":
        h += 12
    return time(h, mi), TZ_WORDS.get(m.group(4) or "")


def parse_day(text: str, season: int) -> date | None:
    """'February 13, 2026 (Friday)', 'Thursday, February 5', 'Fri Feb 6', 'Feb 6 (Fri)', '2/6/2026'."""
    t = text.lower()
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:,?\s*(\d{4}))?", t)
    if not m:
        return None
    month, day = MONTHS[m.group(1)], int(m.group(2))
    year = int(m.group(3)) if m.group(3) else (season if month <= 7 else season - 1)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_result(text: str) -> dict:
    """'W 15-2 (5)', 'L, 3-13', 'W Win 9-1 (5 inn.)', 'Postponed', 'Canceled'."""
    t = (text or "").strip()
    low = t.lower()
    if "postpon" in low:
        return {"status": "postponed"}
    if "cancel" in low:
        return {"status": "canceled"}
    m = re.search(r"\b([WLT])\b[^0-9]*(\d+)\s*-\s*(\d+)(?:\s*\(([^)]*)\))?", t)
    if m:
        note = m.group(4)
        return {"status": "final", "result": m.group(1), "score_us": int(m.group(2)),
                "score_them": int(m.group(3)),
                "note": f"{re.sub(r'[^0-9]', '', note)} inn." if note and re.search(r"\d", note) else None}
    return {}


def dedupe_words(text: str) -> str:
    """'Ole Miss Ole Miss Rebels' -> 'Ole Miss'; 'Mercer (DH) Mercer (DH)' -> 'Mercer (DH)'."""
    words = text.split()
    for k in range(len(words) // 2, 0, -1):
        if words[:k] == words[k:2 * k]:
            return " ".join(words[:k])
    return text


CONF_TAG_RX = re.compile(r"\s*\((SEC|ACC|Big Ten|B1G|Big 12|Big East|Big West|MAC|Ivy|Ivy League)\)\s*$", re.I)


def is_home_site(school: dict, location: str) -> bool:
    """A "vs." game played in the home city, or at a park listed in the school's
    "home_venues" (e.g. a temporary home field), is a home game, not neutral."""
    loc = (location or "").strip().lower()
    if not loc:
        return False
    city = loc.split("/")[0].strip()
    if not city:  # "/ Penn Park": the school left the city blank, i.e. its own park
        return True
    marks = [school.get("home_city", "")] + list(school.get("home_venues", []))
    return any(m and m.lower() in loc for m in marks)


def make_game(school: dict, team_slug: str, *, day: date, t: time | None, tz_name: str | None,
              home_away: str, opponent: str, location: str = "", tournament: str = "",
              tv: str = "", stream_url: str = "", boxscore_url: str = "", conference: bool | None = None,
              start_utc: datetime | None = None, **result) -> dict:
    tz = ZoneInfo(tz_name or school["tz"])
    if start_utc is None and t is not None:
        start_utc = datetime.combine(day, t, tz).astimezone(timezone.utc)
    if "*" in opponent and conference is None:
        conference = True  # schools mark conference games with an asterisk
    opponent = re.sub(r"\*", "", opponent)
    opponent = re.sub(r"^(no\.\s*\d+|#\s*\d+|\(\d+\))\s+", "", opponent.strip(), flags=re.I)  # rankings
    opponent = re.sub(r"^\d{1,2}\s+(?=[A-Z])", "", opponent)  # tournament seeds: "4 LSU"
    opponent = re.sub(r"^free admission\s+", "", opponent, flags=re.I)
    opponent = " ".join(opponent.split())
    m = CONF_TAG_RX.search(opponent)  # WMT sites tag conference games: "Texas (SEC)"
    if m:
        opponent = opponent[:m.start()].strip()
        if conference is None:
            conference = True
    if home_away == "neutral" and is_home_site(school, location):
        home_away = "home"
    game = {
        "date": day.isoformat(),
        "start_utc": start_utc.isoformat().replace("+00:00", "Z") if start_utc else None,
        "local_tz": tz.key,
        "home_away": home_away,
        "opponent": opponent,
        "opponent_slug": slugify(opponent),
        "location": location.strip(),
        "tournament": tournament.strip(),
        "tv": tv.strip(),
        "stream_url": stream_url,
        "boxscore_url": boxscore_url,
        "conference": conference,
        "status": result.get("status") or "scheduled",
        "result": result.get("result"),
        "score_us": result.get("score_us"),
        "score_them": result.get("score_them"),
        "note": result.get("note"),
        "team": team_slug,
    }
    return game


def assign_ids(games: list[dict]) -> list[dict]:
    games.sort(key=lambda g: (g["date"], g["start_utc"] or "9", g["opponent_slug"]))
    count: dict[str, int] = {}
    for g in games:
        base = f'{g["team"]}-{g["date"]}-{g["opponent_slug"]}'
        count[base] = count.get(base, 0) + 1
        g["id"] = f"{base}-{count[base]}"
    return games


def in_season(d: date, season: int) -> bool:
    return date(season, 1, 1) <= d <= date(season, 7, 15)


# --- 1. Sidearm nextgen page data ----------------------------------------

def parse_nextgen(html: str, school: dict, team_slug: str, season: int, base_url: str) -> list[dict] | None:
    data = nuxt.page_data(html)
    if data is None:
        return None
    games, seen = [], set()
    for d in nuxt.walk(data):
        if not ("opponent" in d and "date" in d and ("at_vs" in d or "location_indicator" in d)):
            continue
        if d.get("id") in seen or not isinstance(d.get("opponent"), dict):
            continue
        seen.add(d.get("id"))
        try:
            local = datetime.fromisoformat(str(d["date"])[:19])
        except ValueError:
            continue
        if not in_season(local.date(), season):
            continue
        tbd = bool(d.get("tbd")) or not re.search(r"\d", str(d.get("time") or ""))
        ind = (d.get("location_indicator") or "").upper()
        home_away = {"H": "home", "A": "away", "N": "neutral"}.get(ind, "home" if d.get("at_vs") == "vs" else "away")
        res = d.get("result") if isinstance(d.get("result"), dict) else {}
        result = {}
        if res.get("status") in ("W", "L", "T"):
            post = str(res.get("postscore") or "")
            result = {"status": "final", "result": res["status"],
                      "score_us": int(num(res.get("team_score"), 0)),
                      "score_them": int(num(res.get("opponent_score"), 0)),
                      "note": f"{re.sub(r'[^0-9]', '', post)} inn." if re.search(r"\d", post) else None}
        noplay = str(d.get("noplay_text") or d.get("status") or "")
        if re.search(r"postpon", noplay, re.I):
            result = {"status": "postponed"}
        elif re.search(r"cancel", noplay, re.I):
            result = {"status": "canceled"}
        media = d.get("media") if isinstance(d.get("media"), dict) else {}
        video = media.get("video") if isinstance(media.get("video"), dict) else {}
        tv = media.get("tv") if isinstance(media.get("tv"), str) else ""
        tv = tv or (d.get("promotion") if isinstance(d.get("promotion"), str) else "")
        box = res.get("boxscore") if isinstance(res.get("boxscore"), str) else ""
        if not box and isinstance(res.get("boxscore"), dict):
            box = res["boxscore"].get("url") or ""
        games.append(make_game(
            school, team_slug, day=local.date(), t=None if tbd else local.time(), tz_name=None,
            home_away=home_away, opponent=str(d["opponent"].get("title") or ""),
            location=d.get("location") if isinstance(d.get("location"), str) else "",
            tournament=d.get("tournament") if isinstance(d.get("tournament"), str) else "",
            tv=tv or "", stream_url=video.get("url") if isinstance(video.get("url"), str) else "",
            boxscore_url=urljoin(base_url, box) if box else "",
            conference=bool(d.get("conference")) if d.get("conference") is not None else None, **result))
    return games or None


# --- 2. schedule tables (Sidearm text/print, WMT) -------------------------

_COLS = {"date": "date", "time": "time", "at": "at", "prefix": "at", "opponent": "opponent",
         "teams": "opponent", "location": "location", "tournament": "tournament",
         "result": "result", "results": "result", "time/results": "time_result", "tv": "tv",
         "links": "links", "media": "links"}


def parse_presto(html: str, school: dict, team_slug: str, season: int, base_url: str) -> list[dict] | None:
    """PrestoSports schedule (most junior colleges): one table per month, rows tr.event-row
    with classes home/away/neutral, and "exhibition" for games that don't count."""
    soup = BeautifulSoup(html, "lxml")
    months = soup.select("div.section-event-month")
    if not months:
        return None
    games = []
    for sec in months:
        title = sec.select_one(".month-title")
        mname = (title.get_text(strip=True) if title else "").lower()[:3]
        if mname not in MONTHS:
            continue
        month = MONTHS[mname]
        year = season if month <= 7 else season - 1
        day_num = None
        for tr in sec.select("tr.event-row"):
            cls = tr.get("class", [])
            dtxt = tr.select_one("td.date")
            m = re.search(r"(\d{1,2})", dtxt.get_text(" ", strip=True) if dtxt else "")
            if m:
                day_num = int(m.group(1))
            if not day_num:
                continue
            try:
                day = date(year, month, day_num)
            except ValueError:
                continue
            name = tr.select_one(".team-name")
            opponent = name.get_text(" ", strip=True) if name else ""
            if not opponent:
                continue
            home_away = "home" if "home" in cls else "away" if "away" in cls else "neutral"
            status_td = tr.select_one("td.status")
            status_txt = status_td.get_text(" ", strip=True) if status_td else ""
            result_td = tr.select_one("td.result")
            res = parse_result(result_td.get_text(" ", strip=True) if result_td else "")
            if res.get("score_us") is not None and (  # Presto lists the winner's score first
                    (res["result"] == "L" and res["score_us"] > res["score_them"]) or
                    (res["result"] == "W" and res["score_us"] < res["score_them"])):
                res["score_us"], res["score_them"] = res["score_them"], res["score_us"]
            if not res.get("status") and re.search(r"postpon|cancel", status_txt, re.I):
                res = parse_result(status_txt)
            t_, tz_name = parse_time(status_txt)
            notes_td = tr.select_one("td.notes")
            notes = notes_td.get_text(" ", strip=True) if notes_td else ""
            box = ""
            for a in tr.select("td a[href]"):
                if "boxscore" in a["href"]:
                    box = urljoin(base_url, a["href"])
                    break
            exhibition = "exhibition" in cls or "do not count" in status_txt.lower()
            g = make_game(school, team_slug, day=day, t=t_, tz_name=tz_name, home_away=home_away,
                          opponent=opponent, location="", tournament=notes, boxscore_url=box,
                          conference=True if "conference" in status_txt.lower() else None, **res)
            if exhibition:
                g["exhibition"] = True
                g["note"] = (g.get("note") + "; " if g.get("note") else "") + "Exhibition"
            games.append(g)
    games = [g for g in games if in_season(date.fromisoformat(g["date"]), season)]
    return games or None


def parse_table(html: str, school: dict, team_slug: str, season: int, base_url: str) -> list[dict] | None:
    soup = BeautifulSoup(html, "html.parser")
    games = []
    for t in soup.find_all("table"):
        first = t.find("tr")
        if not first:
            continue
        headers = [c.get_text(" ", strip=True).lower() for c in first.find_all(["th", "td"])]
        cols = [_COLS.get(h) for h in headers]
        if "date" not in cols or "opponent" not in cols:
            continue
        for row in t.find_all("tr")[1:]:
            cells = row.find_all(["td", "th"])
            if len(cells) != len(headers):
                continue
            v = {c: cells[i].get_text(" ", strip=True) for i, c in enumerate(cols) if c}
            day = parse_day(v.get("date", ""), season)
            if not day or not in_season(day, season):
                continue
            opp_text = v.get("opponent", "")
            at = v.get("at", "").lower()
            m = re.match(r"^(?:.*?\s)?(vs\.?|at|@)\s+(.+)$", opp_text, re.I)
            if m and not at:
                at, opp_text = m.group(1).lower(), m.group(2)
            opponent = dedupe_words(re.sub(r"^(vs\.?|at|@)\s+", "", opp_text, flags=re.I))
            opponent = re.sub(r"\s*\((dh|DH)\)", "", opponent).strip()
            location = v.get("location", "")
            if at.startswith("neutral"):
                home_away = "neutral"
            elif at.startswith("home") or at.startswith("vs"):
                home_away = "home"
                if location and school.get("home_city") and school["home_city"].lower() not in location.lower():
                    home_away = "neutral"
            else:
                home_away = "away"
            time_text = v.get("time") or v.get("time_result") or ""
            result_text = v.get("result") or v.get("time_result") or ""
            res = parse_result(result_text)
            t_, tz_name = (None, None) if res.get("status") == "final" and not v.get("time") else parse_time(time_text)
            box = ""
            for a in row.find_all("a", href=True):
                if re.search(r"box", a.get_text(" ", strip=True) + a["href"], re.I) and "pdf" not in a["href"].lower():
                    box = urljoin(base_url, a["href"])
                    break
            games.append(make_game(
                school, team_slug, day=day, t=t_, tz_name=tz_name, home_away=home_away,
                opponent=opponent, location=location, tournament=v.get("tournament", ""),
                tv=v.get("tv", ""), boxscore_url=box,
                conference=True if opp_text.strip().startswith("*") else None, **res))
        if games:
            break
    return games or None


# --- chain -----------------------------------------------------------------

def season_fmt(season: int) -> dict:
    return {"season": season, "season_minus_1": season - 1, "season_span": f"{season - 1}-{str(season)[2:]}"}


def schedule_urls(school: dict, season: int) -> list[tuple[str, str]]:
    main = school["schedule_url"].format(**season_fmt(season))
    urls = [("School athletics schedule page", main)]
    if school.get("schedule_url_alt"):  # e.g. a site that labels seasons "2027" some years, "2026-27" others
        urls.append(("School schedule page (other season label)", school["schedule_url_alt"].format(**season_fmt(season))))
    if school.get("platform") == "sidearm-classic":
        urls.append(("School schedule grid view", main.split("?")[0] + "?grid=true"))
    return urls


def _wrong_season(html: str, games: list[dict], season: int, school: dict | None = None) -> str | None:
    """Schools often show their latest season when the one asked for isn't posted yet.
    Catch that so last year's games are never relabeled as next year's."""
    from .util import today_central
    today = today_central().isoformat()
    if any(g.get("result") and g["date"] > today for g in games or []):
        return "page shows results for future dates, so it is really another season"
    if (school or {}).get("season_label") == "fall":
        return None  # this school names a season by the fall it starts in; dates are checked above
    m = re.search(r"<title>(.*?)</title>", html or "", re.S | re.I)
    years = set(re.findall(r"20\d\d", m.group(1))) if m else set()
    if years and str(season) not in years and f"{season - 1}-{str(season)[2:]}" not in (m.group(1) if m else ""):
        return f"page title names {', '.join(sorted(years))}, not {season}"
    return None


def school_names(school_name: str, school: dict) -> list[str]:
    """Names a school's own pages use in their title, e.g. "University of Akron Athletics"."""
    return [n for n in [school_name, school.get("nickname", "")] + list(school.get("site_names", [])) if n]


def home_mismatch(games: list[dict], school: dict) -> str | None:
    """A schedule whose home games are played somewhere else belongs to another school."""
    homes = [g["location"] for g in games or [] if g.get("home_away") == "home" and (g.get("location") or "").strip()]
    if len(homes) < 3:
        return None  # too few home games with a location to tell (some sites leave it blank)
    ok = sum(1 for loc in homes if is_home_site(school, loc))
    if ok * 2 < len(homes):
        top = max(set(homes), key=homes.count)
        return f"home games are in {top}, not {school.get('home_city')}, so it is another school's schedule"
    return None


def wrong_school(html: str, games: list[dict], school_name: str, school: dict) -> str | None:
    """Refuse a page that is really another school's schedule."""
    m = re.search(r"<title>(.*?)</title>", html or "", re.S | re.I)
    title = " ".join(m.group(1).split()) if m else ""
    if title and not any(n.lower() in title.lower() for n in school_names(school_name, school)):
        return f'page title "{title[:80]}" does not name {school_name}'
    return home_mismatch(games, school)


def team_schedule(school_name: str, school: dict, season: int, log: list[str]) -> dict:
    slug = school["slug"]
    for label, url in schedule_urls(school, season):
        try:
            page = fetch.get(url)
        except fetch.FetchError as exc:
            log.append(f"schedule {school_name} {season}: {label} failed: {exc}")
            continue
        games = parse_nextgen(page.text, school, slug, season, page.url) \
            or parse_presto(page.text, school, slug, season, page.url) \
            or parse_table(page.text, school, slug, season, page.url)
        wrong = (_wrong_season(page.text, games, season, school)
                 or wrong_school(page.text, games, school_name, school)) if games else None
        if games and wrong:
            log.append(f"schedule {school_name} {season}: {label} skipped, {wrong} ({url})")
            continue
        if games:
            log.append(f"schedule {school_name} {season}: using {label} ({url}), {len(games)} games")
            return {"games": assign_ids(games), "source": label, "url": url}
        log.append(f"schedule {school_name} {season}: {label} had no games recognized ({url})")
    return {"error": "all sources failed"}


# --- records -------------------------------------------------------------

def record(games: list[dict]) -> dict:
    final = [g for g in games if g["status"] == "final" and g["result"] in ("W", "L", "T")
             and not g.get("exhibition")]  # junior-college exhibitions don't count

    def wl(gs):
        w = sum(g["result"] == "W" for g in gs)
        l_ = sum(g["result"] == "L" for g in gs)
        t = sum(g["result"] == "T" for g in gs)
        return f"{w}-{l_}" + (f"-{t}" if t else "")

    conf_known = any(g["conference"] is not None for g in games)
    streak = ""
    if final:
        last = final[-1]["result"]
        n = 0
        for g in reversed(final):
            if g["result"] != last:
                break
            n += 1
        streak = f"{last}{n}"
    return {
        "overall": wl(final),
        "conference": wl([g for g in final if g["conference"]]) if conf_known else None,
        "home": wl([g for g in final if g["home_away"] == "home"]),
        "away": wl([g for g in final if g["home_away"] == "away"]),
        "neutral": wl([g for g in final if g["home_away"] == "neutral"]),
        "last10": wl(final[-10:]),
        "last10_results": [g["result"] for g in final[-10:]],  # oldest first
        "streak": streak,
        "games_played": len(final),
        "wins": sum(g["result"] == "W" for g in final),
        "losses": sum(g["result"] == "L" for g in final),
    }


def week_bounds(as_of: date) -> tuple[date, date, date, date]:
    """This week = Monday..Sunday containing as_of; last week = the 7 days before."""
    monday = as_of - timedelta(days=as_of.weekday())
    return monday, monday + timedelta(days=6), monday - timedelta(days=7), monday - timedelta(days=1)


def central_label(g: dict) -> dict:
    """Display strings: Central time plus local time when different."""
    if not g.get("start_utc"):
        return {"ct": "TBA", "local": None}
    utc = datetime.fromisoformat(g["start_utc"].replace("Z", "+00:00"))
    ct = utc.astimezone(CENTRAL)
    local = utc.astimezone(ZoneInfo(g["local_tz"]))
    fmt = lambda d: d.strftime("%-I:%M %p").replace(":00", "").lower().replace("am", "am").replace("pm", "pm")
    out = {"ct": fmt(ct) + " CT", "local": None}
    if local.utcoffset() != ct.utcoffset():
        abbr = {"America/New_York": "ET", "America/Denver": "MT", "America/Los_Angeles": "PT"}.get(g["local_tz"], local.tzname())
        out["local"] = fmt(local) + " " + abbr
    return out
