# NBA Forecaster

Forecasts for every NBA game: each team's chance of winning, the predicted final score, the
spread and the total, with the reasons behind each number. A Python pipeline runs in GitHub
Actions and writes JSON; a static React site on GitHub Pages shows it. Live scores, live game
stats and news load straight from ESPN in the visitor's browser, so there is no server to keep awake.

**Live site:** https://keepas3.github.io/NBA-Predictor/

## What's on the site

- **Home.**
  - **News:** the latest NBA headlines from ESPN.
  - **Games:** by day, week or month, with forecasts, live scores and results.
  - **Standings:** by conference, for this season or any season back to 2021-22.
  - News and Games fold away with the arrow beside their headings.
- **Game pages.**
  - **Forecast:** the win chance, the predicted score, spread and total (each explained),
    and a breakdown of why the number is what it is.
  - **Injuries:** who's out, and how much each absence moves the number.
  - **Comparison:** once the forecast is locked, ESPN's BPI and the betting line for the same game.
  - **Once a game starts:** tabs for the live game (win chance through the game, team stats,
    top performers) and the box score.
  - **Links out:** a Google search for the game, and YouTube highlights once it's over.
- **Day pages.** Any date, back to 2021-22, as a single day or a week or month calendar.
- **Team pages.**
  - The team's rating history and upcoming games.
  - A sortable roster with season averages and today's injury report.
  - Its recent results.
- **Ratings.** Every team's power rating (net, offense, defense, pace). Every column sorts,
  with an East/West filter.
- **Players.** Per-game stats for every player, sortable and filterable by season, team and
  conference, with the model's value of each player. Each player has a page with his game log.
- **Track record.** How the locked forecasts have done (accuracy, Brier score, log loss,
  calibration), next to ESPN BPI and the betting market on the same games.
- **How it works.** The method in plain words, with the backtest results.

Throughout, points are green for the side that's ahead and red for the side that's behind, and
column names explain themselves on hover or tap.

## What goes into a forecast

1. **Team ratings (history and current form).** Offense and defense in points per 100
   possessions, plus pace, fitted by weighted ridge regression to past games. Recent games
   weigh most (a 92-day half-life), earlier seasons are discounted again at each new season,
   and home court is one league-wide term (off at neutral sites). The ratings give both teams'
   scores; the win chance is `Phi(margin / sigma)`, with sigma about 13 points.
2. **Injuries, lineups and roster moves.** One formula:
   `sum over players of value x (projected minutes tonight - his usual minutes in the rating window) / 48`.
   It covers long absences (already in the ratings, so nothing is counted twice), returns,
   trades and signings. Player values come from box scores (Game Score per 48) and on/off
   margin, shrunk toward replacement level. Play chances come from ESPN injury statuses.
3. **Rest and schedule.** Back-to-backs, 3-in-4 and 4-in-6 nights, days of rest, travel distance,
   time zones crossed, and visiting Denver or Utah. A coefficient is kept only if the backtest
   shows a clear effect.

Each layer is fitted on the residuals of the one before. The 2025-26 season is held out to
judge the result honestly (`scripts/backtest.py`).

## Locks: which forecast gets graded

Forecasts keep updating until tip-off. To grade them fairly, the pipeline saves a frozen copy
(a lock) before each game. It holds the forecast, its breakdown, the key players, ESPN BPI, the
betting line and every injury status at that moment.

| Badge | Meaning |
|---|---|
| *(none)* | More than 24 hours before tip: nothing locked yet. |
| **Early lock** | Saved on the first run within 24 hours of tip. Graded only if the final lock is missed. |
| **Locked** | The final lock, 40 to 5 minutes before tip with the latest injury report. This is the one that's graded. |

Nothing is ever locked after tip-off. A game whose final window was missed is graded on its
early lock, and the Track record counts those openly. Both windows are first guesses.

## How it runs

```
cron-job.org pinger (every 10 min, game hours) --> GitHub Actions: tick.yml (one idempotent job)
  ESPN --> new results + box scores --> refit --> injury report --> forecasts --> locks --> site JSON
  state (CSV/JSONL) committed to the `data` branch; main never gets bot commits
  Vite build + GitHub Pages deploy, only when the site data changed
Browser: static site reads data/*.json; asks ESPN itself for live scores, live game stats and news
```

- **State** lives on the orphan `data` branch as text files: `games.csv`, `box/{season}.csv`,
  `predictions.jsonl` (append-only), `snapshots.jsonl` and `state.json`. Commit times there
  prove when each forecast was made.
- **Due check.** `scripts/due_check.py` uses only the standard library and decides in seconds
  whether a ping has anything to do. A run is due when:
  - a lock is due,
  - a result is expected, or
  - the last full run is over 3 hours old.
