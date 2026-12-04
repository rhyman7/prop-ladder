# Fix E1 results: shrink the model chance by each band's measured gap (Dec 3, 2026)

**Verdict: not kept. Neither version passed tuning (each better on 4 of 5 tuning measures; Brier worse), so under the pre-set rule the holdout was not read. Nothing on the pages changed. Betting the Prop Ladder stays paused.**

Plan written before the run: Project doc `claude/plan-prop-ladder-band-shrink-2026-12-03.md`. Script `e1_band_shrink.py` (rule in its docstring), output `e1_results.json`. Run twice on prop-ladder 5fe4bd5; outputs byte-identical.

## Versions
- **A, backtest gap:** over plays lowered by the backtest's all-rung over-side gap for their sport and 10-point band (0.4-5.1 points NBA, 0.7-5.0 NFL, 1.0-5.7 NCAAB); unders unchanged.
- **B, live gap:** every play lowered by the gap measured on the live tuning window's plays for its band (per sport at 300+ plays, else all sports pooled), never raised. Tuning scores out of fit (two folds by game).

## Tuning window (live plays, kickoff before Dec 2 00:00 UTC: 11,840 plays, 39 games)
Version minus Current; ± is one SE (Brier clustered by game; ROI by a game-cluster bootstrap).

| Measure | Better is | A | B |
|---|---|---|---|
| Brier | lower | +0.00013 ± 0.00076 (worse) | +0.00066 ± 0.00078 (worse) |
| Bands off by 2+ SE (Current 2) | fewer | 1 | 0 |
| ROI at DraftKings (Current −11.1%, 4,089 plays) | higher | +5.4% ± 14.7% (−5.7%, 443 plays) | +8.5% ± 4.9% (−2.7%, 1,239) |
| ROI at FanDuel (Current −8.3%, 3,643) | higher | +15.7% ± 15.8% (+7.4%, 396) | +13.6% ± 5.3% (+5.3%, 1,177) |
| ROI at Kalshi (Current +4.3%, 4,108) | higher | +20.1% ± 13.1% (+24.4%, 901) | +0.5% ± 3.6% (+4.7%, 1,800) |
| **Better (of 5)** | | **4** | **4** |

Reported only:
- Brier against the book's own price: the book was already better than Current (−0.00009 ± 0.00017); A is worse than the book by 0.00022 ± 0.00064, B by 0.00076 ± 0.00068.
- Log loss: A −0.0009 ± 0.0030 (better), B +0.0006 ± 0.0030 (worse).
- Murphy (10 bins), Current / A / B: reliability 0.000571 / 0.000524 / 0.000470 (lower is better: both calibrate better); resolution 0.10192 / 0.10179 / 0.10118 (higher is better: both separate worse); uncertainty 0.24968. A flat shift within a band fixes the band average but scrambles order at the band edges, and on this window the lost separation outweighed the calibration gain.
- Sweet spot (edge 3-5%, −100 to −499, DK/FD/Kalshi): Current −2.0% ± 5.7% (140); A −51% ± 31% (6); B +0.9% ± 6.8% (86). No betting signal anywhere (needs above 0 by 2 SE on 100+ plays).
- By sport, Brier, version minus Current: NBA A −0.0004 ± 0.0010, B +0.0008 ± 0.0011; NFL A +0.0013 ± 0.0013, B +0.0005 ± 0.0007; NCAAB (119 plays) A −0.0040 ± 0.0020, B −0.0010 ± 0.0013.
- Calibration on this window was not one-directional: Current read low in the 10-29 and 50-59 bands and about right at 70-79, so a down-only shrink could not help everywhere.

## Sample accounting
| Step | Plays |
|---|---|
| In `data/plays_log.json` | 33,713 |
| Pending (not graded yet) | 9,522 |
| Void (player out, longest-completion, unfinished game) | 1,024 |
| Graded | 23,167 |
| Push, out | 1 |
| Usable | 23,166 |
| Tuning window | 11,840 (NBA 7,862, NFL 3,859, NCAAB 119; DK 4,089, FD 3,643, Kalshi 4,108) |
| Holdout window (counted, **not scored**) | 11,326 (NBA 10,348, NCAAB 978; no NFL) |
| Forward check window (from Dec 4 05:00 UTC) | 0 so far |
| Joined to a backtest band table (A) | 23,166 of 23,166 |

All usable plays matched (100%). Nothing dropped leans one way except by construction: the log holds only plays the current number flagged.

## Limits
- Five days of live plays and 39 tuning games: every ROI SE is wide, and the bootstrap is over 39 clusters.
- The live log only holds plays Current flagged, so neither version could raise a band (both shrink down only).
- First price only, no boosts.

## Not done
- The holdout and the forward check were not scored (the rule stops at tuning).
- No other shrink form was tried (that would be a new plan).
