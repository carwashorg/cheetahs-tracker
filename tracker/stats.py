"""Season-to-date player stats, with a chain of sources.

Order (SPEC 3a):
  1. School athletics site (Sidearm "nextgen" page data, or stats tables)
  2. Conference website team stats page (Sidearm conference sites)
  3. NCAA stats: stats.ncaa.org refuses automated requests (HTTP 403), so it is
     not used; the build log says so.
  4. Fan site: collegesoftball.app (DiamondIQ), Division I only. It republishes
     each school's official stats sheet, one page per player. Used only when the
     school and conference sites both fail (South Carolina, for one).
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import fetch, nuxt

from .rosters import normalize_name
from .util import ip_to_outs, name_forms, num, outs_to_ip, player_names, split_pair

HIT_FIELDS = ["G", "GS", "AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "HBP", "SO", "SB",
              "SF", "SH", "BA", "OBP", "SLG", "PA"]
PITCH_FIELDS = ["APP", "GS", "IP", "W", "L", "SV", "H", "ER", "BB", "SO", "ERA", "WHIP"]


# --- shaping --------------------------------------------------------------

def finish_hitting(h: dict) -> dict | None:
    for k in ("AB", "H", "BB", "HBP", "SF", "SH", "2B", "3B", "HR"):
        h[k] = h.get(k) or 0
    if not h.get("AB") and not h.get("BB") and not h.get("HBP"):
        return None
    pa = h["AB"] + h["BB"] + h["HBP"] + h["SF"] + h["SH"]
    h["PA"] = h.get("PA") or pa
    if h.get("BA") is None:
        h["BA"] = h["H"] / h["AB"] if h["AB"] else 0.0
    if h.get("OBP") is None:
        den = h["AB"] + h["BB"] + h["HBP"] + h["SF"]
        h["OBP"] = (h["H"] + h["BB"] + h["HBP"]) / den if den else 0.0
    if h.get("SLG") is None:
        tb = h["H"] + h["2B"] + 2 * h["3B"] + 3 * h["HR"]
        h["SLG"] = tb / h["AB"] if h["AB"] else 0.0
    return {k: h.get(k) for k in HIT_FIELDS}


def finish_pitching(p: dict) -> dict | None:
    outs = ip_to_outs(p.get("IP"))
    if not outs and not p.get("APP"):
        return None
    p["outs"] = outs
    p["IP"] = outs_to_ip(outs)
    innings = outs / 3
    for k in ("H", "ER", "BB", "SO", "W", "L", "SV"):
        p[k] = p.get(k) or 0
    if p.get("ERA") is None:
        p["ERA"] = p["ER"] * 7 / innings if innings else None  # softball: 7 innings
    if p.get("WHIP") is None:
        p["WHIP"] = (p["H"] + p["BB"]) / innings if innings else None
    out = {k: p.get(k) for k in PITCH_FIELDS}
    out["outs"] = outs
    return out


# --- 1a. Sidearm nextgen page data ---------------------------------------

def _nextgen_lists(data) -> tuple[list, list] | None:
    for d in nuxt.walk(data):
        overall = d.get("overallIndividualStats")
        if isinstance(overall, dict):
            for key, block in overall.items():
                if "conference" in key.lower() or not isinstance(block, dict):
                    continue
                hit, pitch = block.get("individualHittingStats"), block.get("individualPitchingStats")
                if isinstance(hit, list) or isinstance(pitch, list):
                    return hit or [], pitch or []
    return None


def _nextgen_entry_name(e: dict) -> str:
    return str(e.get("playerName") or e.get("nameFromStats") or "")


def parse_nextgen(html: str) -> list[dict] | None:
    data = nuxt.page_data(html)
    if data is None:
        return None
    lists = _nextgen_lists(data)
    if lists is None:
        return None
    hit_list, pitch_list = lists
    players: dict[str, dict] = {}

    def entry(e):
        name = _nextgen_entry_name(e)
        # A bare number is a jersey: a past player the site no longer has on its
        # roster. Kept so tracker.illinois can name her from that season's roster.
        if (not re.search(r"[A-Za-z]", name) and not re.fullmatch(r"\d{1,2}", name)) \
                or e.get("isAFooterStat") or name.lower() in ("totals", "opponents", "team", "tm"):
            return None
        key = e.get("playerUrl") or name
        return players.setdefault(key, {"name": name, "url": e.get("playerUrl"),
                                         "hitting": None, "pitching": None, "nextgen": True})

    for e in hit_list:
        if not isinstance(e, dict) or (rec := entry(e)) is None:
            continue
        sb, _ = split_pair(e.get("stolenBases"))
        rec["hitting"] = finish_hitting({
            "G": num(e.get("gamesPlayed")), "GS": num(e.get("gamesStarted")),
            "AB": num(e.get("atBats"), 0), "R": num(e.get("runs"), 0), "H": num(e.get("hits"), 0),
            "2B": num(e.get("doubles"), 0), "3B": num(e.get("triples"), 0),
            "HR": num(e.get("homeRuns"), 0), "RBI": num(e.get("runsBattedIn"), 0),
            "BB": num(e.get("walks"), 0), "HBP": num(e.get("hitByPitch"), 0),
            "SO": num(e.get("strikeouts"), 0), "SB": sb or 0,
            "SF": num(e.get("sacrificeFlies"), 0), "SH": num(e.get("sacrificeHits"), 0),
            "BA": num(e.get("battingAverage")), "OBP": num(e.get("onBasePercentage")),
            "SLG": num(e.get("sluggingPercentage")), "PA": num(e.get("totalPlateAppearances")),
        })
    for e in pitch_list:
        if not isinstance(e, dict) or (rec := entry(e)) is None:
            continue
        rec["pitching"] = finish_pitching({
            "APP": num(e.get("appearances")), "GS": num(e.get("gamesStarted")),
            "IP": e.get("inningsPitched"), "W": num(e.get("wins"), 0), "L": num(e.get("losses"), 0),
            "SV": num(e.get("saves"), 0), "H": num(e.get("hitsAllowed"), 0),
            "ER": num(e.get("earnedRunsAllowed"), 0), "BB": num(e.get("walksAllowed"), 0),
            "SO": num(e.get("strikeouts"), 0), "ERA": num(e.get("earnedRunAverage")),
            "WHIP": num(e.get("whip")),
        })
    return list(players.values())


# --- 1b / 2. stats tables (Sidearm classic, conference sites) -------------

_HIT_COLS = {"gp-gs": "G-GS", "gp": "G", "g": "G", "avg": "BA", "ab": "AB", "r": "R", "h": "H",
             "2b": "2B", "3b": "3B", "hr": "HR", "rbi": "RBI", "bb": "BB", "hbp": "HBP",
             "so": "SO", "k": "SO", "sb-att": "SB-ATT", "sb": "SB", "ob%": "OBP", "obp": "OBP",
             "slg%": "SLG", "slg": "SLG", "sf": "SF", "sh": "SH"}
_PITCH_COLS = {"era": "ERA", "whip": "WHIP", "w-l": "W-L", "w": "W", "l": "L", "app-gs": "APP-GS", "gp-gs": "APP-GS",
               "app": "APP", "sv": "SV", "ip": "IP", "h": "H", "er": "ER", "bb": "BB", "so": "SO",
               "k": "SO"}


def _clean_player_cell(cell) -> tuple[str, str | None]:
    a = cell.find("a", href=True)
    link = a["href"] if a else None
    # Some Sidearm pages put the name in a link with no address (it opens a
    # pop-up) next to a mobile-only button that repeats the jersey and name:
    # '<a role="button">Saran, Jamie</a><button>3/03 Saran, Jamie</button>'.
    named = a or cell.find("a")
    text = (named.get_text(" ", strip=True) if named else "") or cell.get_text(" ", strip=True)
    # Sidearm classic repeats the name: 'Smith, Delaney 10 Smith, Delaney' (or '3/03')
    m = re.match(r"^(.+?)\s+\d{1,2}(?:/\d{1,2})?\s+\1$", text)
    if m:
        text = m.group(1)
    text = re.sub(r"\s+\d{1,2}(?:/\d{1,2})?$", "", text)
    return text.strip(), link


def _table_kind(headers: list[str], caption: str) -> str | None:
    hs = set(headers)
    cap = caption.lower()
    if "conference" in cap or "conf" in cap.split():
        return None
    if "player" not in hs and "name" not in hs:  # Sidearm says Player, PrestoSports says Name
        return None
    if "era" in hs and "ip" in hs:
        return "pitching"
    if "avg" in hs and "ab" in hs:
        return "hitting"
    return None


def parse_tables(html: str, base_url: str) -> list[dict] | None:
    soup = BeautifulSoup(html, "html.parser")
    players: dict[str, dict] = {}
    found = set()
    for t in soup.find_all("table"):
        first = t.find("tr")
        if not first:
            continue
        headers = [c.get_text(" ", strip=True).lower() for c in first.find_all(["th", "td"])]
        caption = t.caption.get_text(" ", strip=True) if t.caption else ""
        kind = _table_kind(headers, caption)
        if not kind or kind in found:
            continue  # first overall table of each kind wins
        found.add(kind)
        cols = _HIT_COLS if kind == "hitting" else _PITCH_COLS
        pidx = headers.index("player") if "player" in headers else headers.index("name")
        for row in t.find_all("tr")[1:]:
            cells = row.find_all(["th", "td"])
            if len(cells) != len(headers):
                continue
            name, link = _clean_player_cell(cells[pidx])
            if not link:
                bio = row.find("a", href=re.compile(r"/roster/"))
                link = bio["href"] if bio else None
            if not name or normalize_name(name) in ("totals", "total", "opponents", "team"):
                continue
            raw = {cols[h]: cells[i].get_text(" ", strip=True) for i, h in enumerate(headers) if h in cols}
            url = urljoin(base_url, link) if link else None
            rec = players.setdefault(normalize_name(name), {"name": name, "url": url,
                                                             "hitting": None, "pitching": None})
            if kind == "hitting":
                g, gs = split_pair(raw.get("G-GS")) if "G-GS" in raw else (num(raw.get("G")), None)
                sb = split_pair(raw["SB-ATT"])[0] if "SB-ATT" in raw else num(raw.get("SB"), 0)
                rec["hitting"] = finish_hitting({
                    "G": g, "GS": gs, **{k: num(raw.get(k), 0) for k in
                                         ("AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "HBP", "SO", "SF", "SH")},
                    "SB": sb or 0, "BA": num(raw.get("BA")), "OBP": num(raw.get("OBP")),
                    "SLG": num(raw.get("SLG")),
                })
            else:
                w, l = split_pair(raw.get("W-L")) if "W-L" in raw else (num(raw.get("W")), num(raw.get("L")))
                app, gs = split_pair(raw.get("APP-GS")) if "APP-GS" in raw else (num(raw.get("APP")), None)
                so = split_pair(raw.get("SO"))[0] if raw.get("SO") else 0
                rec["pitching"] = finish_pitching({
                    "APP": app, "GS": gs, "IP": raw.get("IP"), "W": w or 0, "L": l or 0,
                    "SV": num(raw.get("SV"), 0), "H": num(raw.get("H"), 0), "ER": num(raw.get("ER"), 0),
                    "BB": num(raw.get("BB"), 0), "SO": so or 0, "ERA": num(raw.get("ERA")),
                    "WHIP": num(raw.get("WHIP")),
                })
    return list(players.values()) if players else None


# --- 1c. WMT stats pages (wmt.games) --------------------------------------
# WMT athletics sites (e.g. gamecocksonline.com) show their cumulative stats in
# a frame from wmt.games. That page embeds its tables as Nuxt data. Batting is
# in the first page; pitching needs the pitching tab's URL.

_WMT_FRAME = re.compile(r"https://wmt\.games/[\w-]+/stats/season/\d+")
_WMT_HIT = {"cGames": "G", "sGamesStarted": "GS", "sAtBats": "AB", "sRuns": "R", "sHits": "H",
            "sDoubles": "2B", "sTriples": "3B", "sHomeRuns": "HR", "sRunsBattedIn": "RBI",
            "sWalks": "BB", "sHitByPitch": "HBP", "sStrikeoutsHitting": "SO", "sSacrificeFlies": "SF",
            "sSacrificeBunts": "SH", "sBattingAverage": "BA", "sOnBasePct": "OBP", "sSluggingPct": "SLG"}
_WMT_PITCH = {"sPitchingAppearances": "APP", "sPitcherGamesStarted": "GS", "sInningsPitched": "IP",
              "sIndWon": "W", "sIndLost": "L", "sSaves": "SV", "sHitsAllowed": "H", "sEarnedRuns": "ER",
              "sBasesOnBallsAllowed": "BB", "sStrikeouts": "SO", "sERA": "ERA", "sWHIP": "WHIP"}


def _wmt_table(html: str, marker: str) -> list[dict] | None:
    """Rows (key -> cell) of the first non-empty table whose columns include `marker`."""
    data = nuxt.page_data(html)
    if data is None:
        return None
    for d in nuxt.walk(data):
        head, body = d.get("head"), d.get("body")
        if not (isinstance(head, list) and isinstance(body, list) and body):
            continue
        if any(isinstance(h, dict) and h.get("key") == marker for h in head):
            return [{c.get("key"): c for c in row if isinstance(c, dict)} for row in body if isinstance(row, list)]
    return None


def parse_wmt(batting_html: str, pitching_html: str | None) -> list[dict] | None:
    players: dict[str, dict] = {}

    def rec(row):
        name = str((row.get("name") or {}).get("value") or "").strip()
        if not re.search(r"[A-Za-z]", name) or name.lower() in ("totals", "opponents", "team"):
            return None
        return players.setdefault(normalize_name(name), {"name": name, "url": None,
                                                          "hitting": None, "pitching": None})

    def val(row, key):
        return (row.get(key) or {}).get("value")

    for row in _wmt_table(batting_html, "sBattingAverage") or []:
        if (r := rec(row)) is None:
            continue
        h = {out: num(val(row, k), 0 if out in ("AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "HBP", "SO", "SF", "SH") else None)
             for k, out in _WMT_HIT.items()}
        h["SB"] = split_pair(val(row, "cStolenBasesAndAttempts"))[0] or 0
        r["hitting"] = finish_hitting(h)
    for row in (_wmt_table(pitching_html, "sERA") if pitching_html else None) or []:
        if (r := rec(row)) is None:
            continue
        p = {out: (val(row, k) if out == "IP" else num(val(row, k), 0 if out not in ("ERA", "WHIP") else None))
             for k, out in _WMT_PITCH.items()}
        r["pitching"] = finish_pitching(p)
    return list(players.values()) or None


def wmt_stats(page_html: str, season: int | None = None) -> tuple[list[dict], str] | None:
    """Read stats from a wmt.games frame linked from a school's stats page.

    A page can name several seasons' frames (Stanford's lists a dozen). With a
    season given, use the frame whose page title names that season, e.g.
    "WMT Stats // WSB // 2025-26" for 2026. If no frame page shows a season in
    its title at all, fall back to the first frame, as before.
    """
    # Some pages carry the frame address only in their embedded data, with
    # slashes escaped as \u002F.
    frames = list(dict.fromkeys(_WMT_FRAME.findall(page_html.replace("\\u002F", "/"))))
    if not frames:
        return None
    chosen = batting = None
    if season is None:
        chosen, batting = frames[0], fetch.get(frames[0]).text
    else:
        span = f"{season - 1}-{str(season)[2:]}"
        any_titled = False
        first_text = None
        for frame in frames[:15]:
            try:
                text = fetch.get(frame).text
            except fetch.FetchError:
                continue
            first_text = first_text or text
            title = re.search(r"<title[^>]*>([^<]*)</title>", text)
            if title and re.search(r"\d{4}-\d{2}", title.group(1)):
                any_titled = True
                if span in title.group(1):
                    chosen, batting = frame, text
                    break
        if chosen is None and not any_titled:
            chosen, batting = frames[0], first_text
    if chosen is None or batting is None:
        return None
    try:
        pitching = fetch.get(chosen + "?tab=individual;overall;pitching").text
    except fetch.FetchError:
        pitching = None
    players = parse_wmt(batting, pitching)
    return (players, chosen) if players else None


# --- 4. collegesoftball.app (DiamondIQ), Division I only -------------------
# Its team page (/team/<slug>) links every player; each player page shows a
# "Hitting" and/or "Pitching" box headed "<season> · final" (or similar), made of
# label/value cells. No key, no API; robots.txt allows readers.

DIAMONDIQ = "https://collegesoftball.app"
DIAMONDIQ_LABEL = "collegesoftball.app"
_DIQ_HIT = {"G": "G", "GS": "GS", "PA": "PA", "AB": "AB", "R": "R", "H": "H", "2B": "2B", "3B": "3B",
            "HR": "HR", "RBI": "RBI", "BB": "BB", "HBP": "HBP", "K": "SO", "SO": "SO", "SB": "SB",
            "SF": "SF", "SAC": "SH", "SH": "SH"}
_DIQ_PITCH = {"APP": "APP", "GS": "GS", "W": "W", "L": "L", "SV": "SV", "IP": "IP", "H": "H",
              "ER": "ER", "BB": "BB", "K": "SO", "SO": "SO"}


def diamondiq_roster(html: str) -> list[tuple[str, str]]:
    """(name, player page URL) for every player linked from a DiamondIQ team page."""
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=re.compile(r"^/player/[\w-]+$")):
        spans = [s.get_text(" ", strip=True) for s in a.find_all("span")]
        names = [t for t in spans if re.search(r"[A-Za-z]{2}", t) and not re.fullmatch(r"[A-Z/]{1,6}", t)]
        name = names[0] if names else a.get_text(" ", strip=True)
        if a["href"] not in seen and name:
            seen.add(a["href"])
            out.append((name, DIAMONDIQ + a["href"]))
    return out


def _diq_box(soup, title: str, season: int) -> dict | None:
    for h in soup.find_all("h2"):
        if h.get_text(" ", strip=True) != title:
            continue
        box = h.find_parent("section")
        if box is None:
            return None
        sub = h.find_next_sibling()
        label = sub.get_text(" ", strip=True) if sub else ""
        if not re.match(rf"{season}\b", label):
            return None  # another season's numbers: never relabel them
        cells: dict[str, str] = {}
        for cell in box.find_all("div", class_=re.compile(r"text-center")):
            parts = cell.find_all("div", recursive=False)
            if len(parts) == 2:
                cells.setdefault(parts[0].get_text(strip=True).upper(), parts[1].get_text(strip=True))
        return cells
    return None


def parse_diamondiq_player(html: str, season: int) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    out = {"hitting": None, "pitching": None}
    hit = _diq_box(soup, "Hitting", season)
    if hit:
        h = {out_k: num(hit.get(k), 0) for k, out_k in _DIQ_HIT.items() if k in hit}
        h["G"], h["GS"] = num(hit.get("G")), num(hit.get("GS"))
        h["PA"] = num(hit.get("PA"))
        out["hitting"] = finish_hitting(h)  # rates recomputed from the totals
    pitch = _diq_box(soup, "Pitching", season)
    if pitch:
        p = {out_k: num(pitch.get(k), 0) for k, out_k in _DIQ_PITCH.items() if k in pitch and k != "IP"}
        p["APP"], p["GS"] = num(pitch.get("APP")), num(pitch.get("GS"))
        p["IP"] = pitch.get("IP")
        out["pitching"] = finish_pitching(p)
    return out if (out["hitting"] or out["pitching"]) else None


def diamondiq(school: dict, season: int, wanted: list[dict]) -> tuple[list[dict], str]:
    slug = school.get("diamondiq_slug")
    if not slug or school.get("rpi") is False:
        raise fetch.FetchError("collegesoftball.app covers Division I only; no team page set for this school")
    team_url = f"{DIAMONDIQ}/team/{slug}"
    roster = diamondiq_roster(fetch.get(team_url).text)
    if not roster:
        raise fetch.FetchError(f"no players listed on {team_url}")
    players = []
    for name, url in roster:
        if not any(name_forms(name) & player_names(w) for w in wanted):
            continue  # only the tracked players' pages are read
        found = parse_diamondiq_player(fetch.get(url).text, season)
        if found:
            players.append({"name": name, "url": url, "source_url": url, **found})
    if not players:
        raise fetch.FetchError(f"no {season} stats for a tracked player on {team_url}")
    return players, team_url


# --- sources --------------------------------------------------------------

def school_site(school: dict, season: int) -> tuple[list[dict] | None, str]:
    if not school.get("stats_url"):
        raise fetch.FetchError("no public stats page for this school (junior-college stats sites block automated readers)")
    url = school["stats_url"].format(season=season, season_minus_1=season - 1,
                                     season_span=f"{season - 1}-{str(season)[2:]}")
    page = fetch.get(url)
    players = parse_nextgen(page.text) or parse_tables(page.text, page.url)
    if not players:
        wmt = wmt_stats(page.text, season)
        if wmt:
            return wmt
        raise fetch.FetchError(f"no player stats posted on {url}")
    return players, url


def conference_site(school_name: str, school: dict, season: int) -> tuple[list[dict] | None, str]:
    base = school.get("conference_site")
    if not base or not school.get("conference_sidearm"):
        raise fetch.FetchError("no Sidearm conference stats site configured")
    index_url = f"{base}/stats.aspx?path=softball&year={season}"
    page = fetch.get(index_url)
    soup = BeautifulSoup(page.text, "html.parser")
    want = {normalize_name(school_name), normalize_name(school.get("rpi_name", school_name))}
    team_url = None
    for a in soup.find_all("a", href=True):
        if "teamstats.aspx" in a["href"] and normalize_name(a.get_text(" ", strip=True)) in want:
            team_url = urljoin(page.url, a["href"])
            break
    players = None
    if team_url:
        team_page = fetch.get(team_url)
        players = parse_tables(team_page.text, team_page.url)
        if players and any((p["hitting"] or p["pitching"]) for p in players):
            return players, team_url
    # The team page fills its tables in the browser on many conference sites. The
    # conference-wide individual tables on the index page are plain HTML and list
    # players as 'Name (School)'; keep this school's players.
    every = parse_tables(page.text, page.url) or []
    mine = []
    for p in every:
        m = re.search(r"\(([^)]*)\)\s*$", p["name"])
        if m and normalize_name(m.group(1)) in want:
            mine.append({**p, "name": p["name"][: m.start()].strip()})
    if not mine:
        raise fetch.FetchError(f"no {school_name} players in the stats on {index_url}")
    return mine, index_url


def _roster_people(url: str) -> list[dict]:
    """Players on a Sidearm 'nextgen' roster page: first, last and jersey number."""
    data = nuxt.page_data(fetch.get(url).text)
    out, seen = [], set()
    for d in nuxt.walk(data) if data is not None else []:
        first, last, num = d.get("firstName"), d.get("lastName"), d.get("jerseyNumber")
        if isinstance(first, str) and isinstance(last, str) and isinstance(num, (str, int)) and str(num).strip():
            key = (first, last, str(num))
            if key not in seen:
                seen.add(key)
                out.append({"first": first.strip(), "last": last.strip(), "jersey": str(num).strip().lstrip("0") or "0"})
    return out


def _is_past(season: int) -> bool:
    today = date.today()
    return season < today.year + (1 if today.month >= 8 else 0)


def fix_past_names(label: str, school: dict, season: int, players: list[dict], log: list[str]) -> list[dict]:
    """Sidearm 'nextgen' stats pages label every season with today's roster, matched by
    jersey number. For a past season, a player who has since left shows up under the
    name of whoever wears her number now (Hailey Lucas's 2026 line at Southern Illinois
    reads "Edwards, Tylen"), or as a bare number if nobody does. This re-labels each line
    with that season's roster, by jersey number."""
    if not _is_past(season) or not any(p.get("nextgen") for p in players):
        return players
    site = school.get("athletics_site", "").rstrip("/")
    if not site:
        u = urlparse(school.get("stats_url") or "")
        site = f"{u.scheme}://{u.netloc}" if u.netloc else ""
    if not site:
        return players
    try:
        now = _roster_people(f"{site}/sports/softball/roster")
        then = _roster_people(f"{site}/sports/softball/roster/{season}")
    except fetch.FetchError as exc:
        log.append(f"{label} {season}: couldn't read rosters to check names ({exc}); names left as shown")
        return players
    if not now or not then:
        log.append(f"{label} {season}: rosters had no jersey numbers; names left as shown")
        return players
    jersey_now = {normalize_name(f"{p['last']}, {p['first']}"): p["jersey"] for p in now}
    jersey_now.update({normalize_name(f"{p['first']} {p['last']}"): p["jersey"] for p in now})
    name_then = {p["jersey"]: f"{p['first']} {p['last']}" for p in then}
    fixed = []
    for p in players:
        shown = p["name"]
        if re.fullmatch(r"\d{1,2}", shown):
            jersey = shown.lstrip("0") or "0"
        else:
            jersey = jersey_now.get(normalize_name(shown))
        real = name_then.get(jersey) if jersey else None
        if real and not name_forms(shown) & name_forms(real):
            log.append(f"{label} {season}: #{jersey} \"{shown}\" is {real} on the {season} roster")
            p = {**p, "name": real, "url": None}
        fixed.append(p)
    return fixed


