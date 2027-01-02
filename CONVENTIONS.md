# Conventions — prop-ladder

Standalone site, rhyman7.github.io/prop-ladder (GitHub Pages from `docs/`):

- `index.html` — Prop Ladder: Sport → Team → Player → Stat, the model chance
  of every rung against DraftKings and FanDuel, with a profit-boost selector.
- `plays.html` — Model-edge plays (titled "All +EV plays" until Dec 3, 2026): every rung and side
  where the model chance beats the book's implied probability, biggest edge first.
- **Labels (fix A1, Dec 3, 2026):** the pages call the number "Model chance" (it was "True prob")
  and a rung that beats the book a "model edge", never "+EV" or "best bet". The ladder pages name no
  single rung: the "Biggest model edge on this ladder" card was removed Dec 21, 2026 (Ryan: it can
  mislead), and the curve view opens on the anchor rung. The Dec 3 review found the number runs about 2 points high and its edges lose.
  Code and data keep their old names (`pTrue`, `p`, the play logs); only page text changed. Keep
  the new words in any page text added later. The Results page followed on Dec 16, 2026 (fix A6:
  intro, the Model chance column and filter, the legend and the head-to-head card; the frozen
  SportsGameOdds `results_plays.json` copies had the filter label renamed in place). Each page opens with the **Tested box**
  (`aside.tested`, screen and print, styles at the end of `style.css`): dated live and backtest
  figures, written in the page, recomputed by hand (SE clustered by game since fix A2, Dec 3, 2026). The
  Fixed, Pinnacle and Wide copies swap in their own live line (`LIVE` in `make_wide_pages.py`):
  change the box in `index.html`, `plays.html` and that script together.
- `results.html` — Results: how the logged All +EV plays did. Separate page:
  Ryan does NOT want the Prop Ladder pages to link to it (no nav link either way).

## How changes get made

- **Pull requests, merged by Ryan (added Dec 18, 2026, review item B4; this file had no rule
  before).** `main` is the live site. Hand changes go through a pull request (one topic per PR),
  checked before it is opened, and are left for Ryan to merge: his merge is the approval. Tell
  him in a line or two what it changes, with the PR link, and say so if a check fails. The one
  exception is a scheduled task, which merges its own data-file pull requests under its task file
  once the checks pass.
- **Automated commits straight to `main`:** only the Refresh prices Action (`refresh.yml`: data,
  logs and the built pages), the Pre-game prices Action (`refresh-pregame.yml`, from Dec 27, 2026: the
  three price files and its credit log only) and the Past ladders pull Action (`history-pull.yml`,
  started by hand: backtest data).
- **After merging**, confirm the Pages deploy for the merge commit succeeded and load the pages
  changed. If something broke, revert right away (a revert PR, merged the same way) and tell Ryan.
- **Ask first** if anything is unclear or a change could break the live site.
- **Page not found (`docs/404.html`, second review F48, Dec 30, 2026; Ryan's OK).** A copy of the home repo's `404.html` (rhyman7/rhyman7.github.io), word for word. GitHub Pages serves a project site's own copy for a wrong address under this site, and GitHub's plain page without one. Every path in it starts at the site root. Change the home repo's file first, then copy it to nfl, cfb, nba, cbb, fb-value-board, bb-value-board and prop-ladder (`docs/404.html` there).

## Data

- **Source (from Nov 29, 2026): The Odds API**, key in the `ODDS_API_KEY` repository secret
  (Ryan's 5M-credits-a-month plan, shared with rhyman7/fb-value-board, rhyman7/bb-value-board
  and the NFL dashboard's Fetch props). Never put the key in a page, a committed file or a log.
  `scripts/oddsapi.py` pulls each game's player props (standard and alternate markets) from
  ten named books in one call, which counts as one region: DraftKings, FanDuel, Caesars,
  BetMGM, Bovada, ESPN BET, BetRivers, Fanatics, BetOnline and Pinnacle. A call costs one
  credit per market returned (about 43 a game for NFL, 15-20 for NBA, Nov 29), nothing for a
  game without props. `MAX_CREDITS` caps one run. It hands build.py events in the same shape
  SportsGameOdds used, so the ladder maths did not change. Until Nov 29, 2026 the source was
  SportsGameOdds (free plan, then a Rookie trial); checked side by side that night: same
  DraftKings/FanDuel prices, more rungs per prop, true probabilities within 0.1-0.4 points
  (Project doc `claude/prop-ladder-oddsapi-test-2026-11-29.md`).
- **Teams and players:** The Odds API names players but not their team. ESPN's free public API
  (no key) gives each league's teams and each team's roster; rosters are cached in
  `data/rosters/<league>.json`, refreshed once a day per team. The roster call must carry
  `?limit=300` (`ROSTER_LIMIT`): without it ESPN returns only the first 100 names, A to about S,
  and until Jan 1, 2027 most college football players after that showed as "(team not matched)"
  (check: `python scripts/test_roster_limit.py`, no network). Player ids are built from the
  name (`DALTON_SCHULTZ_NFL`; `norm()` joins leading initials, so "B.J." = "BJ"). A player is
  matched to a team by exact name, then first initial + last name, then a last name only one
  player on the two rosters has (nicknames). A two-word name the feed writes back to front
  ("James Jordan" for the 49ers' Jordan James, Nov 29, 2026) takes the roster's spelling
  (`roster_name()`) when only the swapped form is on one of the two rosters. One on neither
  roster is listed under his game ("X at Y (team not matched)") on the Prop Ladder page; the
  All +EV plays Teams filter lists real teams only. Team names: exact (ESPN's display name, location + nickname, or, since Dec 19, 2026,
  short school name + nickname when no other team shares it), else `oddsapi.TEAM_ALIASES` (feed
  name -> ESPN display name, for schools named differently, e.g. "Appalachian St Mountaineers" =
  "App State Mountaineers"; review item B13), else the same nickname ("Los Angeles Clippers" =
  ESPN's "LA Clippers"). Before the aliases, 29 of 528 indexed games (13 college basketball
  schools and App State football) had no ESPN team id, so the grader never found their box scores
  and their plays were voided after 10 days. Add a pair when `data/games_index.json` shows a team
  with no id; an alias whose ESPN name isn't found prints a warning to the refresh log. Check:
  `python scripts/test_team_for.py` (no network). Past voids are not regraded by this. Team props (D/ST, "Defense") are skipped, as before.
  Grading is stricter (from Dec 7, 2026; `espn_grade.fallback_name`): exact name first; a
  basketball player ESPN lists as did-not-play is "dnp" by exact name; the last-name fallback
  only takes one player on the play's own team with the same first initial, or a pair in
  `NICKNAMES` (feed name -> box name, e.g. Zonovan -> Bam Knight; add a pair when a nickname
  with a different first letter grades as dnp). When the play's team is unknown (about 660
  college plays, and every head-to-head rung), the fallback also needs the first names to agree:
  the same first three letters, or one a prefix of the other (`espn_grade.same_first`; review item
  B17, Dec 19, 2026), so a same-initial namesake on the other team isn't taken. Future grading
  only; check: `python scripts/test_fallback_name.py` (no network). Before Dec 7 it took any one player in the box
  with that last name, either team: Scottie Barnes (sat out Dec 2) was graded on Harrison
  Barnes's line and Robert Williams (Dec 1) on Cody Williams's. `NAME_FIX` in `track.py`
  voided those 155 plays (9-book 71, Fixed 35, Pinnacle 49) and 469 head-to-head rungs once,
  each play noting the change in `corrections` (`why`), recorded in
  `data/regrade_name_fix.json` (delete it only to run it again). Found by checking every
  ESPN-era basketball play against hoopR box scores; football showed no case (CFB not checked).
- `data/games_index.json` (build.py): every game pulled, its ESPN team ids and its players'
  names, kept 10 days, for grading. `data/pinnacle_quotes.json` (build.py): Pinnacle's main
  line per prop, vig removed, for scripts/pinnacle.py.
- **Independent of fb-value-board.** Nothing here changes the value boards, but the credits
  are shared: check the month's use before raising caps or refreshing more often.
- **Refresh:** `.github/workflows/refresh.yml` runs `scripts/archive_sgo.py` (a no-op after
  Nov 29), `scripts/build.py` (writes `docs/data.json`), `scripts/kalshi.py`,
  `scripts/pinnacle.py`, then `scripts/track.py`. Hourly and self-chaining (GitHub's cron
  proved unreliable, Nov 25): each run waits ~50 min and dispatches the next; repo variable
  `REFRESH_CHAIN=off` stops it; a 3-hourly cron revives it. The dispatch step retries up to
  6 times (1–6 min apart, ~21 min total), re-checking for another run before each try so a
  dispatch that went through despite an error isn't sent twice (added Nov 29, 2026, after a
  GitHub 502 broke the chain for 4 hours). Timeouts (Nov 30, 2026): `refresh` 30 min (it takes about 2), `next` 90 min (the wait plus every retry); every manual check has 30, so a hung job never runs GitHub's 6-hour default. FULL run (NFL 7 days, NCAAF 5
  days, NBA/NCAAB 2 days; caps 20/90/30/80) every 6 hours; NEAR runs in between pull only the
  next 30 hours and keep farther games from the last full run (each game and prop carries
  `asOf`, its own pull time). The first Odds API run is always full.
