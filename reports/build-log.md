# Build log

Started Sat Dec 5, 2026 1:29 PM CT, finished 1:37 PM CT. Mode: full. Season: 2026.

- mode full, season 2026
- roster check: ok
- ERROR in schedules:

```
Traceback (most recent call last):
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/scripts/build.py", line 162, in stage
    return fn(*a, **kw)
           ^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/scripts/build.py", line 89, in refresh_schedules
    res = schedule.team_schedule(school_name, school, season, log)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/tracker/schedule.py", line 264, in team_schedule
    games = parse_nextgen(page.text, school, slug, season, page.url) \
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/tracker/schedule.py", line 177, in parse_nextgen
    boxscore_url=urljoin(base_url, box) if box else "",
                 ^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/urllib/parse.py", line 567, in urljoin
    base, url, _coerce_result = _coerce_args(base, url)
                                ^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/urllib/parse.py", line 130, in _coerce_args
    raise TypeError("Cannot mix str and non-str arguments")
TypeError: Cannot mix str and non-str arguments
```
- stats South Carolina 2026: School athletics site failed: no player stats recognized on https://gamecocksonline.com/sports/softball/cumestats/season/2026/
- stats South Carolina 2026: Conference website failed: no Sidearm conference stats site configured
- stats Georgia Tech 2026: School athletics site failed: https://ramblinwreck.com/sports/w-softbl/stats/season/2025/ returned HTTP 404
- stats Georgia Tech 2026: Conference website failed: no player stats recognized on https://theacc.com/teamstats.aspx?path=softball&year=2026&school=gtech
- stats Northwestern 2026: School athletics site failed: no player stats recognized on https://nusports.com/sports/softball/stats/season/2026
- stats Northwestern 2026: Conference website failed: no player stats recognized on https://bigten.org/teamstats.aspx?path=softball&year=2026&school=nu
- stats Creighton 2026: using School athletics site (https://gocreighton.com/sports/softball/stats/2026)
- stats Creighton 2026: Conference website failed: no player stats recognized on https://www.bigeast.com/teamstats.aspx?path=softball&year=2026&school=creighton
- stats Cal Poly 2026: using School athletics site (https://gopoly.com/sports/softball/stats/2026)
- stats Cal Poly 2026: Conference website failed: no player stats recognized on https://bigwest.org/teamstats.aspx?path=softball&year=2026&school=calpoly
- stats Akron 2026: using School athletics site (https://gozips.com/sports/softball/stats/2026)
- stats Akron 2026: Conference website failed: no player stats recognized on https://getsomemaction.com/teamstats.aspx?path=softball&year=2026&school=ua
- stats Penn 2026: using School athletics site (https://pennathletics.com/sports/softball/stats/2026)
- stats Penn 2026: Conference website failed: no player stats recognized on https://ivyleague.com/teamstats.aspx?path=softball&year=2026&school=penn
- stats South Carolina 2025: School athletics site failed: no player stats recognized on https://gamecocksonline.com/sports/softball/cumestats/season/2025/
- stats South Carolina 2025: Conference website failed: no Sidearm conference stats site configured
- stats Georgia Tech 2025: School athletics site failed: https://ramblinwreck.com/sports/w-softbl/stats/season/2024/ returned HTTP 404
- stats Georgia Tech 2025: Conference website failed: no player stats recognized on https://theacc.com/teamstats.aspx?path=softball&year=2025&school=gtech
- stats Northwestern 2025: School athletics site failed: no player stats recognized on https://nusports.com/sports/softball/stats/season/2025
- stats Northwestern 2025: Conference website failed: no player stats recognized on https://bigten.org/teamstats.aspx?path=softball&year=2025&school=nu
- stats Creighton 2025: using School athletics site (https://gocreighton.com/sports/softball/stats/2025)
- stats Cal Poly 2025: using School athletics site (https://gopoly.com/sports/softball/stats/2025)
- stats Akron 2025: using School athletics site (https://gozips.com/sports/softball/stats/2025)
- stats Penn 2025: using School athletics site (https://pennathletics.com/sports/softball/stats/2025)
- ERROR in last season schedules:

```
Traceback (most recent call last):
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/scripts/build.py", line 162, in stage
    return fn(*a, **kw)
           ^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/scripts/build.py", line 89, in refresh_schedules
    res = schedule.team_schedule(school_name, school, season, log)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/tracker/schedule.py", line 264, in team_schedule
    games = parse_nextgen(page.text, school, slug, season, page.url) \
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/cheetahs-tracker/cheetahs-tracker/tracker/schedule.py", line 177, in parse_nextgen
    boxscore_url=urljoin(base_url, box) if box else "",
                 ^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/urllib/parse.py", line 567, in urljoin
    base, url, _coerce_result = _coerce_args(base, url)
                                ^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/urllib/parse.py", line 130, in _coerce_args
    raise TypeError("Cannot mix str and non-str arguments")
TypeError: Cannot mix str and non-str arguments
```
- news South Carolina: read news page https://gamecocksonline.com/sports/softball/news/
- news Georgia Tech: read news page https://ramblinwreck.com/sports/w-softbl/news/
- news ACC: read conference RSS
- news Northwestern: read RSS https://nusports.com/rss?path=softball
- news Northwestern: read news page https://nusports.com/sports/softball/news
- news Big Ten: read conference RSS
- news Creighton: read RSS https://gocreighton.com/rss?path=softball
- news Creighton: news page failed: https://gocreighton.com/sports/softball/news returned HTTP 404
- news Big East: read conference RSS
- news Cal Poly: read RSS https://gopoly.com/rss?path=softball
- news Cal Poly: news page failed: https://gopoly.com/sports/softball/news returned HTTP 404
- news Big West: read conference RSS
- news Akron: read RSS https://gozips.com/rss?path=softball
- news Akron: news page failed: https://gozips.com/sports/softball/news returned HTTP 404
- news MAC: read conference RSS
- news Penn: read RSS https://pennathletics.com/rss?path=softball
- news Penn: news page failed: https://pennathletics.com/sports/softball/news returned HTTP 404
- news Ivy League: read conference RSS
- news: 164 articles checked, 2 mention tracked players
- rpi: using NCAA (308 teams)
- rpi: table does not match this season's games yet; treating RPI as not released
- site: built 8 player cards, 7 team cards, 2 news items, 0 games in calendars
