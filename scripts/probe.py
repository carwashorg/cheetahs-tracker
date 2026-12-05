"""Temporary: describe the structure of source pages so adapters can be written."""
import re, sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from tracker import fetch

OUT = Path("probe"); OUT.mkdir(exist_ok=True)
KEY = re.compile(r"\.ics|webcal|calendar|stats|schedule|rss|boxscore|box-score|rpi|ranking|api", re.I)

def nuxt_inventory(text, pattern):
    from tracker import nuxt
    data = nuxt.page_data(text)
    if data is None:
        return ["NUXT none"]
    rx = re.compile(pattern, re.I)
    out, seen = [], set()
    for d in nuxt.walk(data):
        if any(rx.search(str(k)) for k in d):
            ks = tuple(sorted(map(str, d)))
            if ks in seen:
                continue
            seen.add(ks)
            out.append("NUXTKEYS " + ", ".join(ks)[:800])
            out.append("NUXTSAMPLE " + json.dumps(d, default=str)[:2500])
            if len(seen) >= 8:
                break
    return out or ["NUXT no match"]

def nuxt_paths(text, pattern):
    from tracker import nuxt
    data = nuxt.page_data(text)
    if data is None:
        return ["NUXT none"]
    rx = re.compile(pattern, re.I)
    out, seen, stack = [], set(), [(data, "")]
    while stack and len(out) < 40:
        cur, path = stack.pop()
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        if isinstance(cur, dict):
            if any(rx.search(str(k)) for k in cur):
                out.append(f"PATH {path} name={cur.get('playerName') or cur.get('title') or cur.get('name')}")
                continue
            for k, v in cur.items():
                if isinstance(v, (dict, list)):
                    stack.append((v, f"{path}.{k}"))
        elif isinstance(cur, list):
            for i, v in enumerate(cur[:60]):
                if isinstance(v, (dict, list)):
                    stack.append((v, f"{path}[{i}]"))
    return out

def describe(url):
    pattern = None
    if "#nuxt=" in url:
        url, pattern = url.split("#nuxt=", 1)
    lines = [f"URL {url}"]
    try:
        p = fetch.get(url)
    except fetch.FetchError as e:
        return lines + [f"ERROR {e}"]
    lines.append(f"FINAL {p.url} len={len(p.text)}")
    if pattern and pattern.startswith("PATH:"):
        lines += nuxt_paths(p.text, pattern[5:])
    elif pattern:
        lines += nuxt_inventory(p.text, pattern)
    if "#options" in url or "ncaa.com" in url:
        s0 = BeautifulSoup(p.text, "html.parser")
        for o in s0.find_all("option")[:60]:
            lines.append(f"OPTION {o.get('value')} :: {o.get_text(strip=True)}")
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
    name = re.sub(r"#.*", "", u)
    name = re.sub(r"[^a-z0-9]+", "_", name.lower().split("//", 1)[-1])[:90]
    (OUT / f"{name}.txt").write_text("\n".join(describe(u)) + "\n")
    print("done", u)
