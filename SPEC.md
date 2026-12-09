# Cheetahs Alumni Softball Tracker: Build Spec

**Owner:** Eric Wulf (personal project, not ICA)
**Builder:** Claude Code, working autonomously against this spec
**Status:** Ready to build, December 2026

---

## 1. What we're building

A fun, well-designed, public web page that follows former Chicago Cheetahs travel-ball players through their NCAA softball seasons. Each week of the season it shows:

- a **card for each player** with key stats for the year to date
- **leaderboards** among the tracked players for BA, HR, ERA and WHIP
- a **scrollable news feed** of web mentions of the tracked players
- **team rankings by RPI** for the tracked players' schools, with the national top 25 for context
- a **card for each team** with its record to date, this week's games and last week's results, plus each team's full season schedule
- **calendar subscriptions** (all teams or one team) that update automatically in Apple, Google or Outlook calendars

The site is static. A scheduled job refreshes the data once a week, rebuilds the site and publishes it. There's no server to run, no database and no login.

## 2. Players (initial roster)

These go in `data/players.json`. Adding a player must mean adding one entry to this file and nothing else.

| Name | School |
|---|---|
| Hannah Wulf | South Carolina |
| Hayden Sujack | South Carolina |
| Molly McAnally | Georgia Tech |
| Hunter Lewis | Northwestern |
| Chiqui Vazquez | Creighton |
| Karina Choi | Cal Poly |
| Sam Lehnherr | Toledo |
| Ana Cisek | Penn |

Suggested schema:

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

- On the first run, **discover and fill in** `roster_url`, position, class year, jersey number and headshot URL from the school's official roster page. Write them back to a generated file (`data/players.resolved.json`). Don't hand-edit that file.
- **Check every player against her current roster.** Transfers are common. If a player isn't on the listed school's roster, flag her in the build report. Don't guess a different school.
- `active: false` keeps a player's history on file but hides her from the page.

## 3. Data sources: try several, in priority order

Every data type has a chain of sources. Try them in order and fall back to the next one if a source fails, blocks the request or returns nothing. Record which source supplied each value so the page can show "Source: …" and the build log can show what failed.

### 3a. Stats (player, year to date)
1. **School athletics site.** Most use Sidearm Sports: the cumulative stats page and each player's bio and stats page. This is the primary source.
2. **Conference website** stats pages.
3. **NCAA stats** (stats.ncaa.org / ncaa.com).
4. **Sports news and fan sites** that publish box scores or season stats.

Rules:
- Hitting: G, AB, H, 2B, 3B, HR, RBI, BB, SO, SB, BA, OBP, SLG.
- Pitching: APP, GS, IP, W–L, SV, H, ER, BB, SO, ERA, WHIP.
- Two-way players get both.
- If sources disagree, use the highest-priority source that succeeded and log the difference.
- **Be a polite scraper.** Identify the client with a clear user-agent, keep to about one request every 2 seconds per domain, cache responses, respect robots.txt, and never try to get around a login, paywall or CAPTCHA. If every source is blocked, show the last good data with an "as of" date. Never leave the card empty.

### 3b. Schedules and results
1. School athletics schedule page, or its iCal/ICS feed if available (Sidearm usually offers one).
2. Conference schedule pages.
3. NCAA scoreboard.

