"""Turn the saved data into the website (site/) and the calendar feeds."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import schedule as sch
from .rosters import normalize_name
from .util import CENTRAL, DATA, ROOT, load_json, save_json, slugify, today_central

SITE = ROOT / "site"
SRC = ROOT / "site_src"

# --- Tiny Tyson + hot-week rules (documented in README) --------------------
TT_SEASON_BA, TT_SEASON_OPS, TT_SEASON_HR = 0.400, 1.200, 15
TT_SEASON_ERA, TT_SEASON_WHIP = 1.50, 0.90
TT_WEEK_HR, TT_WEEK_BA, TT_WEEK_AB = 2, 0.500, 8
TT_WEEK_IP, TT_WEEK_ER = 10, 1
HOT_WEEK_BA, HOT_WEEK_AB, HOT_WEEK_IP, HOT_WEEK_ERA = 0.400, 6, 7, 2.00


# Must match the cron lines in .github/workflows/refresh-daily.yml and refresh-weekly.yml
# (and the monthly rule in scripts/check_window.py).
DAILY_UTC_HOUR = 12             # every day, 12:00 UTC (6 am CST / 7 am CDT)
WEEKLY_UTC = (1, 1)             # Tuesday (weekday 1) 01:00 UTC = Monday evening Central


def _in_window(d: date, window) -> bool:
    return window[0] <= d.strftime("%m-%d") <= window[1]


def next_updates(settings: dict, now: datetime) -> dict:
    """When the scheduled refreshes will next change the site, worked out from the
    workflow schedules and the season windows in data/settings.json (Central dates)."""
    now_utc = now.astimezone(timezone.utc)
    sched_win, full_win = settings["schedule_refresh_window"], settings["full_refresh_window"]
    nxt_any = nxt_stats = None
    start = now_utc.replace(minute=0, second=0, microsecond=0)
    for h in range(1, 24 * 400):
        t = start + timedelta(hours=h)
        d_ct = t.astimezone(CENTRAL).date()
        daily = t.hour == DAILY_UTC_HOUR and _in_window(d_ct, sched_win)
        weekly = (t.weekday(), t.hour) == WEEKLY_UTC
        weekly_full = weekly and _in_window(d_ct, full_win)
        monthly = (weekly and d_ct.day <= 7
                   and sched_win[1] < d_ct.strftime("%m-%d") <= "12-31")  # off season, first Monday
        if nxt_any is None and (daily or monthly or (weekly and _in_window(d_ct, sched_win))):
            nxt_any = t
        if nxt_stats is None and weekly_full:
            nxt_stats = t
        if nxt_any and nxt_stats:
            break
    fmt = lambda t: t.astimezone(CENTRAL).strftime("%a %b %-d, %Y · about %-I %p CT") if t else None
    return {"next_update": fmt(nxt_any),
            "next_stats": fmt(nxt_stats) if nxt_stats and nxt_stats != nxt_any else None}


def fmt_avg(v):
    if v is None:
        return "—"
    s = f"{v:.3f}"
    return s[1:] if s.startswith("0") else s


def fmt_era(v):
    return "—" if v is None else f"{v:.2f}"


def fmt_int(v):
    return "—" if v is None else str(int(v))


def as_of_date() -> date:
    env = os.environ.get("AS_OF")
    return date.fromisoformat(env) if env else today_central()


def role_of(rec: dict | None) -> str | None:
    if not rec:
        return None
    h, p = rec.get("hitting"), rec.get("pitching")
    has_h = bool(h and (h.get("PA") or 0) > 0)
    has_p = bool(p and (p.get("outs") or 0) > 0)
    if has_h and has_p:
        return "two-way"
    return "hitter" if has_h else ("pitcher" if has_p else None)


def headline(rec: dict, role: str) -> list[dict]:
    h, p = rec.get("hitting") or {}, rec.get("pitching") or {}
    hit = [("AVG", fmt_avg(h.get("BA")), h.get("BA"), "avg"), ("HR", fmt_int(h.get("HR")), h.get("HR"), "int"),
           ("RBI", fmt_int(h.get("RBI")), h.get("RBI"), "int"), ("OBP", fmt_avg(h.get("OBP")), h.get("OBP"), "avg"),
           ("SLG", fmt_avg(h.get("SLG")), h.get("SLG"), "avg"), ("SB", fmt_int(h.get("SB")), h.get("SB"), "int")]
    pit = [("ERA", fmt_era(p.get("ERA")), p.get("ERA"), "era"), ("WHIP", fmt_era(p.get("WHIP")), p.get("WHIP"), "era"),
           ("W-L", f"{fmt_int(p.get('W'))}-{fmt_int(p.get('L'))}", None, "text"), ("IP", p.get("IP") or "—", None, "text"),
           ("K", fmt_int(p.get("SO")), p.get("SO"), "int"), ("SV", fmt_int(p.get("SV")), p.get("SV"), "int")]
    pick = {"hitter": hit, "pitcher": pit, "two-way": hit[:3] + pit[:3]}[role]
    return [{"label": a, "value": b, "raw": c, "kind": d} for a, b, c, d in pick]


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def summary_line(name: str, rec: dict | None, role: str | None, season: int | None, final: bool) -> str | None:
    """One plain sentence about a player's season, built only from her stats.
    'Karina hit .188 with 20 stolen bases and 13 runs scored in 41 games in 2026.'"""
    if not rec or not role or not season:
        return None
    first = name.split()[0]
    when = f"in {season}" if final else f"so far in {season}"
    h, p = rec.get("hitting") or {}, rec.get("pitching") or {}
    i = lambda v: int(v or 0)
    hit = None
    if role in ("hitter", "two-way") and h:
        extras = []
        if i(h.get("HR")):
            extras.append(_plural(i(h["HR"]), "home run"))
        if i(h.get("RBI")):
            extras.append(f"{i(h['RBI'])} RBI")
        if i(h.get("SB")) >= 3:
            extras.append(_plural(i(h["SB"]), "stolen base"))
        if i(h.get("R")):
            extras.append(_plural(i(h["R"]), "run scored", "runs scored"))
        extras = extras[:2]
        if i(h.get("AB")):
            hit = f"hit {fmt_avg(h.get('BA'))}" + (f" with {' and '.join(extras)}" if extras else "")
        else:
            on = i(h.get("BB")) + i(h.get("HBP"))
            hit = "reached base " + ("once" if on == 1 else _plural(on, "time")) if on else "got into the lineup"
    pit = None
    if role in ("pitcher", "two-way") and p and p.get("outs"):
        ip = p.get("IP") or "0"
        if role == "pitcher":
            parts = [f"went {i(p.get('W'))}-{i(p.get('L'))} with a {fmt_era(p.get('ERA'))} ERA"]
            k = _plural(i(p.get("SO")), "strikeout")
            sv = f", {_plural(i(p.get('SV')), 'save')}" if i(p.get("SV")) else ""
            pit = f"{parts[0]}{sv} and {k} in {ip} innings"
        else:
            pit = f"posted a {fmt_era(p.get('ERA'))} ERA with {_plural(i(p.get('SO')), 'strikeout')} in {ip} innings"
    games = i(h.get("G")) or i(p.get("APP"))
    in_games = f" in {_plural(games, 'game')}" if games and role == "hitter" else ""
    body = ", and ".join(x for x in (hit, pit) if x)
    if not body:
        return None
    return f"{first} {body}{in_games} {when}."


def weekly_line(season: int, slug: str, as_of: date) -> dict | None:
    folder = DATA / "history" / str(season)
    if not folder.exists():
        return None
    snaps = sorted(f for f in folder.glob("*.json") if f.stem <= as_of.isoformat())
    if len(snaps) < 2:
        return None
    latest = snaps[-1]
    target = (date.fromisoformat(latest.stem) - timedelta(days=6)).isoformat()
    older = [f for f in snaps[:-1] if f.stem <= target]
    if not older:
        return None
    new = load_json(latest, {}).get(slug)
    old = load_json(older[-1], {}).get(slug) or {}
    if not new:
        return None
    out = {}
    nh, oh = new.get("hitting") or {}, old.get("hitting") or {}
    ab = (nh.get("AB") or 0) - (oh.get("AB") or 0)
    if ab > 0:
        hits = (nh.get("H") or 0) - (oh.get("H") or 0)
        out["hitting"] = {"AB": ab, "H": hits, "HR": (nh.get("HR") or 0) - (oh.get("HR") or 0),
                          "RBI": (nh.get("RBI") or 0) - (oh.get("RBI") or 0), "BA": hits / ab,
                          "XBH": sum((nh.get(k) or 0) - (oh.get(k) or 0) for k in ("2B", "3B", "HR"))}
    np_, op = new.get("pitching") or {}, old.get("pitching") or {}
    outs = (np_.get("outs") or 0) - (op.get("outs") or 0)
    if outs > 0:
        er = (np_.get("ER") or 0) - (op.get("ER") or 0)
        out["pitching"] = {"IP": outs / 3, "ER": er, "SO": (np_.get("SO") or 0) - (op.get("SO") or 0),
                           "ERA": er * 21 / outs}
    return out or None


def honors(rec: dict | None, qualified: dict, week: dict | None, news_items: list[dict]) -> tuple[list[str], bool]:
    """Returns (Tiny Tyson reasons, hot week?)."""
    reasons, hot = [], False
    h = (rec or {}).get("hitting") or {}
    p = (rec or {}).get("pitching") or {}
    if qualified.get("ba"):
        if (h.get("BA") or 0) >= TT_SEASON_BA:
            reasons.append(f"hitting {fmt_avg(h['BA'])} on the season")
        if (h.get("OBP") or 0) + (h.get("SLG") or 0) >= TT_SEASON_OPS:
            reasons.append(f"a {((h.get('OBP') or 0) + (h.get('SLG') or 0)):.3f} OPS")
    if (h.get("HR") or 0) >= TT_SEASON_HR:
        reasons.append(f"{int(h['HR'])} home runs")
    if qualified.get("era"):
        if p.get("ERA") is not None and p["ERA"] <= TT_SEASON_ERA:
            reasons.append(f"a {fmt_era(p['ERA'])} ERA")
        if p.get("WHIP") is not None and p["WHIP"] <= TT_SEASON_WHIP:
            reasons.append(f"a {fmt_era(p['WHIP'])} WHIP")
    if week:
        wh, wp = week.get("hitting"), week.get("pitching")
        if wh and (wh["HR"] >= TT_WEEK_HR or (wh["AB"] >= TT_WEEK_AB and wh["BA"] >= TT_WEEK_BA)):
            reasons.append(f"{wh['H']}-for-{wh['AB']} with {wh['HR']} HR this week")
        if wp and wp["IP"] >= TT_WEEK_IP and wp["ER"] <= TT_WEEK_ER:
            reasons.append(f"{wp['IP']:.1f} IP, {wp['ER']} ER this week")
        if wh and wh["AB"] >= HOT_WEEK_AB and wh["BA"] >= HOT_WEEK_BA and wh["XBH"] >= 1:
            hot = True
        if wp and wp["IP"] >= HOT_WEEK_IP and wp["ERA"] <= HOT_WEEK_ERA:
            hot = True
    for n in news_items:
        if n.get("honor"):
            reasons.append(f"in the news: {n['title']}")
            break
    return reasons, hot


def legend_cards() -> list[dict]:
    import csv
    cards = []
    resolved = load_json(DATA / "legends.resolved.json", {})
    for lg in load_json(DATA / "legends.json", []):
        def rows(path):
            if not path or not (ROOT / path).exists():
                return []
            with open(ROOT / path, newline="") as f:
                return list(csv.DictReader(f))
        hit, pit = rows(lg.get("hitting_csv")), rows(lg.get("pitching_csv"))
        total = lg.get("total_label", "Career")
        career_h = next((r for r in hit if r.get("Year") == total), None)
        career_p = next((r for r in pit if r.get("Year") == total), None)
        headline = []
        if career_h and lg.get("headline_stats"):
            headline += [{"label": k, "value": career_h[k]} for k in lg["headline_stats"] if k in career_h]
        elif career_h:
            headline += [{"label": "AVG", "value": career_h["AVG"]}, {"label": "HR", "value": career_h["HR"]},
                         {"label": "RBI", "value": career_h["RBI"]}]
        if career_p:
            headline += [{"label": "W-L", "value": career_p["W-L"]}, {"label": "ERA", "value": career_p["ERA"]},
                         {"label": "K", "value": career_p["SO"]}]
        cards.append({**lg, **resolved.get(lg["name"], {}), "slug": slugify(lg["name"]),
                      "initials": "".join(w[0] for w in lg["name"].split()[:2]).upper(),
                      "hitting": hit, "pitching": pit, "headline": headline,
                      "total_label": total,
                      "school_info": {"ncaa_logo": lg.get("ncaa_logo"), "nickname": lg.get("monogram") or lg["school"]}})
    return cards


TRAVEL_HIT = ["GP", "PA", "AB", "H", "2B", "3B", "HR", "RBI", "R", "BB", "SO", "SB", "AVG", "OBP", "SLG", "OPS"]
TRAVEL_PIT = ["GP", "GS", "IP", "W", "L", "SV", "H", "ER", "BB", "SO", "ERA", "WHIP"]


_SEASON_ORDER = {"winter": 0, "spring": 1, "summer": 2, "fall": 3}


def _season_key(row: dict):
    """'Fall 2023' -> (2023, 3); a bare '2024' sorts before that year's seasons."""
    m = re.search(r"(\d{4})", row["season"])
    word = row["season"].split()[0].lower() if row["season"] else ""
    return (int(m.group(1)) if m else 0, _SEASON_ORDER.get(word, -1), row["season"])