- **Saving a refresh (Dec 23, 2026; second review F1).** Five refreshes were lost between Dec 4 and 23, each with its
  prices and first sightings. Now the run checks out `main` as it is when the job starts (`ref: main`), fetches only
  `main` before saving, and tries a refused push up to 5 times. Because the run no longer always uses `GITHUB_SHA`,
  the workflow passes `track.py` the commit really checked out. One case still loses a refresh, and ends red: a
  pull request that changes the same data or built files (`data/`, `docs/*.json`) merged mid-run. Merge those while
  the run is on its waiting job ("next").
- **Pre-game prices (Ryan, Dec 27, 2026; Project doc `claude/plan-prop-ladder-pregame-refresh-2026-12-27.md`).**
  `.github/workflows/refresh-pregame.yml` runs every 15 minutes, self-chaining like the refresh (13-minute
  wait; a 2-hourly cron revives it, and a scheduled run does nothing while the chain is alive; repo variable
  `PREGAME_CHAIN=off` stops it). `build.py` with `PREGAME=1`:
  - reads the game times in the last `docs/data.json` first (`pregame_due`, no request). No game starting in
    the next `PREGAME_HOURS` (3), or prices under `PREGAME_MIN_AGE_MIN` (10) minutes old: it ends, 0 credits;
  - otherwise pulls only those games (`MAX_CREDITS` 2,500 a run). Every other game keeps its last prices and
    `asOf`, and its players keep their last Pinnacle lines. It is never a FULL run and leaves `lastFull` alone.
    `mode` is `pregame`;
  - leaves `sportOk` as the hourly refresh wrote it, so the Watchdogs' 3-hour alert still times the hourly run.

  Then `kalshi.py`, `pinnacle.py` and `fixed.py`. **It never runs `track.py`:** no play is logged, re-priced
  or graded from a pre-game run, so the plays logs, Results and the Feb 17, 2027 forward reads see only the
  hourly runs (Ryan's choice; whether pre-game runs should log comes back to him after Feb 17, 2027). So a
  play's last price before kickoff in Results is still the hourly one. It commits only `docs/data.json`,
  `docs/pinnacle/data.json`, `docs/fixed/data.json` and `data/api_usage/pre-game-prices_<month>.csv`; the
  quote files, games index and `data_alt.json` it wrote are thrown away. If `main` moved, it drops its prices
  and does not retry. Both workflows' price-writing jobs share the `prices-write` lock, so they take turns;
  `refresh.yml` keeps its own whole-run lock as well. Estimated cost before the first run: 115,000-200,000
  credits a month. Neither Watchdog watches this workflow's failures. Test: `scripts/test_pregame.py`.
- `docs/data.json` carries `creditsUsed` and `creditsRemaining` for each run, and `sportOk`: when each
  sport's prices were last read without an error.
- **A failed price pull keeps the last prices (Dec 22, 2026; Project doc plan-silent-failure-alerts-2026-12-22).**
  Before this, a refused key or a spent balance made the next full run publish an empty ladder and end green.
  An error is told apart from a valid empty answer (`oddsapi.FAILED_LEAGUES`, `FAILED_GAMES`); an empty answer
  still empties the page.
  - *Nothing could be read:* `build.py` writes no file, the Kalshi, Pinnacle and Fixed steps are skipped, the page
    keeps its prices and its time, grading still runs, and the run ends red.
  - *One sport or game failed:* its upcoming games keep their last prices with their own `asOf`, each prop marked
    `kept: 1`; the rest is new. A whole sport failing turns the run red after the commit; a single game doesn't.
  - `track.py` logs nothing from a `kept` prop, so an old price never enters a log as a new play (the Feb 17, 2027
    forward reads use these logs).
  - *Phone push:* the board Watchdogs read `sportOk` and push when a sport is over 3 hours old (fb-value-board
    August to December, bb-value-board January to June; `scripts/fail_streaks.py` there). Keep the field.
  - Check: `python scripts/test_keep_last_prices.py` (no network).
- **Part of a refresh fails (second review F18, Dec 23, 2026).** Until then a broken Kalshi, Pinnacle or Fixed step
  left the run green, because `tee` hid its error, and an old Kalshi price could be logged as a new play.
  - The three steps now use `pipefail` and `continue-on-error`: grading and the commit still run, then the run ends
    red and names the step. The run also ends red when every Kalshi request was refused; one refused game doesn't.
  - `track.py` logs no Kalshi price older than its game's other prices (`kalshi_is_old`: the `at` in
    `data/kalshi_quotes.json` against the prop's `asOf`). The page still shows the last Kalshi price. A Kalshi play
    already logged keeps its own last Kalshi price until a newer one is read.
  - A Pinnacle or Fixed file left over from an earlier run is not compared with the new 9-book numbers.
  - *Phone push:* the board Watchdogs push when the last two finished refreshes both failed.
  - Check: `python scripts/test_part_failures.py` (no network).
- **Credit log (review item B7, Dec 18, 2026):** every script run in Actions that called the Odds API
  appends one row to `data/api_usage/<workflow>_<YYYY-MM>.csv` (time UTC, workflow, run id, script,
  calls, credits, remaining after the run): `oddsapi._log_run`, at exit. Each workflow has its own
  file, so two never edit the same one; Refresh commits it with `data/`, Past ladders pull adds it.
  The account total for all four repos is `python scripts/credit_use.py` in fb-value-board.
- **Log storage: two files per game date (second review F2, option B, Ryan, Dec 23, 2026).** GitHub refuses a
  pushed file over 100 MB, and every hourly push adds what changed to the repo's history: 6 GB by Dec 23, about
  141 MB a day, against GitHub's recommended 10 GB. The six live logs (`plays_log`, `fixed_plays_log`,
  `pin_plays_log`, `compare_fixed_log`, `compare_fixed_alt_log`, `compare_pin_log`) are each a folder with, for
  each US Eastern date of the row's game start (`start`; `s` in the head-to-head logs):
  - `2026-12-25.json`: each row as first logged, plus its grade;
  - `2026-12-25.last.json`: only the fields that move every hour (`LAST_FIELDS` in `track.py`: the last price,
    chance and time, and Pinnacle's latest; `c`, `w`, `ns` in the head-to-heads), one list per row in the same
    order, with a fingerprint of the first file's keys. `"-"` marks a field the row doesn't have.

  **Always read and write them through `track.load()` / `track.save()`** (they still take the old name, e.g.
  `track.load("data/fixed_plays_log.json", {})`, and give back one dict of whole rows). Never open one file: the
  first part has no last prices. `load` stops if a part is missing or doesn't match. **Every save reads the files
  back and compares every row** before anything is committed; if one differs, the run ends red and nothing is
  pushed. A new field that changes hourly goes in `LAST_FIELDS` (it works without, but grows the repo). A row's
  start never changes, so a row never moves, and a date's files stop changing once its games are graded and
  rechecked. The first save after the merge wrote these from the weekly files (B1, Dec 18 to 23, 2026) and
  deleted those only after that check. `SPLIT_LOGS` lists the logs; a file over 80 MB (`SIZE_WARN_MB`) prints a
  warning. Measured on 12 refreshes of Dec 23: 0.83 MB a refresh for the six logs, 3.69 with weekly files.
  The SportsGameOdds logs in `data/sgo/` are small and closed (F50), and stay single files; nothing
  rewrites them or their summaries in `docs/sgo/`.

## The records check (Outstanding tracker F34, Jan 2, 2027)

`scripts/records_check.py` compares the commit **Refresh prices** is about to save with `main`; the **Records
check** Action runs it on pull requests that touch `data/`. Standard library and git only, about 20 seconds a
refresh. Rules: `scripts/records_rules.py`. It only reads: no logged row, price or Results figure comes from it.

- **Rewrites.** Every logged play and head-to-head rung stays, with what it was first logged with (game, player,
  line, side, book, first price, chance, edge and time). Its grade may still change at the 28 and 52 hour
  stat-correction re-checks; after both, or 10 days after the game, it is final (a play still ungraded then may be
  settled late). The last prices (`.last.json`) are
  final 10 days after the game date, not sooner: a game that is put back keeps its first date in the log while its
  prices still move. The closed SportsGameOdds logs and the one-time corrections' own
  files never change. A `bowl` tag may be added later.
- **Consistency**, on each log's newest 14 game dates: a win, loss or push fits the line, side and stat saved with
  it, the $10 profit fits the first price, and a void has no profit.
- **What happens when it stops something:** the play logs and Results files stay as `main` has them, that refresh's
  new plays and grades wait for the next one, **the prices are still saved**, and the run ends red. The football or
  basketball Watchdog pushes to the phone after two failures in a row.
- **An approved correction** (Ryan's dated decision, with a before-and-after) adds `data/corrections/<name>.json`
  in the same commit, with `files` (the exact paths it rewrites), `decision` and `date`. Corrections here run inside
  a refresh, so the one-time code that rewrites the rows writes this file too, beside its own `data/regrade_*.json`.
- **Not checked, and why:** Pre-game prices (`refresh-pregame.yml`) writes no log; a play with no Pinnacle close is
  not flagged, because Pinnacle posts one line per prop and most rungs never have one.
- `records_check.py` is the same file in rhyman7/fb-value-board, bb-value-board, nfl and cfb: change all five.

## How the true probability is made

**The 9-book consensus** (`FREE_BOOKS` in `build.py`, the name kept from the SportsGameOdds
days): DraftKings, FanDuel, Caesars, BetMGM, Bovada, ESPN BET, BetRivers, Fanatics and
BetOnline since Nov 29, 2026 (before: PointsBet, Unibet and William Hill in place of the last
three). Pinnacle is pulled in the same call but kept out of it: the Pinnacle version is a
separate build with its own pages and its own play log, so the two stay comparable.

1. **Anchor:** the line the most books quote on both sides (ties: nearest 50%);
   each book's simple vig removal, median. A one-book anchor is flagged on the
   pages. SGO's own `fairOdds` is NOT used: where books' main lines differ it can
   be far off (Nov 24: 33.6% at 275.5 pass yds with DK at 50% on 270.5).
   `SOURCE = "consensus"`; switch to Pinnacle's no-vig line if a paid key ever
   carries it.
2. **Every rung (market ladder):** each book's vig is measured on its own
   two-sided line nearest 50% (power method exponent k); every rung that book
   posts is de-vigged with its k (books with no two-sided line use the median
   k); a rung's true probability = median across the books posting it (`n`).
   The negative-binomial curve in `build.py` is not used: on Nov 24 it fit
   yardage badly (implied negative vig).
3. **Pricing (browser):** implied = 10 / (10 + profit after boost); edge =
   true − implied; EV per $10 counts pushes as neither win nor loss.
4. **Green on any edge (Ryan, Dec 27, 2026):** on the ladder pages (9-book, Pinnacle, Fixed and the
   frozen Wide copy) a price is green when its edge is above 0; red stays below −3%. `PL.BAR` in
   `docs/common.js` is 0 and `PL.clears` is still the one helper that decides the colour. This
   withdraws the 2.5-point edge bar of review item I14 (Dec 21 - Dec 27, 2026), which showed a
   positive edge at or under 2.5 points grey because the model chance measured about 2 points high
   (9-book main 1.8, alternates 2.4, at first flag, bowls out). The "Biggest model edge" card stays
   off (Dec 21, 2026). Decision in the Project doc `claude/fix-decisions.md`. Display only: the
   plays logs, grading, Results, Model-edge plays and the Feb 17, 2027 forward reads are unchanged.
   Test: `scripts/test_edge_bar.py` (needs node).

The true probabilities were tested in the Nov 29 backtest and the Dec 3 review: they run high in
nearly every band and their edges lost, and the pages say so (the Tested box). Any
change to the method follows the project's pre-set test rule once there is a
logged history to test on. **Fix E1 (Dec 3, 2026), not kept:** lowering each play's number by its
band's measured gap (from the backtest, or from the live log) calibrated better and its fewer plays
did better on the live tuning window, but Brier got worse for both versions, so the holdout was not
read and nothing changed (`experiments/e1_band_shrink/RESULTS.md`; plan and results in the Project
docs `claude/plan-prop-ladder-band-shrink-2026-12-03.md` and
`claude/prop-ladder-band-shrink-results-2026-12-03.md`). Test scripts live in `experiments/`. A past-ladder history for the backtest is pulled by
`scripts/history_pull.py` (workflow **Past ladders pull**, Nov 29, 2026): NFL 2023-2025 and NBA
2023-24 to 2025-26, the same ten books and markets, 60 minutes before each game, into
`data/history/<LEAGUE>_<season>.csv.gz`. Data only: it touches no page, play log or Results.
A second snapshot time (`snap_min` input / `SNAP_MIN`, e.g. 1440 = 24 hours before, for the
line-movement test) writes its own `<LEAGUE>_<season>_s<min>.csv.gz` files (Nov 29, 2026).
**NBA 2026-27 (F32, Dec 30, 2026; Ryan's OK):** the April 2027 NBA rechecks read
`data/history/NBA_2027.csv.gz`. A one-time scheduled task starts the pull on Apr 12, 2027: the regular
season's four main-line markets (points, rebounds, assists, threes; the `markets` input), about 49,000
credits. That file has no alternate lines and no other stats. The script skips a game
that has not started. Check: `scripts/test_history_pull.py`.

## Wide version (Rookie trial, Nov 24 - Nov 29, 2026; ended)

- Built from SportsGameOdds' wider book list (the 9 books plus BookMaker, BetOnline, LowVig,
  Novig, Prophet Exchange, Kalshi, Polymarket, Matchbook, Betfair Exchange; sharp books first).
  It ended with the trial: `docs/wide/` is frozen at the last SportsGameOdds pull and says so
  at the top; `BUILD_WIDE` is off and kalshi.py no longer touches it. Its record and the
  head-to-head with the 9-book version are in `docs/sgo/` (Results, "Before Nov 29").
- Pages are generated: edit `docs/index.html` / `docs/plays.html`, then run
  `python scripts/make_wide_pages.py`. Never edit `docs/wide/*.html` or `docs/pinnacle/*.html`
  by hand.

## Pinnacle version (added Nov 25, 2026)

- Pages `docs/pinnacle/` (generated with the wide pages by `scripts/make_wide_pages.py`), data
  `docs/pinnacle/data.json` from `scripts/pinnacle.py`. Source since Nov 29, 2026: Pinnacle's
  prices from The Odds API, pulled in the same call as the other books (no extra request),
  written by build.py to `data/pinnacle_quotes.json`. Before: PinnOdds (an unofficial feed,
  key `PINNODDS_API_KEY`, no longer used). Checked Nov 29: the same line on 189 of 189 NFL
  props, no-vig probability within 0.0 points (max 1.5). No limit (`risk`) from this source.
- Pinnacle posts ONE line per prop (both sides). Its vig is removed (power
  method) and the 9-book market ladder is shifted in log-odds so it matches
  Pinnacle exactly at Pinnacle's line (`pin.shift`). Props Pinnacle doesn't price keep the
  9-book numbers with `pin: null` and are flagged.
- Own play log `data/pin_plays_log/` (Pinnacle-priced props only; see Log storage) ->
  `docs/pinnacle/results.json`; head-to-head vs 9-book `data/compare_pin_log/`
  -> `docs/compare_pin.json`; Results page `?v=pin`.

## Fixed version (test, added Nov 29, 2026)

- Pages `docs/fixed/` (`index.html`, `plays.html`, made by `scripts/make_wide_pages.py` like Wide and Pinnacle; not linked from the main pages) and `docs/fixed/data.json`, written each refresh by `scripts/fixed.py` after the Pinnacle step and before tracking.
- Why: the Nov 29 backtest (Project docs `claude/prop-ladder-margin-fix-results-2026-11-29.md`, `claude/plan-prop-ladder-per-sport-fix-2026-11-29.md`) found the 9-book number reads rungs 2-7 points high, mostly from the extra margin on one-sided alternates. Ryan wants each sport's fix watched next to the main pages before it replaces them.
- Shown: NFL and CFB step-corrected (`v1b`, capped at 1 point above the 9-book number, `RAISE_CAP`), NBA built from the main line (`v3`), NCAAB unchanged. Each re-priced rung keeps the 9-book number as `praw`; NFL and NBA rungs carry a hidden second version as `palt` (NFL Fix 1; NBA margin measured from prices, computed in `build.py` as `p2` from `ALT_RATIOS`). Each prop carries `method`.
- Settings: `data/fix_params.json`, frozen on the 2023-25 tuning seasons. Never refit during the season; only after the January recheck, with Ryan's OK.
- Logs (see Log storage): `data/fixed_plays_log/` → `docs/fixed/results.json` (Results `?v=fixed`); head-to-heads against the 9-book number in `data/compare_fixed_log/` (shown on Results `?v=fixed`) and, for the hidden version, `data/compare_fixed_alt_log/` (not shown). `docs/fixed/data_alt.json` exists only for that second log.
- **Version stamp and close value at the play's rung (review item I6, Dec 19, 2026; for the Feb 17, 2027 forward read, Project doc `claude/plan-prop-ladder-fixed-sweet-spot-forward-2026-12-16.md`):**
  - `scripts/fixed.py` holds `FIXED_VERSION` (now `"2026-11-29"`, the frozen settings) and writes it into `docs/fixed/data.json` as `version`. **Bump it in the same PR as any change to how the Fixed number, or the 9-book number under it (`build.py`), is made.** Each new row of `data/fixed_plays_log/` gets `fv` (that version) and `sha` (first 7 characters of the commit the refresh ran on). Rows logged before Dec 19, 2026 have neither; the Fixed number's code and settings did not change between Dec 10 and then, so they are the `2026-11-29` method.
  - `record_pin_rung()` sets `pin_rp` (P(over) at the play's own rung), `pin_rl` (Pinnacle's line used) and `pin_rat` (the pull) on Fixed plays until kickoff: Pinnacle's no-vig close carried along the Fixed ladder, `logit(pin_rp) = logit(Fixed at the rung) + logit(Pinnacle at its line) − logit(Fixed at that line)`, only when Pinnacle's line is a rung on that ladder. `pin_rung_clv()` gives the side's close value from it. Reported in the forward read only, never judged and never on a page; the rung-to-rung shape is the Fixed number's own. Results files don't read these fields. Checks: `scripts/test_i6.py`.
- January rule (written Nov 29): the more accurate of shown and hidden wins if ahead by 1+ paired SE (else the shown one stays); a money disagreement goes to Ryan; a sport whose shown version is worse than the 9-book number by 1 SE goes back to it. Making Fixed the main version is Ryan's call.

## Kalshi (added Nov 25, 2026)

- **Source (from Dec 10, 2026): The Odds API's Kalshi book, not Kalshi's own API.** Kalshi's
  Developer Agreement (v1.1, s.3.1) limits its API to a member's own trading and bars sharing its
  data without written authorization (Project docs `claude/plan-prop-ladder-kalshi-via-oddsapi-2026-12-10.md`,
  `claude/email-drafts-splits-and-kalshi-2026-12-10.md`). `oddsapi.pull` makes a separate
  `bookmakers=kalshi` call per NFL and NBA game (adding Kalshi to the 10-book call would make it
  two regions); `build.py` keeps the quotes in `data/kalshi_quotes.json` by Odds API event id (a game
  not pulled on a NEAR run keeps its last quotes; started games drop off; no file = a full run);
  `scripts/kalshi.py` attaches them and sets `kalshiSource: "oddsapi"`. The Odds API's Kalshi price
  is the ask: within 1 cent of Kalshi's own API on 98.6% of 1,838 sides (probe, Dec 10). It doesn't
  carry Kalshi's NFL anytime/2+ TD and rush attempts or the NBA combos (PRA, blocks+steals), so those
  rungs no longer show Kalshi; it adds NBA blocks. Cost: about 11 credits an NFL game and 6 an NBA
  game per pull (a test full run used 1,053 credits in all, Kalshi included). `python scripts/kalshi.py --direct` still
  reads Kalshi's own API (the old way); nothing scheduled runs it.
- Until Dec 10, 2026 `scripts/kalshi.py` read Kalshi's public API (no key, works
  whatever the odds feed) for NFL and NBA player-prop ladders (no college player props
  on Kalshi). Matched to our rungs by sport, stat (`SERIES` map), normalized
  player name, game date (ET) and exact line (the same matching is used now). Stored per rung: `kao`/`kau`
  American odds AFTER the taker fee (0.07 x P x (1-P)), `kpo`/`kpu` the ask in
  cents. Kalshi is a place to bet here, not a true-probability source (the Wide
  version, while it ran, used SportsGameOdds' two-sided Kalshi quotes as a sharp source).
- No profit boosts on Kalshi. Settlement (corrected Dec 1, 2026): a player who never gets
  in the game settles at Kalshi's own pregame fair price, not NO; a player who plays and
  records nothing settles on the stat. The fair price isn't logged, so track.py counts
  those Kalshi plays as void, like DK/FD. (Until Dec 1 they were graded as NO; see Results
  tracking for the regrade.)

## Anytime TD (added Nov 28, 2026)

- Books list anytime TD as a Yes/No bet (`touchdowns-<player>-game-yn-yes/no`).
  `build.merge_yes_no()` folds those prices into the player's touchdowns
  Over/Under at 0.5 (creating it if needed), so the Touchdowns ladder reads
  1+ (= anytime TD), 2+, 3+. Kalshi (KXNFLANYTD) and Pinnacle ("Total
  Touchdowns") already map to the same stat. Grading falls back to the Yes/No
  odd's `score` when there is no Over/Under one.
- Most books post anytime TD Yes-only, so its vig can't be measured per player.
  Since Nov 29, 2026 the pull has no exchanges; Pinnacle is the calibration reference
  (`REFERENCE_BOOKS`), and a book with fewer than 8 calibrated props uses `FALLBACK_K`, the
  values measured against the exchanges on the last SportsGameOdds run.
  For stats in `ONE_SIDED_STATS`, `pool_vig()` calibrates each book's vig
  against the exchanges: where an exchange quotes both sides, its vig-free p is
  the reference and the book's Yes price q gives k = ln p / ln q; the book's
  `POOLED_K` = median over 8+ props (else its own two-sided quotes, else the
  median of calibrated books, else 1.25). Applied to that book's one-sided
  prices; anchor carries `pooled: true`. (Using exchange-only two-sided quotes
  as the vig made soft books look vig-free: fake 10%+ edges, Nov 28.)

## Results tracking

- `scripts/track.py` runs after `build.py` in the refresh. It logs every rung +
  side + book (DK/FD) with edge > 0 and 2+ books, for games not yet started, at
  its first sighting (`first_*`), and updates `last_*` (price and market true
  probability) on every later refresh before kickoff.
- Grading (from Nov 29, 2026): ESPN's free box scores (`scripts/espn_grade.py`), 4 hours
  after kickoff, finding the game through `data/games_index.json`. Longest completion isn't
  in ESPN's box score, so those plays are voided.
- **A player missing from the box score (from Dec 1, 2026):** NBA: did not play, void at every
  book, Kalshi included. **College (fix G5, Dec 16, 2026):** ESPN's football box lists only players
  with a stat, so a missing college player named anywhere in the game's play-by-play
  (`espn_grade.play_texts` from the same ESPN summary; `in_plays`: "D.Early" or the full name, any
  mention, e.g. targeted, holding a kick, a penalty) played and is graded on the stat as 0 (Over
  loses, Under wins); one never named is void. No wait: the play-by-play comes with the box. Two
  players in one game with the same first initial and last name can't be told apart; it counts as
  played. The 20 college player-games voided before this (Dec 4-16; 85 9-book plays, 37 Fixed,
  173 Fixed head-to-head rungs) were graded once by `CFB_DNP_FIX` in `scripts/track.py`, recorded in
  `data/regrade_cfb_dnp.json` with a `corrections` entry on each play. The NFL snap-count fallback
  (a last name only one player on that team has) also needs the same first initial (the Barnes
  pattern). NFL: ESPN's football box score lists only players who
  recorded a stat, so the play waits (status `await`, counted as pending, up to
  `SNAP_WAIT_DAYS` = 7) for nflverse's snap counts (`scripts/nfl_snaps.py`; free, from
  GitHub, usually out within a day or two): any snap = played, graded on the stat as 0 at
  every book (Over loses, Under wins); no snap = void. The head-to-head logs follow the same
  rule (`r: "await"`). Until Dec 1 Kalshi non-participants were graded as NO and NFL
  zero-stat players were voided at DK/FD. `regrade_dnp()` fixed every log once (both eras,
  head-to-heads not regraded), recorded in `data/regrade_dnp.json`; delete that file only to
  run it again. Project doc `claude/prop-ladder-kalshi-dnp-check-2026-12-01.md`. Anytime TD = rush,
  receiving, return and interception-return TDs. A play whose game can't be found or finished
  is voided after 4 days. $10 flat at the first price, no boost. (Before: SportsGameOdds'
  `score`.)
- **College bowls are left out of every Results figure (Ryan, Dec 20, 2026; Project doc
  `claude/plan-bowls-out-of-record-2026-12-20.md`).** Bowl plays are still logged and graded, but
  each carries `bowl: 1` and is left out of `results.json`, `results_plays.json` (summary, tables,
  list, pending and void counts) and every head-to-head summary (`counted()` in `track.py`).
  College Football Playoff games count, every round. A postseason game is a Playoff game when its
  cfbfastR note contains "College Football Playoff", "CFP" or "Semifinal" (the 4-team era's
  semifinals carry bowl names); every other postseason game is a bowl; conference championships and
  Army-Navy are regular season. `data/cfb_postseason.json` maps each college game in
  `games_index.json` (Odds API id) to its ESPN id and kind (`reg`, `bowl`, `cfp`), matched on the
  cfbfastR schedule (GitHub, free) by ESPN team ids, else names, within 36 hours of kickoff
  (`classify_cfb`); it is kept for good, since `games_index.json` keeps only 10 days. A game not
  matched is printed and retried each run; a failed schedule download changes nothing. The tag
  (`tag_bowls`) is written on the row and never removed. Any read of the logs that judges a rule
  (the Feb 17, 2027 forward reads, a test) leaves out rows with `bowl: 1`. Pages that show prices
  (the ladders, Model-edge plays) still show bowl games. Checks: `scripts/test_bowls.py`.
- **Two one-time corrections (Outstanding tracker L29, Ryan's OK, Jan 2, 2027; `scripts/correct_l29.py`):**
  - **Logged twice.** On Nov 29, 2026 the feed spelled three NFL players two ways, so 30 plays in the 9-book log, 44 in
    Pinnacle's and 168 rungs in the Pinnacle head-to-head counted twice. The copy seen later carries `dup: 1`, and
    `counted()` leaves it out like a bowl. No row was removed. Any read of the logs leaves out `dup` rows too.
  - **Pushed sack rungs.** A half sack on a 0.5 line is a push. The head-to-heads graded it as an under; 45 rungs are now
    `"v"`, with the old grade in `rc`, and `rung_result()` grades a landed line that way from now on. The play logs
    already called these pushes.
- **Re-check after stat corrections (fix B7, Dec 3, 2026):** ESPN sometimes corrects a stat
  after the first read (the Dec 3 review found about 19 flipped results: 6 in the 9-book log,
  3 in Fixed, 10 in Pinnacle). `run_recheck()` in `track.py`, every refresh right after
  grading, settles each graded or void play and each head-to-head rung again from a fresh box
  score at 28 and 52 hours after kickoff (`RECHECK_H`; at least 12 hours after it was graded),
  with the same rules as the first settlement. A changed result is re-settled (profit too) and
  noted on the row: plays get `corrections` (a list of `{at, from, fromActual, fromProfit, to,
  toActual}`) and `rechk` (passes run); head-to-head rungs get `rc` (`[old r, at]`) and `rk`.
  A corrected stat that leaves the result unchanged only updates `actual`. Each change is
  printed in the run's summary. At most `MAX_RECHECK` = 40 games a run, oldest first; nothing
  older than 9 days (`RECHECK_STOP_DAYS`; `games_index.json` keeps 10). The first runs after
  the merge re-checked every play still in the index (back to Nov 29). Records only: no change
  to which plays are logged. ESPN is free; no Odds API credits.
- **The SportsGameOdds record (to Nov 29, 2026)** was moved to `data/sgo/` and `docs/sgo/` by
  `scripts/archive_sgo.py` on the first Odds API refresh. **Closed Dec 30, 2026 (second review F50,
  Ryan's option A):** a refresh no longer reads, grades or rewrites it. Its last seven pending plays, in
  the 9-book and Wide logs (LA Clippers at Golden State, Nov 29, never matched because that feed says
  "Los Angeles Clippers"), were settled once on the current log's ESPN stats by
  `scripts/close_sgo_archive.py`, with a `corrections` note on each and the count in
  `data/regrade_sgo_close.json`. Its 578 unsettled head-to-head rungs stay unsettled: the old index lacks
  their game or player name. The new logs started empty. The
  Results page shows the new 9-book and Pinnacle versions first, then "Before Nov 29
  (SportsGameOdds)": 9-book, Wide (trial), Pinnacle.
- Log `data/plays_log/` (see Log storage; never edited by hand); summary `docs/results.json`
  for `results.html`: record, profit, ROI ± 1 SE, actual vs expected win rate,
  CLV against Pinnacle's close and Model drift, by edge, books, sport, book,
  side and price.
- **Margin of error and CLV (fix A2, Dec 3, 2026):**
  - Every ± on Results is one standard error **clustered by game** (every play in one game
    counts as one bet): ROI in `summarize()` and `PL.sumPlays`, and the head-to-head Brier gap
    in `compare_summary()` (each prop's rungs averaged first, as before). Before Dec 3 the
    cluster was the prop (game + player + stat): 9-book ± 1.9% then, ± 2.6% by game.
  - **CLV vs Pinnacle close** (`pclv`, `pclvSE`, `pclvN`, `pclvBeat`; `pin_clv()`): Pinnacle's
    no-vig chance for the side at its last line before kickoff, minus the first price's implied
    chance. Counted only where the play's rung is Pinnacle's own line (Pinnacle posts one line
    per prop), so most alternate rungs have none; the page says how many plays have one. Each
    play carries `pin_l`, `pin_p` (P(over)) and `pin_at`, updated by `record_pin_close()` from
    `docs/pinnacle/data.json` on every refresh, in all three logs. Plays logged before Dec 4,
    2026 got theirs from `data/pin_close_backfill.json` (rebuilt from the git history of
    `docs/pinnacle/data.json`; can be deleted once all of those plays are graded).
  - **Model drift** (key `clv`, `beatClose`, kept for old files): the page's own model chance at
    the last refresh minus the first price's implied. It compares our number with itself, so
    the page never calls it CLV.
  - `results_plays.json` rows carry the game index (column 23) and the Pinnacle CLV × 1e6 or
    null (column 24). `PL.sumPlays` clusters by column 23 and falls back to the prop (column 11)
    on older files (the SportsGameOdds archive until its next rewrite).
  - On screen the breakdown tables sit one per row unless the window is very wide (the extra
    column did not fit two across); print is unchanged.
- **Filter buttons (Nov 27, 2026):** Results has one group of buttons per
  breakdown table (several can be on in a group; All clears it). With any on,
  the summary cards, profit chart, breakdown tables and the graded-plays list
  are redone in the browser for the plays that match; with none on the page
  shows `results.json` exactly as written. The head-to-head table is not
  filtered. The selection sits in the address (`#//0/0.1`) and carries across
  the three versions. Data: `results_plays.json` beside each `results.json`
  (`build_plays()`), one short row per graded or void play (about 70 bytes
  each; ~380 KB at 5,400 plays), which also feeds the graded-plays list, so the
  list holds every play, not the latest 400 (`recent` in `results.json` is only
  the fallback); the page ignores it unless
  its `updatedAt` equals `results.json`'s, so the two must be written in the
  same run. The Price buttons are the exception: they use the All +EV plays
  page's seven ranges (`PRICE_FILTER` in `track.py`; keep it the same as
  `PRICES` in `docs/plays.html`), while the Price table keeps its five rows
  (Ryan's choice, Nov 27). A seventh group, True prob when first flagged, in tens
  (`TRUE_FILTER`), has buttons only and no table. The other breakdowns and buttons both come from `DIMS` in
  `track.py`: add or change a breakdown there only. The browser's maths is
  `PL.sumPlays` in `common.js` and must match `summarize()` in `track.py`
  (checked Nov 27 against all 68 table rows of the three versions; again Dec 3, 2026 for fix A2: all 22 rows of the 9-book version).

## Other

- Ryan bets DraftKings and FanDuel ($10 units, with profit boosts) and, from
  Nov 25, 2026, Kalshi (asked for; check it is available in his state).
- Coverage and fairOdds checks: `scripts/coverage_test.py`,
  `scripts/fairodds_check.py` (were manual Actions, retired Dec 4, 2026 by fix D5; scripts and reports in `coverage/` kept).
- Mockup: Prop Ladder design canvas on claude.ai (Nov 24, 2026).

## Site bar (Nov 26, 2026)

Every page (`index.html`, `plays.html`, `results.html`, and the generated wide and Pinnacle pages)
loads +EDGE's site bar as the first thing in `<body>`:
`<script src="/site-bar.js" data-shell="2"></script>`. The script lives in rhyman7/rhyman7.github.io;
change the bar there. It gives the pages the Back arrow inside the home-screen app. The bar lists
Prop Ladder under Tools and has no link to Results. The page tabs are styled as
`nav[aria-label=Pages]` in `style.css`, not bare `nav`, so those styles don't reach the bar.

## Phones (Nov 26, 2026; 760px and under)

The ladder table, the All +EV plays table and Results' summary tables show one card per row.
The rules are the last block of `docs/style.css`; the tables carry `m-ladder` and `m-plays`
(set in `docs/index.html` and `docs/plays.html`, so the generated wide and Pinnacle pages get
them too). Each number's label is written in that block by column position, so **a column
added, removed or reordered in one of those tables means updating its labels there**. A book
that doesn't offer a rung is left off that rung's card. All +EV plays shows the first 25 with
a "Show all plays" button. Column sorting is desktop-only; a phone keeps the default order.
Results' list of graded plays stays a table that scrolls sideways. Wider screens and print
must stay pixel-identical.

## Dark look (Nov 26, 2026)

The pages wear +EDGE's dark look (the matchup dashboards' graphite and Archivo):
page `#131416`, cards `#1b1d21`, raised `#24272c`, rules `#353a42`, text `#f2f1ee`, secondary
`#9da2ab`. **+EV is green (`--plus`), an edge worse than −3% is red (`--minus`)**; it was blue and
orange. Every colour is a token on the first line of `docs/style.css`; pages and scripts use
`var(--…)`, never a hex colour. The second line puts the old light colours back for print.
The page tabs (Prop Ladder / All +EV plays, and the three Results versions) stay: they are views
inside the tool, and the shared bar does not list them.

The same change repaired the phone rules for All +EV plays and the Results summaries: doubled
selectors (`.m-plays tbody tbody`, `td::before td::before`) had left those tables as plain tables
on a phone.

## Links in by player name (Nov 26, 2026)

`index.html#sport=NFL&player=Jahmyr+Gibbs` lands on that player (name matched without case,
punctuation or Jr/III) when his props are posted, on any of the three versions. If none are posted
the page opens as usual with a note saying so; the note goes when the reader picks something. The
value boards' player cards link this way, since they do not have the feed's player id.

## Sweet-spot report (Nov 27, 2026; two sections since Nov 30, 2026)

`scripts/report.py` prints, as Markdown, two lists of upcoming plays, judged on the play when
first flagged. Read-only. College bowls (`bowl: 1`) are left out of the lists and the records (Jan 2, 2027,
Outstanding tracker L28); Playoff games stay.
1. **Sweet spot on the Fixed number** (`data/fixed_plays_log/`): edge 3-5%, price -100 to
   -499, any sport, book, side and number of books, with the 9-book number beside each play when
   the 9-book log has it. Moved off the 9-book log on Nov 30, 2026 (Ryan: Option 1) because the
   9-book number runs 2-7 points high on alternates and its sweet spot lost on three seasons; the
   Fixed number is less inflated in backtests, not proven to win. The 9-book sweet spot's live
   record is still printed on one line for comparison.
2. **DraftKings Unders, the live test** (`data/plays_log/`: dk, Under, first edge > 0, 2+
   books; rule in Project doc `claude/plan-prop-ladder-next-three-2026-11-29.md` part A), added
   Nov 30, 2026 (Ryan: Option 2), labelled unproven; record counted from Nov 29.
Ryan's hourly Claude scheduled task "Prop Ladder sweet-spot report" clones the repo, runs it and
sends the output to his phone and email; it must never commit, push or change anything. If a
selection changes, change the script and the task's wording together. The task runs on its own
clock, not the refresh's, so a report can land just before a rebuild.
**Off since Dec 13, 2026** (betting on these plays has been paused since Dec 3, decision 0.5):
the task stays off until the one-time Feb 17, 2027 forward read of the Fixed sweet spot (moved from Feb 16 on Dec 30, 2026, second review item F38), so
nobody looks at the window early (Project doc
`claude/plan-prop-ladder-fixed-sweet-spot-forward-2026-12-16.md`). The pages' "Tested" box says
the same (review item B8, Dec 19, 2026).

## DraftKings unders, one pull later (Outstanding tracker L28, Jan 2, 2027)

`scripts/dk_unders_later_price.py` asks whether a flagged DraftKings under could still be had at a good price in the
first saved pull 30 minutes to 2 hours later. It runs once, on Feb 17, 2027, inside the task "Prop Ladder DraftKings
unders: close-value forward read (once)", after that task's main read; it refuses to run on those plays before then.
It reads `docs/data.json` from the repo's history and each prop's `asOf`, `game`, `pid`, `stat` and rungs (`l`, `dku`),
so keep those fields and that history until the read is done. `--practice` runs it on the plays before Dec 20, 2026.

## The shared page frame (Nov 28, 2026)

Step 6 of the one-page-frame plan (Project doc `claude/plan-one-page-frame-2026-11-28.md`; rules
in rhyman7.github.io's `DESIGN.md`, styles in `/site.css`, which every page links before
`style.css`). The rules are the last block of `docs/style.css` and are **screen only, so print
is unchanged** (checked page by page for the ladder, All +EV plays, Results and the Pinnacle
ladder).

- The pages sit at the site's width (1280px) and left edge. Each opens with the title block: a
  section label (`wgb-eyebrow`: "Picks", "Picks · Prop Ladder", and "Results · Prop Ladder" on
  Results, Dec 16, 2026), the `<h1>`, one sentence. The ladder has a "How to read this page ↓" link
  (renamed from "New here?" Dec 16, 2026, two-part redesign step 4) to the legend at the foot of
  the page (`#legend`). The label and that link are hidden in print.
- The page tabs (Prop Ladder / All +EV plays) and the price stamp are the one row under the
  title; the tabs are underlined text, not boxes. They are still `nav[aria-label=Pages]` inside
  `.hdr-right`, restyled, so the markup `make_wide_pages.py` rewrites is the same: **keep the
  plain `<h1>` and `<p class="sub">` lines as they are**, and rerun the script after any change
  to `index.html` or `plays.html`.
- **Price times, sack labels and the Kalshi line (Outstanding tracker L26, Ryan's OK Jan 1, 2027;
  text only).** `PL.stampOf(data)` writes the price stamp: when games still to come were priced more
  than 10 minutes apart it gives the newest and oldest time, otherwise the one time. Each play row,
  play card and ladder header shows its own prop's `asOf` (`PL.priceTime`), because a NEAR or
  pre-game run leaves the other games' prices as they were. `PL.rungLabel(line, side, stat)` must be
  given the stat: sacks (`defense_sacks`) show the book's line ("Over 0.25", "Over 0.5") because half
  sacks count and both used to read "1+"; every other half-point line keeps "1+" and "30+". The plays
  pages and the ladder give the same Kalshi rule (see "settles at Kalshi's own pregame fair price").
  `common.js` and `style.css` carry `?v=<date>` on `index.html` and `plays.html`: raise it in both when a
  page starts using something new in them, or an old cached copy breaks the page for about ten minutes.
- Corners are 6px and small labels are 13px and sentence case. The ladder has two facts, Anchor
  and Source (the best-bet fact was removed Dec 21, 2026).
- **The ladder keeps its 15 columns (Ryan's call, Nov 28, 2026).** The mockup's six-column
  ladder, which dropped the Books and implied-probability columns, is not built.
- Browser tab titles follow the site's pattern, "Page · +EDGE"; the Wide and
  Pinnacle copies add the version in brackets (`make_wide_pages.py` rewrites the title, so a
  title changed in `index.html` or `plays.html` must be changed there too). Each page's wrapper
  carries `role="main"`.
- **The sweep, round 2 (Nov 28, 2026):** on a phone the labels over each number on the cards are
  13px and sort buttons are 44px tall (last block of `docs/style.css`, screen only; print
  compared and unchanged). All +EV plays' filters do not stick while scrolling: the filter card
  is too tall to pin. Back to top comes from the shared `site-bar.js`.

## The +EDGE look (Nov 30, 2026)

The Picks redesign (mockup approved by Ryan, Nov 30: Project file `redesign/picks/mockup.html`). The
ladder and All +EV plays opt in with `data-look="edge"` on the site-bar tag, which puts `edge-look`
on `<html>`; `make_wide_pages.py` copies it to the Wide, Pinnacle and Fixed pages. Results does not
opt in and is unchanged (and still not linked).

- **Screen only.** Each page removes `edge-look` on `beforeprint` and puts it back on `afterprint`; the
  new pieces are `.eg-only` (never printed). Print was compared against main for the ladder, All +EV
  plays, the Pinnacle ladder, Fixed plays and Results: identical.
- **Colours:** the navy tokens are the first rule of the last block of `docs/style.css`, scoped to
  `html.edge-look` on screen; they override the first line's graphite tokens. Numbers use Archivo Narrow.
- **Ladder:** player header, stat chips, the ladder as a curve (true prob of each rung, each book's
  price as a dot, green when it beats the true prob; tap a rung for DK / FD / Kalshi), "Every rung"
  (true prob, fair, best EV per $1) and the profit boost. The side and boost buttons in the controls
  card are hidden on screen (mirrored in the new pieces). The best-bet card and fact were removed
  Dec 21, 2026. **The 15-column table is unchanged** and opens from "The ladder as a table"
  (class `eg-tbl` on `<html>`). Same maths as the table (`PL.price`); EV is shown per $1 there,
  per $10 in the table.
- **All +EV plays:** one card per play (24, then "Show more plays", up to the table's 300), with a
  Sort by switch (best edge, EV per $1, true prob, kickoff) that sets the table's sort. Every filter
  stays. The table is hidden on screen and prints as before; the phone rules for `m-plays` still apply
  to it when the look is off.
- Team badges are the team's abbreviation on a plain block (no logos, no team colours: the feed
  covers several sports).

## Referee log (moved Dec 3, 2026)

- The Referee log (NBA and college basketball officials, fouls and free throws, and the NBA's posted
  assignments) now lives in **rhyman7/bb-value-board** (`scripts/refs_log.py`, workflow **Referee log**,
  `data/refs/`). It ran here briefly on Dec 3, 2026; no data was saved here before the move.

## Retired workflows (fix D5, Dec 4, 2026)

Ryan approved the list in the Project doc `claude/d5-workflow-inventory-2026-12-04.md`. These by-hand
probe and debug Actions were finished; their workflow files are deleted and their scripts kept under
`scripts/`, so any can be re-added from git history: Coverage test (`coverage_test.py`), Debug odd IDs
(`debug_ids.py`), Debug one prop (`debug_prop.py`), ESPN probe (`espn_probe.py`), fairOdds check
(`fairodds_check.py`), Kalshi discovery (`kalshi_discover.py`), PinnOdds probe (`pinnodds_probe.py`;
PinnOdds is no longer used). **Refresh prices** and **Past ladders pull** (backtest data for fix E1) stay.


## Branch cleanup (Dec 17, 2026)

Merged branches are not deleted automatically. To clear them, run the **Delete merged branches** Action (`delete-merged-branches.yml`) by hand from the Actions tab: leave "dry_run" ticked first to see the list, then run it again unticked. It deletes a branch only when every commit on it is already in main, or its head is the exact commit a merged pull request came from. It never touches main, gh-pages, a branch with an open pull request, or a branch in its "keep" input (default `shadow-log history-pull`: branches a workflow writes to or is started by). A deleted branch whose pull request merged can be restored from the PR page. Same workflow as rhyman7/fb-value-board, nfl, cfb and the hub, plus the "keep" input (audit item U31).
