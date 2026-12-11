# Cheetahs Alumni Tracker

A fan website that follows Chicago Cheetahs Connolly 18U players at the next level, through their college softball careers. It has player cards, leaderboards, news, team schedules and records, rankings, and calendar feeds you can subscribe to.

- **The website:** https://carwashorg.github.io/cheetahs-tracker/
- **Add games to your calendar:** https://carwashorg.github.io/cheetahs-tracker/calendar.html
- **The full plan:** [SPEC.md](SPEC.md)

The site updates itself. You don't need to do anything during the season.

## When it updates

| What | When | What it does |
|---|---|---|
| Weekly refresh | Monday evenings, Feb 1 to Jun 15 | Everything: rosters, stats, schedules, news, rankings |
| Weekly refresh | Monday evenings, Jan 1 to Jan 31 | Schedules only, so calendars fill in before opening day |
| Daily refresh | Every morning about 6 am Central, Jan 1 to Jun 15 | Schedules, final scores, the score ticker and calendars |
| Monthly refresh | First Monday evening of each month, Jun 16 to Dec 31 | Rosters, schedules and news. No stats, since fall games don't count. Last season's stats stay up. |

Each refresh saves the new data in this repository and republishes the website. Scores aren't live: a game played Saturday afternoon shows up after Sunday morning's refresh (or sooner if you click "Run now").

The top of every page shows when it was last updated and when the next scheduled update will happen, worked out from the table above. "Next stats update" appears when the next stats refresh comes later than the next update of any kind.

Every weekly and monthly run also saves a small note (`data/last-refresh.json`). That keeps the repository active, because GitHub pauses scheduled runs on a repository that goes 60 days without a change. GitHub can start a scheduled run a little late, so the times say "about".

### Refresh right now ("Run now")

1. Open the **Actions** tab at the top of this page on GitHub.
2. Click **Weekly refresh** on the left.
3. Click **Run workflow**, keep "full", then click the green **Run workflow** button.

It takes about 10 to 15 minutes. A manual run works any time of year. Outside Feb 1 to Jun 15, "full" skips stats and runs like the monthly refresh.

## Add a player

All players are listed in [`data/players.json`](data/players.json). Each player is one block:

```json
{
  "name": "Hannah Wulf",
  "school": "South Carolina",
  "division": "D1",
  "roster_url": "",
  "aliases": [],
  "news_keywords": ["South Carolina softball", "Gamecocks"],
  "active": true
}
```

1. Open [`data/players.json`](data/players.json) on GitHub and click the pencil icon (Edit).
2. Copy one whole block, from `{` to `}`, and paste it after the last one. Put a comma between blocks, and no comma after the last block.
3. Change the name, school and keywords. The school must match a name in [`data/schools.json`](data/schools.json) exactly (for example "Cal Poly" or "Penn").
4. Click **Commit changes**.
5. Do "Run now" above. Her card appears when it finishes.

What the other lines mean:

- **aliases**: other spellings the school uses, such as `["Sammy Lehnherr"]`. Use `[]` if there are none.
- **active**: `true` shows her. `false` hides her but keeps her history.
- **photo**: optional. A photo kept in this repository, for a player whose school hasn't posted a roster photo. Put the image in `site_src/static/photos/` and set `"photo": "static/photos/her-name.jpg"`. Makayla Van Dinther has one. The official roster photo replaces it as soon as the school posts one.
- **throwbacks**: optional. Childhood or travel-ball photos that open when someone taps her card photo (a 📷 next to her name marks cards that have them, and opens them too). Put each image in `site_src/static/throwbacks/` and list them in order, with an optional caption:
  `"throwbacks": [{"photo": "static/throwbacks/her-name-1.jpg", "caption": "10U, first season pitching"}]`. With more than one, the gallery gets arrows. Ask the player's family before adding photos of her.
- **overrides**: optional. It fixes a roster detail the school's website has wrong. Sammy Lehnherr has one: Akron's site still shows its 2026 roster, so her class is set to Sophomore. It stops applying once Akron posts its 2027 roster.

**A player at a new school:** the school also needs a block in `data/schools.json` with its website links. That takes some technical setup. Ask whoever maintains the code, or open an issue on GitHub.

