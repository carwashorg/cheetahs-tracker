# Cheetahs Alumni Tracker

A fan website that follows former Chicago Cheetahs travel-softball players through their college (NCAA) softball careers: stats, leaderboards, news, team schedules, RPI rankings and calendar feeds.

The full plan is in [SPEC.md](SPEC.md).

## Where things stand

The site is being built in steps (SPEC.md section 8).

- **Step 1, done:** the player list and the roster check. The site checks every player against her school's official roster.
- **Steps 2 to 7, not started:** stats, schedules, news, leaderboards, design, the weekly refresh and the website itself.

## The player list

All players are listed in [`data/players.json`](data/players.json). Each player is one block like this:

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

What each line means:

- **name**: the player's name.
- **school**: her college. It must match a school name in [`data/schools.json`](data/schools.json) exactly, such as "Cal Poly" or "Penn".
- **roster_url**: leave it as `""`. The roster check fills it in. You only need it for a school that isn't in `schools.json` yet. In that case, paste the link to that school's softball roster page here.
- **aliases**: other spellings the school might use, such as `["Chiqui Vazquez"]` or `["Sammy Lehnherr"]`. Leave it as `[]` if there are none.
- **news_keywords**: words that help the news search find the right person, usually the team and its nickname.
- **active**: `true` shows her on the site. `false` hides her but keeps her history.

### How to add a player

1. Open [`data/players.json`](data/players.json) on GitHub and click the pencil icon (Edit).
2. Copy one whole player block, from `{` to `}`, and paste it after the last one. Put a comma between blocks, and no comma after the last block.
3. Change the name, school and keywords.
4. Click **Commit changes**.

The roster check runs on its own after you save. A couple of minutes later, open [`reports/roster-check.md`](reports/roster-check.md) to see if she was found.

If the edit breaks the file (usually a missing or extra comma), the check fails and GitHub emails you. Open the file and compare it with the blocks around it.

## The roster check

The roster check reads each school's official softball roster page. It finds each player and saves her position, class year, jersey number, hometown and photo link.

- **Results for people:** [`reports/roster-check.md`](reports/roster-check.md). Each player is marked ✅ on roster, ⚠️ possible match (similar name), ❌ not on roster, or ⛔ page couldn't be read.
- **Results for the website:** `data/players.resolved.json`. The computer writes this file. Don't edit it by hand. Your changes would be overwritten.
- If a player isn't on her listed school's roster, she is flagged. The site never guesses a different school. If she transferred, change her `school` yourself.

**To run the check now:** on GitHub, go to the **Actions** tab, choose **Roster check** on the left, click **Run workflow**, then click the green **Run workflow** button.

## When something breaks

- GitHub emails the repo owner when a run fails. Click the link in the email, or open the **Actions** tab and click the red ❌ run. The step with the ❌ shows what went wrong.
- If a school's website can't be reached, the check keeps the last good information for that player and notes it in the report.
- The tracker is a polite visitor to school websites. It names itself, waits 2 seconds between pages, and follows each site's robots rules. It never gets around logins or "are you a robot" checks.

## No passwords or keys

This project uses only public web pages. It needs no passwords or keys, and none should ever be put in this repository.

## For whoever maintains the code

- Python 3.12. Install with `pip install -r requirements.txt`. Run the check with `python scripts/discover_rosters.py`.
- `tracker/fetch.py` handles all web requests: user-agent, 2-second per-site delay, robots.txt and a disk cache in `.cache/`. To test the fallback chain, set `TRACKER_BLOCK_DOMAINS=gocreighton.com` to block a site on purpose.
- `tracker/rosters.py` reads roster and bio pages.