def travel_stats() -> dict:
    """Pre-college Cheetahs travel-ball stats, typed in by hand from GameChanger.

    data/travel/hitting.csv and pitching.csv hold one row per player per season.
    A row counts only once it has at least one number filled in. These never feed
    the college leaderboards, Tiny Tyson or the refreshes.
    """
    import csv
    out: dict[str, dict] = {}
    for kind, cols in (("hitting", TRAVEL_HIT), ("pitching", TRAVEL_PIT)):
        path = DATA / "travel" / f"{kind}.csv"
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                name = (r.get("Player") or "").strip()
                if not name or not any((r.get(c) or "").strip() for c in cols):
                    continue
                row = {"season": (r.get("Season") or "").strip(), "team": (r.get("Team") or "").strip(),
                       **{c: (r.get(c) or "").strip() for c in cols}}
                out.setdefault(normalize_name(name), {"hitting": [], "pitching": []})[kind].append(row)
    for v in out.values():
        for rows in v.values():
            rows.sort(key=_season_key)
    return out


def _num(v) -> float:
    try:
        return float(str(v).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def _outs(ip) -> int:
    """'12.2' innings (box-score style) -> 38 outs."""
    whole, _, part = str(ip or "0").strip().partition(".")
    return int(_num(whole)) * 3 + int(_num(part[:1] or 0))


def travel_card(rows: dict | None) -> dict | None:
    """One-line Cheetahs travel summary for the player card (totals across summers)."""
    if not rows or not (rows["hitting"] or rows["pitching"]):
        return None
    years = sorted({m.group(1) for k in ("hitting", "pitching") for r in rows[k]
                    if (m := re.search(r"(\d{4})", r["season"]))})
    span = (years[0] if len(years) == 1 else f"{years[0]}–{years[-1][-2:]}") if years else ""
    line = []
    h = rows["hitting"]
    if h:
        ab, hits = sum(_num(r["AB"]) for r in h), sum(_num(r["H"]) for r in h)
        if ab:
            line.append({"label": "AVG", "value": fmt_avg(hits / ab)})
        line += [{"label": "HR", "value": str(int(sum(_num(r["HR"]) for r in h)))},
                 {"label": "RBI", "value": str(int(sum(_num(r["RBI"]) for r in h)))}]
    p = rows["pitching"]
    if p:
        outs = sum(_outs(r["IP"]) for r in p)
        if outs:
            line.append({"label": "ERA", "value": fmt_era(sum(_num(r["ER"]) for r in p) * 21 / outs)})
        line.append({"label": "K", "value": str(int(sum(_num(r["SO"]) for r in p)))})
    return {"span": span, "line": line}


PARTICLES = {"van", "von", "de", "del", "della", "da", "di", "la", "le", "st.", "st", "mac", "o'"}


def last_name(name: str) -> str:
    """Sort key: 'Makayla Van Dinther' -> 'van dinther' (sorts under V)."""
    words = name.split()
    i = len(words) - 1
    while i > 1 and words[i - 1].lower() in PARTICLES:
        i -= 1
    return " ".join(words[i:]).lower()


def next_and_last(games: list[dict], as_of: date):
    today = as_of.isoformat()
    upcoming = [g for g in games if g["date"] >= today and g["status"] in ("scheduled", "postponed")]
    done = [g for g in games if g["status"] == "final" and g["date"] <= today]
    return (upcoming[0] if upcoming else None), (done[-1] if done else None)


def win_pct(g: dict, odds: dict) -> int | None:
    """PEAR's chance (whole percent) that our team wins this upcoming game, if known."""
    o = odds.get(g.get("id")) if g.get("status") == "scheduled" else None
    return round(o["win_prob"] * 100) if o and o.get("win_prob") is not None else None


def game_view(g: dict, tracked_opponents: dict, rpi_ranks: dict, team_names: dict, odds: dict | None = None) -> dict:
    labels = sch.central_label(g)
    d = date.fromisoformat(g["date"])
    opp_key = normalize_name(g["opponent"])
    reunion = tracked_opponents.get(opp_key)
    return {**g, "day": d.strftime("%a %-m/%-d"), "day_long": d.strftime("%A, %B %-d"),
            "time_ct": labels["ct"], "time_local": labels["local"],
            "vs": {"home": "vs.", "away": "at", "neutral": "vs."}[g["home_away"]],
            "team_name": team_names.get(g["team"], g["team"]),
            "reunion": reunion, "opp_rank": rpi_ranks.get(opp_key), "win_pct": win_pct(g, odds or {}),
            "score": (f"{g['result']} {g['score_us']}-{g['score_them']}" + (f" ({g['note']})" if g.get("note") else ""))
            if g["status"] == "final" else ""}


# --- calendars ----------------------------------------------------------------

def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, b = [], line.encode()
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode())
        b = b[cut:]
    out.append(b.decode())
    return "\r\n ".join(out)