### Checking that a player was found

After a refresh, open [`reports/roster-check.md`](reports/roster-check.md). Each player is marked ✅ on roster, ⚠️ possible match (similar name), ❌ not on roster, or ⛔ page couldn't be read. If a player isn't on her listed school's roster (for example after a transfer), she's flagged. The site never guesses a different school. Change her `school` yourself.

## When something breaks

- **You'll get an email from GitHub** if a refresh fails. Click the link in the email, or open the **Actions** tab and click the run with the red ❌.
- **The site keeps the last good data** when a source can't be read. Cards then show an "as of" date.
- **What happened on the last refresh:** [`reports/build-log.md`](reports/build-log.md). It lists every website that was read and which backup source was used.
- **A common cause:** a school redesigns its website. The log names the school and the page. That needs a code fix.

## Where the data comes from

| Data | First choice | Backup |
|---|---|---|
| Stats | The school's athletics website | The conference website's stats tables, then [collegesoftball.app](https://collegesoftball.app) (Division I only; see below) |
| Schedules and scores | The school's schedule page | The same school's grid schedule (some sites only) |
| News | School and conference news feeds and news pages | Then four national softball outlets: Softball America, D1Softball, Softball on SI and ESPN (see "News" below) |
| Rankings | NCAA.com official RPI | WarrenNolan.com RPI; before the NCAA releases RPI (mid-March), the national top-25 poll from NCAA.com |
| Photos | The school's official roster page | Initials |
| Win odds for upcoming games | [PEAR Ratings](https://pearatings.com/csoft/d1) (needs the `PEAR_API_KEY` secret; see below) | None. Without it, the site just shows no odds |
| Team X (Twitter) link | The X link the school posts on its own softball pages | None, or add one by hand (below) |

The tracker is a polite visitor. It names itself, waits 2 seconds between pages on the same site (longer if the site asks, like D1Softball's 10 seconds), follows each site's robots rules, and never gets around logins, paywalls or "are you a robot" checks. If every source is blocked, the site keeps the last good data and shows its "as of" date.

Known limits:

- **Junior colleges (NJCAA)** work a bit differently. McLennan and Rock Valley are junior colleges:
  - Their schedules and results come from the school site, like everyone else. Exhibitions against four-year schools show on the schedule, but don't count in the record.
  - Stats come from the school's own athletics site, like everyone else. The NJCAA and regional stats sites block automated readers, so they aren't used.
  - If a school's site is blocking the tracker, the player's card says "School currently blocking this application from webpages. Will continue to retry." If the school hasn't posted stats, the card says so. Either way, the tracker keeps trying on every refresh.
  - The RPI and Top 25 are NCAA Division I rankings, so they apply only to D-I teams. Junior-college and Division II teams (like UW-Parkside) simply show no rank, with no label. Their players' stats count on every leaderboard, like everyone else's. To mark a school this way, set `"rpi": false` for it in `data/schools.json`.
  - To add a junior college, copy the McLennan or Rock Valley entry in `data/schools.json` and keep `"junior_college": true` and `"rpi": false`.
  - McLennan's site now shows automated readers an "are you a robot" check, and the tracker never gets around those. The site has McLennan's roster and 2027 schedule from Dec 5, 2026, when the site let the tracker in. Updates resume by themselves if McLennan lifts the check. Until then, the build log says "asked for a robot check," and the team keeps its last good copy.

- **collegesoftball.app is the last-resort stats backup.** It's an independent fan site that republishes every Division I school's official stats, one page per player. The tracker reads it only when both the school's site and the conference site fail (South Carolina's own stats page can't be read automatically, for example), and only the pages of our own players. It doesn't cover Division II or junior colleges, so it's never used for them. It doesn't need a key. A player card that got its numbers there says "Source: collegesoftball.app" and links to her page on that site. It only uses numbers labeled with the season being shown, so it never shows last year's numbers as this year's. To stop using it for a school, remove `diamondiq_slug` from that school in `data/schools.json`. To add it for a new D-I school, set `diamondiq_slug` to the end of the school's address on that site (UIC's page is collegesoftball.app/team/ill-chicago, so its slug is `ill-chicago`).
- **Google News isn't used.** Google's robots rules ask automated readers to stay out of its news search. News comes from school, conference and national softball sites instead.
- **NCAA's stats site** (stats.ncaa.org) blocks automated readers, so it can't be a backup.
- **X (Twitter) is a link, not a feed.** X charges for its API and blocks automated readers, so the site doesn't show posts from X. Each team card has a "Follow on X" link to the team's official softball account, but only when the school links that account on its own softball pages. That way the site never guesses a handle. To add or fix one, put `"x_handle": "PennSoftball"` (for example) under the school in [`data/schools.json`](data/schools.json). That always wins.
- **Home or neutral?** A "vs." game in the school's home city is a home game. If a team plays home games somewhere else, list the place under `home_venues` for that school in `data/schools.json`. Northwestern has "Rosemont" because its 2026 home series were played at The Ballpark at Rosemont. Penn has "Penn Park".
- **Conference records** show for teams whose schedule page marks conference games. That covers most schools. Georgia Tech's and Northwestern's pages don't mark them, so their conference record shows "—".
- **Next season's schedule** shows as soon as a school posts it. If a school's page for the new season still shows last year's games, the site ignores that page rather than relabel old games. It also checks that the page really is that school's: the page title must name the school, and its home games must be in the school's home town (or a listed home park). A page that fails is skipped, and so is a saved copy that fails. Sidearm's "text-only" schedule pages aren't used at all, because in December 2026 they sometimes showed a different school's schedule (Akron's showed Kansas's).
- **News summaries are written by the site** from facts (who, which school, which source). Article text is never copied. Only articles that name the player and mention softball, her school, team or conference are kept. On the national softball sites, where every page says "softball," the article must name her school, team or conference.

## News

Every weekly (and monthly) refresh checks, in this order: school news feeds and pages, conference honors feeds, then the four national softball outlets:

| Outlet | How the tracker reads it |
|---|---|
| Softball America (on3.com/softball) | It has no feed or search open to automated readers, so the tracker reads its softball page and checks each story for player names. Members-only (On3+) stories keep only the headline and link, with a summary from what anyone can see. If On3 ever shows an "are you a robot" check, this source is skipped and the build log says so. |
| D1Softball | Its news feed, plus the feed of stories tagged with each player's name. Many stories are members-only: those show the headline and link, marked "Members-only article." D1Softball asks robots to wait 10 seconds between pages, so this part of the refresh takes a few minutes. |
| Softball on SI | Its softball news feed. |
| ESPN | ESPN's college softball news list and its site search, by player name. (The address espn.com/college-softball currently shows "page not found", so the tracker reads the list that feeds ESPN's own pages.) |

**The archive keeps everything.** Every story ever found stays in [`data/news.json`](data/news.json). The News box shows the newest 25, with a **Load more** button for 25 more. The player buttons above it filter the list, also 25 at a time.

**One-time backfill.** In December 2026 every source was searched back to November 1, 2025 (so National Signing Day is included), for every tracked player, including high school, travel ball and commitment news for the freshmen. For that search the tracker also read each national outlet's full archive for the year (Softball America's and SI's article lists, and D1Softball's site search). Stories from local papers found by a person searching the web (Daily Herald, Kane County Chronicle, The Record) were checked by hand and added too. To run the backfill again, open **Actions → News backfill (one-time) → Run workflow**, pick a start date and leave "sources" blank for all of them. It only adds stories; it never removes any.