def _fixed(result, label, school, season, log):
    players, url = result
    return (fix_past_names(label, school, season, players, log) if players else players), url


def team_stats(school_name: str, school: dict, season: int, log: list[str],
               crosscheck: bool = False, wanted: list[dict] | None = None) -> dict:
    """Returns {"players": [...], "source": label, "url": url} or {"error": ...}.
    `wanted` = the tracked players at this school (the fan-site source reads only their pages)."""
    chain = [("School athletics site",
              lambda: _fixed(school_site(school, season), f"stats {school_name}", school, season, log)),
             ("Conference website", lambda: conference_site(school_name, school, season))]
    if school.get("diamondiq_slug") and school.get("rpi") is not False and wanted:
        chain.append((DIAMONDIQ_LABEL, lambda: diamondiq(school, season, wanted)))
    result: dict = {"error": "all sources failed"}
    for label, fn in chain:
        try:
            players, url = fn()
        except fetch.FetchError as exc:
            log.append(f"stats {school_name} {season}: {label} failed: {exc}")
            if re.search(r"robot check|refused the request", str(exc)):
                result["blocked"] = True
            continue
        if "players" not in result:
            result = {"players": players, "source": label, "url": url}
            log.append(f"stats {school_name} {season}: using {label} ({url})")
            if not crosscheck:
                break
        else:
            result.setdefault("crosscheck", {"source": label, "players": players})
            break
    return result


def find_player(player: dict, team_players: list[dict]) -> dict | None:
    names = player_names(player)
    roster_url = player.get("roster_url") or ""
    rid = re.search(r"/(\d+)/?$", roster_url)
    for p in team_players:
        if rid and p.get("url") and p["url"].rstrip("/").endswith("/" + rid.group(1)):
            return p
    for p in team_players:
        if name_forms(p["name"]) & names:
            return p
    return None


def compare(primary: dict, other: dict) -> list[str]:
    diffs = []
    for kind, keys in (("hitting", ("BA", "HR", "AB")), ("pitching", ("ERA", "IP", "SO"))):
        a, b = primary.get(kind), other.get(kind)
        if not a or not b:
            continue
        for k in keys:
            va, vb = a.get(k), b.get(k)
            if isinstance(va, float) and isinstance(vb, float):
                if abs(va - vb) > 0.0015:
                    diffs.append(f"{k} {va:.3f} vs {vb:.3f}")
            elif str(va) != str(vb):
                diffs.append(f"{k} {va} vs {vb}")
    return diffs