def write_ics(path: Path, name: str, games: list[dict], players_by_team: dict, team_names: dict,
              seq_store: dict) -> None:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cheetahs Alumni Tracker//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_ics_escape(name)}", "X-WR-TIMEZONE:America/Chicago",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for g in games:
        if g["status"] == "canceled":
            continue
        team = team_names.get(g["team"], g["team"])
        title = f"🥎 {team} {'vs.' if g['home_away'] != 'away' else 'at'} {g['opponent']}"
        if g["status"] == "postponed":
            title = "POSTPONED: " + title
        if g["status"] == "final" and g.get("result"):
            title += f" ({g['result']} {g['score_us']}-{g['score_them']})"
        desc = []
        names = players_by_team.get(g["team"], [])
        if names:
            desc.append("Cheetahs: " + ", ".join(names))
        if g.get("tournament"):
            desc.append(g["tournament"])
        if g["status"] == "final" and g.get("result"):
            desc.append(f"Final: {team} {g['score_us']}, {g['opponent']} {g['score_them']}"
                        + (f" ({g['note']})" if g.get("note") else ""))
        if g.get("tv"):
            desc.append("TV: " + g["tv"])
        if g.get("stream_url"):
            desc.append("Watch: " + g["stream_url"])
        if g.get("boxscore_url") and g["status"] == "final":
            desc.append("Box score: " + g["boxscore_url"])
        body = "\n".join(desc)
        content_hash = hashlib.sha1(f"{title}|{g['start_utc']}|{g['date']}|{g['location']}|{body}".encode()).hexdigest()
        prev = seq_store.get(g["id"])
        if not prev:
            seq_store[g["id"]] = {"hash": content_hash, "seq": 0}
        elif prev["hash"] != content_hash:
            seq_store[g["id"]] = {"hash": content_hash, "seq": prev["seq"] + 1}
        ev = ["BEGIN:VEVENT", f"UID:{g['id']}@cheetahs-tracker", f"DTSTAMP:{now}",
              f"SEQUENCE:{seq_store[g['id']]['seq']}"]
        if g.get("start_utc"):
            start = datetime.fromisoformat(g["start_utc"].replace("Z", "+00:00"))
            end = start + timedelta(minutes=150)
            ev += [f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}", f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}"]
        else:
            d = date.fromisoformat(g["date"])
            ev += [f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
                   f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}"]
        ev += [f"SUMMARY:{_ics_escape(title)}", f"DESCRIPTION:{_ics_escape(body)}"]
        if g.get("location"):
            ev.append(f"LOCATION:{_ics_escape(g['location'])}")
        if g.get("boxscore_url") and g["status"] == "final":
            ev.append(f"URL:{g['boxscore_url']}")
        elif g.get("stream_url"):
            ev.append(f"URL:{g['stream_url']}")
        ev += ["STATUS:" + ("TENTATIVE" if g["status"] == "postponed" else "CONFIRMED"), "END:VEVENT"]
        lines += ev
    lines.append("END:VCALENDAR")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\r\n".join(_fold(l) for l in lines) + "\r\n")