### 3c. News
Check these sources in every weekly pull, in this order:
1. **Google News RSS search** for each player: `"First Last" softball`, plus the school name. *(Not used while news.google.com's robots.txt asks robots to stay out.)*
2. **School athletics news feed** (Sidearm RSS) and softball news page, filtered by the player's name.
3. Conference awards and weekly honors pages.
4. **Softball America** (https://www.on3.com/softball/). No public feed or search, so filter its softball listing page by player name (backfill: its monthly article sitemaps). Some articles are On3+ (members-only).
5. **D1Softball** (https://d1softball.com/). Its RSS feed plus each player's tag feed (`/tag/first-last/feed/`); backfill also uses its site search (exact phrase: player name plus school or nickname). Honor its robots.txt crawl-delay (10 seconds).
6. **Softball on SI** (https://www.si.com/onsi/softball/). Use its RSS feed (`/onsi/softball/feed`).
7. **ESPN college softball** (https://www.espn.com/college-softball/, which currently returns "not found"). Use ESPN's college softball news list and the search behind espn.com's search box, by player name.
8. Other sports and news sites found in results (local papers, etc.).

Rules:
- **Be polite.** Follow robots.txt (including any crawl-delay), identify the tracker, and never get around paywalls, logins or "are you a robot" checks. For a members-only article (for example On3+), keep the headline and link and write the summary only from what is publicly visible. If a site blocks the tracker, log it and keep going.
- **Name disambiguation is required.** Several of these names are common (for example "Hunter Lewis"). Keep an item only if it mentions the player's name (or a roster alias) **and** at least one of: softball, the school, the team nickname or the conference. For the national softball outlets (items 4 to 7), "softball" is on every page, so the second match must be the school, nickname or conference.
- Remove duplicates by URL and by near-identical headline.
- Store the headline, source, date, link, a 1–2 sentence summary written by the build (never copied article text) and which player(s) the item is about.
- **Keep the archive.** Every item stays in `data/news.json`, newest first. Nothing is dropped.
- **News box:** shows the newest 25 items, with a "Load more" button for the next 25, and the filter by player (the filter also shows 25 at a time).
- **One-time backfill (December 2026):** search every source above for every tracked player back to November 1, 2025 (12 months, plus November so National Signing Day is included) and add every relevant item. For incoming freshmen that's mostly high school, travel ball, signing and commitment news, which counts. Run it again any time from the "News backfill (one-time)" workflow.

### 3d. RPI
1. NCAA official Division I softball RPI (ncaa.com).
2. Fallback: a reputable published RPI table (e.g. Softball America, D1Softball, WarrenNolan) if the NCAA page can't be reached.

**Known gap:** in 2026 the NCAA didn't release its first softball RPI until mid-March, after the first week of conference play. Until it does, the RPI panel shows the latest **national top-25 poll** (NFCA/USA Softball or D1Softball), labeled "RPI not yet released, showing national poll." Teams outside Division I don't have an NCAA RPI; show their record and conference standing instead.

### 3e. Win odds (added 2026-12-08)
PEAR Ratings API (`api.pearatings.com/v1/softball/{d1,d2}/schedule`), key in the `PEAR_API_KEY` GitHub Actions secret and sent only in the `X-API-Key` header. Shown as "NN% to win" on upcoming games (team cards, schedule lists, ticker). D-I and D-II only (PEAR doesn't cover junior colleges). No key, or PEAR unreachable: show no odds; never block the build. The website itself blocks automated readers, so only the API is used. Saved to `data/odds/{season}.json`.

## 4. Schedule

- **Refresh every Monday evening from February 1 through June 15** (America/Chicago). In 2027 that's Feb 1 through June 14, the last Monday in the window.
- Implement as a **GitHub Actions** scheduled workflow. Cron runs in UTC, so `0 1 * * 2` (01:00 UTC Tuesday) is 7:00 pm Central in winter and 8:00 pm Central after daylight saving starts. Either is fine.
- The workflows must check the date: **full refreshes run Feb 1 to Jun 15; schedule-only refreshes run Jan 1 to Jun 15.** Outside those windows they exit without changes, so the page keeps its final season data all year.
- A second, **daily schedule-only workflow** (about 6:00 am Central) refreshes schedules, results and calendar feeds. See section 6a.
- **Offseason calendars:** the 2027 schedules are published before Feb 1, so the weekly job also runs **schedule-only refreshes from Jan 1** so the calendar feeds and team cards are filled in before opening day.
- Add a **manual "Run now" trigger** (`workflow_dispatch`) so Eric can refresh any time.
- Each run commits the refreshed data to the repo. That also keeps the repo active, so GitHub doesn't disable the schedule for inactivity.
- If a run fails, the site keeps the previous data and GitHub emails the repo owner. That's the alert. No other notifications.

## 5. Hosting

- **GitHub Pages**, free, on **Eric's personal GitHub account `carwashorg`**, in a repo owned by that user, not by any organization (not the ICA organization, not the ICA VPS).
- The repo can be public. None of this is confidential, and free Pages needs a public repo on a personal free account.
- A custom domain is optional and can be added later.
- **One secret:** `PEAR_API_KEY` (win odds, 3e), approved by Eric 2026-12-08. Every other source is public. If a source ever needs an API key, store it in GitHub Actions secrets, send it only in request headers, and never commit it or put it in a URL.

## 6. UX and design

Goal: **well designed and fun.** It should feel like a team scoreboard, not a spreadsheet.

**Layout (desktop; it must also work well on a phone, which is where most people will look):**
1. **Header:** "Cheetahs Alumni Tracker", a subtle softball visual motif and a "Last updated" timestamp.
2. **Leaderboards row:** four compact boards (BA, HR, ERA, WHIP), each showing the top 5 tracked players with a photo or initials, the school and the value. Gold, silver and bronze accents for the top 3.
   - **Qualifiers:** BA requires at least 2 plate appearances per team game. ERA and WHIP require at least 1 inning pitched per team game. Show non-qualifiers in a lighter "not yet qualified" style instead of hiding them. Low ERA and WHIP rank best.
   - Hitting boards show hitters only; pitching boards show pitchers only.
3. **Player cards grid:** one card per player with headshot (from the school roster, linked to the source), name, school logo and colors, position, class year, jersey number and 4–6 headline stats chosen by role (hitter, pitcher or both). Each card also shows the team's record, next game and last result. Clicking opens a detail view with full stats and the schedule.
4. **Team cards:** one card per **team** (not per player). South Carolina has two tracked players and gets **one** card. Each card shows:
   - school logo and colors, and which tracked players are on the team
   - **record to date:** overall W–L, conference W–L, home, away and neutral, last 10 games and current streak
   - **this week's games** (Monday to Sunday after the update): date, time in Central with the local time noted, opponent, home/away, site, TV or stream link where listed, and the opponent's RPI rank once available
   - **last week's results** with scores
   - a link to the team's **full season schedule** view, with every game, result, score and box-score link, and a filter for upcoming games or results
   - an **"Add to calendar"** button for that team's games (see section 6a)
5. **News feed:** a scrollable box with each item's player tag, headline, source, date and summary, filterable by player.
6. **RPI panel:** the tracked teams' current RPI rank, record and strength of schedule, with the national top 25 available to expand.
7. **"This week" strip** near the top: every tracked team's games this week in one chronological list ("Fri 2/13 · South Carolina vs. Georgia Tech, 6:00 pm CT"). Flag any game between two tracked teams as a **Cheetahs reunion** 🐆.

### 6a. Calendar subscriptions

- Generate standard **iCalendar (.ics) feeds**, published with the site:
  - `calendar/all.ics`: every game for every tracked team
  - `calendar/<team-slug>.ics`: one feed per team
- Each event: title like "🥎 South Carolina vs. Georgia Tech" (with the tracked players' names in the description), correct start time with time zone, about 2.5 hours long (all-day if no time is listed), location, TV/stream link and box-score link once the game is final. Use a **stable UID per game** so updates change the existing event instead of creating duplicates. Remove cancelled games, and mark postponed games "POSTPONED" in the title.
- Final scores go into the event description after the game.
- An **"Add to calendar"** page or modal with:
  - a one-tap `webcal://` link (subscribes in Apple Calendar on iPhone and Mac)
  - a Google Calendar "Add by URL" link
  - plain instructions for Outlook
- Feeds refresh with every weekly run. **Also**, from the start of the season, run a lightweight **schedule-only refresh daily** (schedules, results and calendar feeds; no stats or news) so time changes and rainouts reach subscribers within a day. It uses the same Feb 1 to Jun 15 date check.
- Calendar apps check feeds on their own timing. Apple usually checks hourly to daily; Google can take 12–24 hours or more. Mention this in the instructions.

**Design notes**
- Use each school's colors on its cards, but keep one overall color scheme for the site.
- The design should look deliberate, not like a template: good typography, generous spacing and small moments of delight (a count-up animation on stat numbers, a "🔥 hot week" badge when a player's weekly line is strong).
- Accessible: sufficient contrast, keyboard navigable, works without JavaScript for the core content where practical.
- **Cheetahnooga page:** the "Built by Cheetah-nooga. IYKYK." footer link (home and Illinois Players pages) opens `cheetahnooga.html`, a page in the site's own style with one big "Watch Cheetahnooga highlights" button. Pressing it plays the highlights video in a full-width, responsive embed (an Internet Archive embed, autoplay). The embed is added only when the button is pressed. The page never names the video or its song, in its text, title or alt text.
- Offseason state (Jun 15 to Feb 1): show "Season complete. Final 2027 stats," or "Season starts Feb X" before opening day.

## 7. Tech guidance (builder may adjust with reason)

- A static site generator or plain HTML/CSS/JS built by a Python or Node script. Keep it simple; the person who looks after it later won't be an engineer.
- Python for scraping (requests + BeautifulSoup, feedparser for RSS), with a cached-fetch helper and one adapter per source type.
- Data flow: `fetch → normalize to data/*.json → render site → deploy`.
- Include a `README.md` written for a non-developer: how to add a player, how to trigger a run, where to look when something breaks.

## 8. Build and test plan

**There are no 2027 games until February**, so build and test against **2026 season data**. Run the pipeline with `SEASON=2026`, check that the page looks right with real data, then set it to 2027.

**Freshmen:** only **Sam Lehnherr, Karina Choi and Chiqui Vazquez** played in 2026. The other five are 2026–27 freshmen with no college stats.
- Use the three returning players to test stats, leaderboards and news.
- Use all eight teams' 2026 schedules and results to test the schedule views.
- Design a proper **"Freshman — college debut coming"** card state with roster info (position, jersey number, headshot), the team's next game and a countdown to opening day. It should look intentional, not like missing data.
- Once games start, a freshman with no stats yet keeps that card until her first appearance, then switches to the normal stats card automatically.
- Leaderboards must work with only 3 players who have stats (show "More players join the boards as the season starts"), then fill in as freshmen play.

Build order:
1. Repo, `players.json`, roster discovery and player verification. **Stop and report** if a player can't be found.
2. One player from start to finish (stats, schedule, news) with the full fallback chain.
3. All players.
4. Leaderboards, RPI, news feed.
5. Design pass.
6. GitHub Actions schedule, date check and manual trigger.
7. GitHub Pages deployment.

## 9. Done means

- [ ] The site is live on GitHub Pages and shows complete 2026 stats for Sam, Karina and Chiqui, and the freshman card for the other five.
- [ ] Adding a test player to `players.json` and clicking "Run now" adds her card, with no code changes.
- [ ] With the primary source blocked on purpose, stats still load from a fallback, and the build log shows the fallback.
- [ ] The news feed shows no off-topic items for a common name (spot-check "Hunter Lewis").
- [ ] There are 7 team cards (one for South Carolina), each showing the record to date, this week's games and last week's results from 2026 data.
- [ ] Every team has a full schedule view that matches the school's official schedule.
- [ ] `all.ics` and each team's feed subscribe cleanly in Apple Calendar and Google Calendar, show correct Central times, and a re-run updates events without duplicating them.
- [ ] The RPI panel shows the "not yet released" fallback when the RPI page has no data.
- [ ] The scheduled workflow does nothing on a date outside the season (test by overriding the date).
- [ ] The README is clear enough that someone else in the family could add a player.
- [ ] No secrets are in the repo.

## 10. Out of scope (for now)

- Live in-game updates
- Notifications (email or text)
- Logins or private views
- Players outside college softball