## The fun parts

- **🔥 Hot week** shows on a player card when her last week was strong. For a hitter that's .400 or better with at least 6 at-bats and an extra-base hit. For a pitcher it's 7+ innings with an ERA of 2.00 or lower.
- **Score ticker** runs across the top of every page, like a TV sports crawl. For each team it shows the last final score and the next game (date and Central time), with short team names. It stops moving while you hover over or tap it, and stays still for anyone whose device is set to reduce motion. Short names for opponents come from a built-in list. To fix one, add it to [`data/abbreviations.json`](data/abbreviations.json), like `{"Indian Hills Community College": "IHCC"}`. Tracked schools use `abbr` in `data/schools.json`.
- **🐆 Cheetahs reunion** marks any game between two tracked teams.
- **Tiny Tyson**, a piece of Cheetahs history, pops up on one standout card or news story each time the page loads. He picks at random from everything that qualifies:
  - **Season:** a qualified hitter batting .400+ or with a 1.200+ OPS; 15+ home runs; a qualified pitcher with an ERA of 1.50 or lower or a WHIP of 0.90 or lower.
  - **Week:** 2+ home runs, or .500+ with at least 8 at-bats; a pitcher with 10+ innings and no more than 1 earned run.
  - **News:** a headline naming an honor (Player, Pitcher or Freshman of the Week or Year; All-American; All-Conference; no-hitter; perfect game; walk-off; grand slam; record).
  - Hover over or tap him to see why he showed up. There's also a tiny Tiny Tyson hiding in the page footer.
