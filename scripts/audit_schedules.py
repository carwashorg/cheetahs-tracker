"""Temporary audit: for every school, fetch the pages the schedule chain reads for a
season, plus the school's default schedule page, and record what each page really holds.
Read-only; writes reports/audit/ and raw pages to audit-raw/."""
import collections, json, re, sys
from pathlib import Path
sys.path.insert(0, ".")
from bs4 import BeautifulSoup
from tracker import fetch, nuxt, schedule
from tracker.util import load_json

SEASON = 2027
out_dir = Path("reports/audit"); out_dir.mkdir(parents=True, exist_ok=True)
raw_dir = Path("audit-raw"); raw_dir.mkdir(exist_ok=True)
schools = load_json("data/schools.json")
report = {}

def season_strings(html):
    found = collections.Counter()
    data = nuxt.page_data(html)
    if data is not None:
        for d in nuxt.walk(data):
            for k in ("title", "name", "season", "year", "label"):
                v = d.get(k)
                if isinstance(v, (str, int)) and re.search(r"\b20\d\d\b", str(v)) and len(str(v)) < 80:
                    found[f"{k}={v}"] += 1
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select("h1, h2, select option[selected], .sidearm-schedule-title, .schedule-title, [class*=season] option[selected]"):
        t = " ".join(tag.get_text(" ", strip=True).split())
        if re.search(r"20\d\d", t) and len(t) < 100:
            found[f"{tag.name}:{t}"] += 1
    return [k for k, _ in found.most_common(15)]

def summarize(label, url, school, season):
    row = {"label": label, "url": url}
    try:
        page = fetch.get(url, use_cache=False)
    except fetch.FetchError as exc:
        row["error"] = str(exc); return row
    row["final_url"] = page.url
    m = re.search(r"<title>(.*?)</title>", page.text, re.S | re.I)
    row["title"] = " ".join(m.group(1).split()) if m else None
    row["season_strings"] = season_strings(page.text)
    fname = re.sub(r"[^a-z0-9]+", "-", f"{school['slug']}-{label}-{season}".lower()) + ".html"
    (raw_dir / fname).write_text(page.text); row["raw"] = fname
    for name, fn in (("nextgen", schedule.parse_nextgen), ("presto", schedule.parse_presto), ("table", schedule.parse_table)):
        try:
            g = fn(page.text, school, school["slug"], season, page.url)
        except Exception as exc:  # noqa
            g = None; row[f"{name}_error"] = repr(exc)
        if g:
            row["parser"] = name
            row["games"] = len(g)
            row["with_results"] = sum(1 for x in g if x.get("result"))
            row["first"] = [f"{x['date']} {x['home_away']} {x['opponent']} @ {x['location']}" for x in g[:4]]
            row["last"] = [f"{x['date']} {x['home_away']} {x['opponent']} @ {x['location']}" for x in g[-3:]]
            row["home_locations"] = collections.Counter(x["location"] for x in g if x["home_away"] == "home").most_common(3)
            row["opponents"] = sorted({x["opponent"] for x in g})[:60]
            row["wrong_season_check"] = schedule._wrong_season(page.text, g, season, school)
            break
    return row

for name, school in schools.items():
    rows = []
    for label, url in schedule.schedule_urls(school, SEASON):
        rows.append(summarize(label, url, school, SEASON))
    base = school["schedule_url"].split("{")[0].rstrip("/")
    if school.get("platform") != "presto":
        rows.append(summarize("Default schedule page (no season in URL)", base, school, SEASON))
    rows.append(summarize("2026 schedule page", schedule.schedule_urls(school, 2026)[0][1], school, 2026))
    report[name] = rows
    print(name, [(r["label"], r.get("games"), r.get("error")) for r in rows], flush=True)

(out_dir / "schedule-audit.json").write_text(json.dumps(report, indent=1))