# --- main ---------------------------------------------------------------------

def render(season: int, settings: dict, log: list[str]) -> None:
    as_of = as_of_date()
    schools = load_json(DATA / "schools.json", {})
    from .players import load_players
    players, _ = load_players()
    active = [p for p in players if p.get("active", True)]
    sched = load_json(DATA / "schedules" / f"{season}.json", {"teams": {}})
    cur_stats = load_json(DATA / "stats" / f"{season}.json", {"players": {}})
    prev_stats = load_json(DATA / "stats" / f"{season - 1}.json", {"players": {}})
    prev_sched = load_json(DATA / "schedules" / f"{season - 1}.json", {"teams": {}})
    news_data = load_json(DATA / "news.json", {"items": []})
    rpi_data = load_json(DATA / "rpi.json", {}) or {}
    social = load_json(DATA / "social.json", {}) or {}
    rpi_ranks = rpi_data.get("all_ranks") or {}
    odds = (load_json(DATA / "odds" / f"{season}.json", {}) or {}).get("games") or {}

    by_school_name = {s["slug"]: name for name, s in schools.items() if "slug" in s}
    team_names = dict(by_school_name)
    teams_in_use = []
    for p in active:
        if p["team"] not in teams_in_use:
            teams_in_use.append(p["team"])
    tracked_opponents = {}
    for slug in teams_in_use:
        name = by_school_name.get(slug, slug)
        for alias in {name, schools.get(name, {}).get("rpi_name", name)}:
            tracked_opponents[normalize_name(alias)] = name

    def games_for(team_slug, data=sched):
        return data["teams"].get(team_slug, {}).get("games", [])

    all_games = sorted((g for t in teams_in_use for g in games_for(t)), key=lambda g: (g["start_utc"] or g["date"] + "T99"))
    mon, sun, last_mon, last_sun = sch.week_bounds(as_of)
    juco = {s["slug"] for s in schools.values() if s.get("rpi") is False and "slug" in s}  # not in the D-I RPI

    def view(g):
        v = game_view(g, tracked_opponents, rpi_ranks, team_names, odds)
        if g["team"] in juco:
            v["opp_rank"] = None  # NCAA RPI ranks don't apply to junior-college schedules
        return v

    # Season state
    dates = sorted(g["date"] for g in all_games)
    finals = [g for g in all_games if g["status"] == "final"]
    if not dates or as_of.isoformat() < dates[0]:
        state = "preseason"
        opener = date.fromisoformat(dates[0]) if dates else None
    elif as_of.isoformat() > dates[-1] or as_of > date(season, 6, 15):
        state, opener = "complete", None
    else:
        state, opener = "in-season", None

    # Stats season shown: this season once anyone has played, otherwise last season's finals.
    any_current = any(role_of(cur_stats["players"].get(p["slug"])) for p in active)

    news_by_player: dict[str, list] = {}
    for n in news_data["items"]:
        for s in n.get("players", []):
            news_by_player.setdefault(s, []).append(n)

    cards, board_rows = [], []
    for p in active:
        school = schools.get(p["school"], {})
        rec = cur_stats["players"].get(p["slug"])
        shown_season = season
        if not role_of(rec) and not str(p.get("class_year", "")).lower().startswith("fr"):
            # Not played yet this season: show last season's final line (labeled "final").
            # Leaderboards switch to this season as soon as anyone has played in it.
            # Freshmen have no last season: a school's "last season" page can hold fall
            # exhibition stats (UIC does this), which don't count.
            rec = prev_stats["players"].get(p["slug"])
            shown_season = season - 1
        role = role_of(rec)
        stat_sched = sched if shown_season == season else prev_sched
        team_games_played = sch.record(games_for(p["team"], stat_sched))["games_played"]
        qualified = {}
        if role:
            h, pi = rec.get("hitting") or {}, rec.get("pitching") or {}
            qualified = {"ba": (h.get("PA") or 0) >= 2 * team_games_played and team_games_played > 0,
                         "era": (pi.get("outs") or 0) / 3 >= team_games_played and team_games_played > 0}
        week = weekly_line(season, p["slug"], as_of) if shown_season == season else None
        reasons, hot = honors(rec, qualified, week, news_by_player.get(p["slug"], []))
        games = games_for(p["team"])
        nxt, last = next_and_last(games, as_of)
        card = {
            **p, "school_info": school, "colors": school.get("colors", ["#333", "#999"]),
            "role": role, "stats_season": shown_season if role else None, "stats_final": shown_season != season, "rec": rec,
            "headline": headline(rec, role) if role else [], "qualified": qualified,
            "summary": summary_line(p["name"], rec, role, shown_season, shown_season != season),
            "freshman": not role and str(p.get("class_year", "")).lower().startswith("fr")
                        if school.get("junior_college") else not role,
            "no_stats_source": not role and school.get("junior_college"),
            "stats_blocked": not role and bool((cur_stats.get("teams") or {}).get(p["team"], {}).get("blocked")),
            "week": week, "hot": hot, "tiny_tyson": reasons,
            "record": sch.record(games), "next": view(nxt) if nxt else None, "last": view(last) if last else None,
            "opener": opener, "days_to_opener": (opener - as_of).days if opener else None, "state": state,
            "initials": "".join(w[0] for w in p["name"].split()[:2]).upper(),
            # Official roster photo first; a photo kept in the repo ("photo" in players.json) otherwise.
            "headshot_url": p.get("headshot_url") or p.get("photo"),
            "news": news_by_player.get(p["slug"], [])[:5],
        }
        cards.append(card)
        if role:
            board_rows.append(card)
    # Player cards in alphabetical order by last name, then first name.
    cards.sort(key=lambda c: (last_name(c["name"]), c["name"].lower()))

    # Leaderboards
    shown = season if any_current else season - 1
    rows = [c for c in board_rows if c["stats_season"] == shown]

    def board(title, key, kind, qualify_key=None, low_best=False, fmt=fmt_avg, sort_key=None, data_kind="avg"):
        """Top 3. Everyone with stats counts (no qualifying minimums); a counting stat
        (HR, SB, IP, K) leaves out players at zero."""
        items = []
        for c in rows:
            src = (c["rec"] or {}).get(kind) or {}
            if kind == "hitting" and not (src.get("PA") or 0):
                continue
            if kind == "pitching" and not (src.get("outs") or 0):
                continue
            v = src.get(key)
            if v is None or (not qualify_key and not v):  # a board of zeros isn't a leaderboard
                continue
            q = True  # Eric: no qualifying minimums; everyone with stats counts
            items.append({"card": c, "value": v, "display": fmt(v), "qualified": q,
                          "sort": src.get(sort_key) if sort_key else v})
        items.sort(key=lambda x: (not x["qualified"], x["sort"] if low_best else -x["sort"]))
        return {"title": title, "rows": items[:3], "low_best": low_best, "kind": data_kind}

    fmt_ip = lambda v: "—" if v is None else f"{v:.1f}"
    offense = [board("Batting average", "BA", "hitting", "ba"),
               board("Home runs", "HR", "hitting", fmt=fmt_int, data_kind="int"),
               board("Slugging", "SLG", "hitting", "ba"),
               board("On-base %", "OBP", "hitting", "ba"),
               board("Stolen bases", "SB", "hitting", fmt=fmt_int, data_kind="int")]
    pitching = [board("Innings pitched", "IP", "pitching", fmt=fmt_ip, sort_key="outs", data_kind="ip"),
                board("ERA", "ERA", "pitching", "era", low_best=True, fmt=fmt_era, data_kind="era"),
                board("WHIP", "WHIP", "pitching", "era", low_best=True, fmt=fmt_era, data_kind="era"),
                board("Strikeouts", "SO", "pitching", fmt=fmt_int, data_kind="int")]
    # Categories with no data yet are left out rather than shown empty.
    board_groups = [g for g in [{"title": "Offense", "boards": [b for b in offense if b["rows"]]},
                                {"title": "Pitching", "boards": [b for b in pitching if b["rows"]]}] if g["boards"]]
    boards = [b for g in board_groups for b in g["boards"]]

    # Team cards
    team_cards = []
    for slug in teams_in_use:
        name = by_school_name.get(slug, slug)
        school = schools.get(name, {})
        games = games_for(slug)
        form, form_season = sch.record([g for g in games if g["date"] <= as_of.isoformat()])["last10_results"], season
        if not form:  # before opening day: how last season ended
            form, form_season = sch.record(games_for(slug, prev_sched))["last10_results"], season - 1
        team_cards.append({
            "form": form, "form_season": form_season, "form_final": form_season != season,
            "slug": slug, "name": name, "school": school, "colors": school.get("colors", ["#333", "#999"]),
            "x": (school.get("x_handle") or social.get(slug, {}).get("x") or "").lstrip("@") or None,
            "players": [c for c in cards if c["team"] == slug],
            "record": sch.record([g for g in games if g["date"] <= as_of.isoformat()]),
            "this_week": [view(g) for g in games if mon.isoformat() <= g["date"] <= sun.isoformat()],
            "last_week": [view(g) for g in games if last_mon.isoformat() <= g["date"] <= last_sun.isoformat()],
            "games": [view(g) for g in games],
            "next": (view(n) if (n := next_and_last(games, as_of)[0]) else None),
            "source": sched["teams"].get(slug, {}).get("source"),
            "source_url": sched["teams"].get(slug, {}).get("url"),
            "stale": sched["teams"].get(slug, {}).get("stale"),
            "rpi": next((t for t in (rpi_data.get("teams") or []) if t["team"] == name), None),
        })

    this_week = [view(g) for g in all_games if mon.isoformat() <= g["date"] <= sun.isoformat()]
    # Merge duplicate reunion games (both tracked teams list the same game)
    seen, strip = set(), []
    for g in this_week:
        key = (g["date"], frozenset({g["team_name"], g["opponent"]}))
        if g["reunion"] and key in seen:
            continue
        seen.add(key)
        strip.append(g)

    players_by_team = {}
    for c in cards:
        players_by_team.setdefault(c["team"], []).append(c["name"])

    # Tiny Tyson: one random honoree per build gets him on their card; the page script
    # can move him to any other honoree or honored news item on each visit.
    tt_pick = None  # chosen in the browser (site.js) so he moves around between visits

    team_cards.sort(key=lambda t: t["name"].lower())  # alphabetical by school

    # Score ticker: each team's last final score and next game, as short names.
    from .abbr import abbreviate
    abbr_extra = load_json(DATA / "abbreviations.json", {})
    ticker = []
    for t in sorted(team_cards, key=lambda t: t["name"]):
        me = t["school"].get("abbr") or abbreviate(t["name"], abbr_extra)
        nxt, last = next_and_last(games_for(t["slug"]), as_of)
        sep = lambda g: "@" if g["home_away"] == "away" else "vs"
        if last:
            ticker.append({"kind": "final", "team": me, "opp": abbreviate(last["opponent"], abbr_extra),
                           "us": last["score_us"], "them": last["score_them"], "result": last["result"],
                           "note": "F" + (f"/{m.group(1)}" if (m := re.search(r"(\d+)\s*inn", str(last.get("note") or ""))) else ""),
                           "day": date.fromisoformat(last["date"]).strftime("%-m/%-d"), "slug": t["slug"]})
        if nxt:
            lab = sch.central_label(nxt)
            ticker.append({"kind": "next", "team": me, "sep": sep(nxt), "opp": abbreviate(nxt["opponent"], abbr_extra),
                           "day": date.fromisoformat(nxt["date"]).strftime("%a %-m/%-d"),
                           "time": lab["ct"] if nxt["status"] == "scheduled" else nxt["status"].title(),
                           "win_pct": win_pct(nxt, odds),
                           "slug": t["slug"]})
        if not last and not nxt:
            ticker.append({"kind": "tba", "team": me, "slug": t["slug"]})

    travel = travel_stats()
    for c in cards:
        c["travel"] = travel_card(travel.get(normalize_name(c["name"])))

    now_ct = datetime.now(CENTRAL)
    ctx = {
        "ticker": ticker,
        "settings": settings, "season": season, "as_of": as_of, "state": state, "opener": opener,
        "updated": now_ct.strftime("%a %b %-d, %Y · %-I:%M %p CT"), "stats_season": shown,
        **next_updates(settings, now_ct),
        "cards": cards, "boards": boards, "board_groups": board_groups, "boards_count": len(rows), "team_cards": team_cards,
        "this_week": strip, "week_label": f"{mon.strftime('%b %-d')} – {sun.strftime('%b %-d')}",
        "news": news_data["items"],  # the whole archive; the page shows 25 at a time
        "news_page_size": settings.get("news_page_size", 25),
        "players_by_slug": {c["slug"]: c for c in cards}, "rpi": rpi_data, "tt_pick": tt_pick,
        "site_url": settings.get("site_url", ""), "fmt_avg": fmt_avg, "fmt_era": fmt_era, "fmt_int": fmt_int,
        "legends": (legends := legend_cards()),
        "travel": travel, "travel_hit_cols": TRAVEL_HIT, "travel_pit_cols": TRAVEL_PIT,
        # Players grid: coach card(s) sit in alphabetical order with the players (not on leaderboards).
        "grid": sorted([("player", c) for c in cards] + [("legend", lg) for lg in legends],
                       key=lambda kv: (last_name(kv[1]["name"]), kv[1]["name"].lower())),
        "test_mode": bool(os.environ.get("AS_OF") or os.environ.get("SEASON")),
    }

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "static").mkdir(parents=True)
    for f in (SRC / "static").iterdir():
        if f.is_dir():
            shutil.copytree(f, SITE / "static" / f.name)
        else:
            shutil.copy(f, SITE / "static" / f.name)

    env = Environment(loader=FileSystemLoader(SRC / "templates"), autoescape=select_autoescape(["html"]))
    # Cache-busting: browsers keep site.css/site.js for a while, so a new build that
    # changes them must use a new URL or visitors see the new page with the old styles.
    import hashlib
    env.globals["asset_v"] = hashlib.sha1(b"".join(
        (SRC / "static" / f).read_bytes() for f in ("site.css", "site.js"))).hexdigest()[:10]
    env.filters["avg"] = fmt_avg
    env.filters["era"] = fmt_era
    env.filters["int"] = fmt_int
    env.filters["newsdate"] = lambda s: datetime.fromisoformat(s).astimezone(CENTRAL).strftime("%b %-d, %Y") if s else ""

    (SITE / "index.html").write_text(env.get_template("index.html").render(**ctx, page="home", root=""))
    (SITE / "calendar.html").write_text(env.get_template("calendar.html").render(**ctx, page="calendar", root=""))
    (SITE / "cheetahnooga.html").write_text(
        env.get_template("cheetahnooga.html").render(**ctx, page="cheetahnooga", root=""))
    for t in team_cards:
        (SITE / "teams").mkdir(exist_ok=True)
        (SITE / "teams" / f"{t['slug']}.html").write_text(
            env.get_template("team.html").render(**ctx, team=t, page="team", root="../"))
    for lg in ctx["legends"]:
        (SITE / "players").mkdir(exist_ok=True)
        (SITE / "players" / f"{lg['slug']}.html").write_text(
            env.get_template("legend.html").render(**ctx, lg=lg, page="player", root="../"))
    for c in cards:
        (SITE / "players").mkdir(exist_ok=True)
        (SITE / "players" / f"{c['slug']}.html").write_text(
            env.get_template("player.html").render(**ctx, card=c, page="player", root="../",
                                                   travel_rows=ctx["travel"].get(normalize_name(c["name"])),
                                                   team=next(t for t in team_cards if t["slug"] == c["team"])))

    from . import illinois
    il_rows = illinois.rows(season)
    (SITE / "illinois.html").write_text(env.get_template("illinois.html").render(
        **ctx, rows=il_rows, page="illinois", root=""))

    seq_path = DATA / "calendar-sequence.json"
    seq_store = load_json(seq_path, {})
    write_ics(SITE / "calendar" / "all.ics", "Cheetahs Alumni — all games", all_games, players_by_team,
              team_names, seq_store)
    for t in team_cards:
        write_ics(SITE / "calendar" / f"{t['slug']}.ics", f"{t['name']} softball (Cheetahs Alumni)",
                  games_for(t["slug"]), players_by_team, team_names, seq_store)
    if not ctx["test_mode"]:
        save_json(seq_path, seq_store)
    (SITE / ".nojekyll").write_text("")
    log.append(f"site: Illinois Players page with {len(il_rows)} players, "
               f"{sum(1 for r in il_rows if r['rec'])} with stats")
    log.append(f"site: built {len(cards)} player cards, {len(team_cards)} team cards, "
               f"{len(ctx['news'])} news items, {len(all_games)} games in calendars")