- **Cheetahnooga highlights.** The "Built by Cheetah-nooga. IYKYK." link at the bottom of the home and Illinois Players pages opens the Cheetahnooga page. Press the big "Watch Cheetahnooga highlights" button and the highlights video plays right there, full width (it fits phones too). The video address is in [`site_src/templates/cheetahnooga.html`](site_src/templates/cheetahnooga.html) if it ever needs changing.
- **Legend cards** for coaches sit among the player cards (gold border, "Cheetahs legend" badge) but never count on the leaderboards or refresh. Coach Mary Connolly shows her real DePaul career. Coach Angel Vazquez of the CPD Yankees (Chicago Park District) is just for fun: his card (shortstop for the CPD Yankees) uses Alex Rodriguez's best four straight seasons (2000 to 2003, picked because they top every other four-year stretch in both WAR and OPS on Baseball-Reference). His stats page opens with "Stats reflect what it seemed like, not what was recorded." Legend cards live in [`data/legends.json`](data/legends.json), with their stats as spreadsheets in [`data/legends/`](data/legends/).
- **Cheetahs travel ball (before college)** keeps travel and college apart. On each player card, college stats sit under a "College" tag and travel totals (summer 2023 through summer 2026, counting the fall, winter and spring seasons in between) sit below under a gold "🐆 Cheetahs travel" tag. The player's own page shows the travel numbers summer by summer. Nothing shows until her travel numbers are filled in. The numbers come from GameChanger and are typed in by hand into two spreadsheets: [`data/travel/hitting.csv`](data/travel/hitting.csv) and [`data/travel/pitching.csv`](data/travel/pitching.csv). There's one row per player per season (for example "Fall 2023" or "Summer 2024"), with a Team column for which Cheetahs team she played on. Rows left blank are skipped. These numbers never count on the college leaderboards, never trigger Tiny Tyson, and never change during the automatic refreshes.
- **Leaderboards** show the top 3 in each category. Offense: batting average, home runs, slugging, on-base percentage and stolen bases. Pitching: innings pitched, ERA, WHIP and strikeouts. A category with no numbers yet is hidden.
- **No qualifying minimums:** everyone with stats counts on every board.
- **Player cards** are in alphabetical order by last name.
- **One-line season summary** on each player card that has stats, written from her numbers, like "Karina hit .188 with 20 stolen bases and 13 runs scored in 41 games in 2026." It picks her best counting stats (home runs, RBI, stolen bases, runs). Pitchers get record, ERA, strikeouts and innings. Two-way players get both.
- **Win odds** for upcoming games, from [PEAR Ratings](https://pearatings.com/csoft/d1), a college softball ratings site. Each team card says "Next: Thu 2/11 vs. Ole Miss · 62% to win", the score ticker adds the same percentage to each team's next game, and every upcoming game in a schedule list gets a small "62% to win" tag. They cover Division I and Division II teams (including UW-Parkside). PEAR doesn't rate junior colleges, so McLennan and Rock Valley never show odds. The odds update with every refresh, daily from Jan 1 to Jun 15. Expect them to show up close to opening day, once PEAR posts its 2027 projections. PEAR spells a few opponents differently from the school sites. When it does, and the team plays twice that day, that game shows no odds rather than a guess. The build log has a line for each team, like "win odds Georgia Tech: 40 of 48 upcoming games matched". If one of our own schools matches nothing, add `"pear_name"` to it in `data/schools.json` with PEAR's spelling of the name.
- **Last 10 strip** on each team card and team page: the last 10 results as green W and red L boxes, oldest on the left. Before opening day it shows how last season ended ("How 2026 ended") until the first game of the new season is final.

## Which season is shown

[`data/settings.json`](data/settings.json) has `"season": "auto"`. From August on, the site shows the upcoming season. Nothing needs to be cleared when a new season starts. Leaderboards show last season's final stats until the first refresh that finds new-season stats, then switch to the new season. Each returning player's card shows her last-season final line, labeled "final", until she plays her first game of the new season. Old seasons stay saved in `data/stats/`. Freshmen never show a "last season" line, because some schools (UIC, for one) post fall exhibition stats under the previous year, and those don't count. Freshmen get a "College debut coming" card until their first game. To pin a season, change `"auto"` to a year like `2027`.

## Publishing (one-time setup)

The website is published by GitHub Pages from the workflows in this repository. In **Settings → Pages**, "Source" must be set to **GitHub Actions**. That's set once and never changes.

## No passwords or keys

Everything except the win odds comes from public web pages. The win odds need one key, from PEAR Ratings. It lives only in GitHub, under **Settings → Secrets and variables → Actions**, as a secret named `PEAR_API_KEY`. The daily and weekly refreshes pass it to PEAR and never print it. No key should ever be put in a file in this repository.

- **To replace the key:** open that page, click the pencil next to `PEAR_API_KEY`, paste the new key and save. The next refresh uses it.
- **To turn win odds off:** delete the secret. The site keeps the odds it last saved until the next refresh that reads PEAR, then shows none. To clear them right away, also delete the files in `data/odds/`.
- **Usage:** each refresh makes about 2 calls to PEAR (one for Division I, one for Division II). That's around 100 a month in season, well under the free plan's 1,000.

## For whoever maintains the code

- Python 3.12. `pip install -r requirements.txt`.
- `python scripts/build.py` runs a full refresh. Add `--schedule` for schedules only, or `--render` to rebuild the site from saved data with no web requests. The site is written to `site/`.
- Test settings (environment variables): `SEASON=2026`, `AS_OF=2026-04-20` (pretend date for "this week"), `TRACKER_BLOCK_DOMAINS=gopoly.com` (block a site to test the backups), `SKIP_ROSTER_CHECK=1`.
- `scripts/check_window.py full|schedule` is the season-date check. Use `PRETEND_DATE=2026-08-01` to test it. The Weekly refresh workflow's "pretend date" box does the same.
- Code layout: `tracker/fetch.py` (polite cached fetching), `tracker/rosters.py`, `tracker/stats.py`, `tracker/schedule.py`, `tracker/news.py`, `tracker/rpi.py` (one module per data type, each with its source chain), `tracker/render.py` plus `site_src/` (templates, CSS, JS) for the website and calendar feeds.
- Data files: `data/stats/<season>.json`, `data/schedules/<season>.json`, `data/news.json`, `data/rpi.json`, `data/history/<season>/<date>.json` (weekly snapshots used for "this week" lines), `data/calendar-sequence.json` (keeps calendar updates from creating duplicates).
- `python scripts/build.py --news-backfill 2025-12-01` searches every news source back to that date (add `--news-sources "school,D1Softball"` to limit it; names: `school`, `Softball America`, `D1Softball`, `Softball on SI`, `ESPN`).
- Workflows: `refresh-weekly.yml`, `refresh-daily.yml`, `publish.yml` (republish when `main` changes), `roster-check.yml`, `site-check.yml` and `test-build.yml` (work branches only, see below), `news-backfill.yml` (run by hand).
- Checks on work branches: every push gets the quick **Site check**, which rebuilds the site from the saved data in about a minute and reads no school sites. The slow **Test build** does a live 2026-season refresh of every school. It runs only when code or data that reads the school sites changes: `tracker/` (except `render.py` and `abbr.py`), `scripts/build.py`, `scripts/discover_rosters.py`, `data/players.json`, `data/schools.json`, `data/settings.json` or `requirements.txt`. Changes to the look of the site (templates, CSS, site JS, `render.py`) get only the quick check.