- **Pushes to `main`** also run the workflow, so site changes go live right away (pushes that
  change only Markdown files don't).
- **Backstop.** An hourly GitHub cron keeps things going if the pinger stops, but it often runs
  late and misses the final-lock window.

## Local setup

Needs [uv](https://docs.astral.sh/uv/) and Node 24.

```powershell
uv sync
git worktree add state data          # the data branch, where the pipeline keeps its state
cd web; npm install; cd ..
```

Day-to-day commands:

```powershell
uv run python -m nba_predictor.tick   # one pipeline run: sync, refit, forecasts, locks, export
npm --prefix web run dev              # the site at http://localhost:5173, reading web/public/data
uv run pytest                         # Python tests
npm --prefix web test                 # site tests
```

Run the pipeline once before starting the site, so `web/public/data` has something to show.
Running it locally writes to `state/`, but nothing is pushed.

Model work:

```powershell
uv run python scripts/backfill.py                  # history from 2021-22 (about 1.5 h; cached in cache/)
uv run python scripts/tune.py --write              # rating decay / season carry / ridge
uv run python scripts/backtest.py --write-params   # fit the layers, judge on 2025-26
```

`config/params.json` holds the tuned values and `config/backtest_summary.json` the headline
results shown on the "How it works" page. Both are committed, so changes are reviewed like code.

## Deploying

This repository deploys itself: every run of the **Tick** workflow that changes the site data
rebuilds the site and publishes it to GitHub Pages. To set up a copy elsewhere:

1. Use a **public** GitHub repository. Runner minutes are free there, and ten-minute pings
   would use up a private repo's monthly allowance.
2. Push `main` and the `data` branch:
   ```powershell
   git remote add origin https://github.com/<you>/<repo>.git
   git push -u origin main
   git -C state push -u origin data
   ```
3. Turn on Pages: *Settings → Pages → Build and deployment → Source: GitHub Actions*.
4. Run the **Tick** workflow once by hand (*Actions → Tick → Run workflow*, tick "force").
   The site appears at `https://<you>.github.io/<repo>/`.

### The pinger

The final lock needs a run inside a 35-minute window before each tip, which GitHub's own cron
can't promise. An outside service starts the workflow instead.

1. Create a fine-grained personal access token. Limit it to this one repository with
   **Actions: Read and write**, and nothing else.
2. On [cron-job.org](https://cron-job.org) add a job:
   - **URL:** `https://api.github.com/repos/<you>/<repo>/actions/workflows/tick.yml/dispatches`
   - **Method:** POST
   - **Body:** `{"ref":"main"}`
   - **Headers:** `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
     `Content-Type: application/json`
   - **Schedule:** every 10 minutes, 16:00 to 07:00 UTC. That covers every NBA tip time,
     including weekend and holiday matinees.
3. Most pings finish in seconds ("nothing due").

## Backtest (2025-26 holdout, 1,322 games)

Fitted on 2022-23 to 2024-25, then scored once on 2025-26, each game predicted only from earlier
games (`reports/backtest.json` has the full output).

| | Winners | Brier | Log loss | Margin error | Total error |
|---|---|---|---|---|---|
| Ratings + home court | 68.4% | 0.2063 | 0.6006 | 11.48 | 15.09 |
| Full model | 68.5% | 0.2019 | 0.5886 | 11.25 | 15.09 |
| Team with the better record | 66.6% | | | | |
| Always pick home | 55.5% | 0.2470 | 0.6871 | | |

- The injury and roster layer is a clear gain: log loss −0.012 (95% interval −0.020 to −0.004).
- Of the rest and travel features only the back-to-back (−1.7 points) passed the test, and it
  makes no measurable difference on the holdout.
- No separate "last 10 games" form term: the 92-day decay already carries form.

## Data sources

- **ESPN's public API** (no key) supplies scores, box scores, injury reports, rosters,
  standings, BPI, the betting line and the news feed. Team logos come from ESPN's image server.
- **Highlights and "More on Google"** are plain search links to YouTube and Google. Nothing is
  embedded, and the site sends them no data beyond the search itself.

## Honest limits

- The backtest knows exactly who played (from box scores). Live forecasts only have the injury
  report, so live results will be a little worse than the backtest.
- The betting market usually beats a public model like this one. The Track record compares them
  on the same games.
- ESPN's API is undocumented and could change. Parsers are tolerant, tests run against recorded
  responses, and the site falls back to the last exported scores if live polling fails.
- Players with no NBA history (rookies, two-way call-ups) start at replacement level.
- This is a statistics project, not betting advice. It is not affiliated with the NBA or ESPN.
