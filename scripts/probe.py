"""Temporary: describe the structure of source pages so adapters can be written."""
import re, sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from tracker import fetch

OUT = Path("probe"); OUT.mkdir(exist_ok=True)
KEY = re.compile(r"\.ics|webcal|calendar|stats|schedule|rss|boxscore|box-score|rpi|ranking|api", re.I)

def describe(url):
    lines = [f"URL {url}"]
    try:
        p = fetch.get(url)
    except fetch.FetchError as e:
        import requests
        try:
            r = requests.get(url, headers={"User-Agent": fetch.USER_AGENT}, timeout=30)
            lines += [f"RAW status={r.status_code} headers={dict(r.headers)}", r.text[:1500]]
        except Exception as x:
            lines.append(f"RAW error {x}")
        return lines + [f"ERROR {e}"]
    lines.append(f"FINAL {p.url} len={len(p.text)}")
    raw = OUT / "raw"; raw.mkdir(exist_ok=True)
    (raw / (re.sub(r"[^a-z0-9]+", "_", url.lower().split("//", 1)[-1])[:90] + ".html")).write_text(p.text)
    if p.text.lstrip().startswith("<?xml") or "<rss" in p.text[:500]:
        return lines + ["XML", p.text[:6000]]
    if p.text.lstrip().startswith("BEGIN:VCALENDAR"):
        return lines + ["ICS", p.text[:5000]]
    s = BeautifulSoup(p.text, "html.parser")
    lines.append("TITLE " + (s.title.get_text(strip=True) if s.title else ""))
    for i, t in enumerate(s.find_all("table")[:14]):
        hdr = [c.get_text(" ", strip=True) for c in (t.find("tr").find_all(["th", "td"]) if t.find("tr") else [])]
        lines.append(f"TABLE {i} id={t.get('id')} class={t.get('class')} caption={t.caption.get_text(' ',strip=True) if t.caption else None}")
        lines.append("  HDR " + " | ".join(hdr)[:500])
        for r in t.find_all("tr")[1:4]:
            lines.append("  ROW " + " | ".join(c.get_text(" ", strip=True) for c in r.find_all(["th", "td"]))[:500])
            a = r.find("a", href=True)
            if a: lines.append("  LINK " + a["href"])
    seen = set()
    for a in s.find_all("a", href=True):
        h = a["href"]
        if KEY.search(h) and h not in seen and len(seen) < 70:
            seen.add(h); lines.append(f"A {h} :: {a.get_text(' ', strip=True)[:60]}")
    for sc in s.find_all("script"):
        txt = sc.string or ""
        if len(txt) > 2000 and ("{" in txt[:200] or "__NUXT" in txt[:200] or sc.get("type") == "application/json"):
            lines.append(f"SCRIPT type={sc.get('type')} id={sc.get('id')} len={len(txt)} :: {txt[:400]}")
    # schedule-like items
    for el in s.select("[class*=schedule-game], [class*=schedule-event], [class*=s-game-card], li.sidearm-schedule-game")[:4]:
        lines.append("GAME " + re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:400])
        lines.append("GAMEHTML " + re.sub(r"\s+", " ", str(el))[:1500])
    return lines

urls = [u.strip() for u in Path(sys.argv[1]).read_text().splitlines() if u.strip() and not u.startswith("#")]
for u in urls:
    name = re.sub(r"[^a-z0-9]+", "_", u.lower().split("//", 1)[-1])[:90]
    (OUT / f"{name}.txt").write_text("\n".join(describe(u)) + "\n")
    print("done", u)
