# Results of the reference matchmaker on real 4v4 automatch traffic

Tables in this folder: `overview.csv`, `players.csv`, `relax.csv`, `party.csv`, `high_tier_wait.csv`, written by
`simulation/simulate.py` (default and strict presets) and merged by `tools/merge_simulation_tables.py`.
The rules and presets are described in `matchmaking/README.md` and `matchmaking/PARAMETERS.md`.

Data source: coh3stats.com open data. 4v4 automatch (`matchtype_id` 23), 2026-11-05 to 2026-11-17 UTC (patch 3.0),
75,913 matches, 607,304 player entries. Full tables with Wilson 95% intervals are the CSV files in this folder.

## How to read the waits

The open data has no queue times, so the simulation uses each real match's **start time as the enqueue time**.
Every wait below is therefore **"extra waiting compared with the current system"**; the time players already wait
today is not included. Three consequences:

1. Comparisons between rule sets are reliable: all of them replay exactly the same enqueue times.
2. Absolute waits are understated: real total waiting = today's waiting + the waits below. High-rated players already
   wait longer today, so a target on *total* waiting would be harder to meet than the tables suggest.
3. Relaxation starts late in the simulation: a real player's relaxation clock starts when they really join the queue,
   while in the simulation it starts at the real match start. This makes the simulation *overstate* waits under a given
   schedule. Points 2 and 3 work in opposite directions and their net effect cannot be determined from the data.

## The two presets

| | Real matches | **Default preset** | Strict preset |
|---|---|---|---|
| Rule | today's system | at least one relaxed player per position; 1600+ fast schedule | both players relaxed; one schedule for everyone |
| All four positions within 150 (true ratings) | 60.0% | **87.2%** | 94.6% |
| Within 150 using matchmaking ratings (wide parties boosted) | - | 89.7% | 97.9% |
| Median wait | - | **29 s** | 38 s |
| Wait over 5 min / 10 min | - | **4.7% / 0.6%** | 12.8% / 4.3% |
| Unmatched | - | 0.01% | 0.08% |
| Carried (all kinds, share of player entries) | 11.0% | **5.6%** | 1.4% |
| ... of which: not relaxed but placed at an own gap over 150 | - | 1.8% | 0 |
| Frequent players carried more than 3 times in any 10 consecutive matches | 14.7% | 2.2% | 0.1% |
| Carried two matches in a row (same day) | - | **0** | 0 |

"Carried" kinds: (1) own gap within 150 but the team is behind because another position exceeds 150; (2) not relaxed,
but placed at an own gap over 150 because the opponent there relaxed; (3) non-member teammate of a wide party whose
team is behind by true ratings. A player carried in one match is never carried in their next one (within a simulated
day).

## 1800+ wait target

Target, for player entries rated 1800+: matched within 5 minutes >= 50%, within 10 minutes >= 80%, over 10 minutes < 20%.
(`high_tier_wait.csv`)

| 1800+ (6,410 entries) | Within 5 min | Within 10 min | Over 10 min (incl. unmatched) | Unmatched | Their matches within 150 (true) | Target met |
|---|---|---|---|---|---|---|
| Strict preset | 40.7% | 54.8% | 45.2% | 3.6% | 56.8% | no |
| **Default preset** | **65.5%** (64.4-66.7) | **89.1%** | **10.9%** (10.2-11.7) | 0.7% | 34.9% | **yes** |
| Default, half of units accept relaxation | 57.3% | 73.1% | 26.9% (25.9-28.0) | 2.3% | 48.8% | **no** |

1600-1799 (14,135 entries): default preset 86.4% / 96.9% / 3.1% (within 5 / within 10 / over 10 minutes), strict
preset 61.3% / 77.4% / 22.6%.

- The default preset meets the target **only if most players accept relaxation**. With half accepting, 1800+ players
  are matched within 10 minutes only 73% of the time. The real acceptance rate can only be measured live.
- Shorter waits come from wider gaps: 1800+ players' matches are within 150 at every position only 35% of the time
  (strict: 57%), and 85% of frequent 1800+ players have an own gap over 150 in more than 30% of their matches
  (strict: 22%).
- Why the strict preset cannot meet the target: a position's limit is the *lower* of the two players' caps, so a
  long-waiting high-rated player facing someone who has just queued is still held to 150. Tested before settling on the
  default preset: faster schedules for the high tier alone left 37-39% of 1800+ entries over 10 minutes; meeting the
  target with schedule changes alone required asking *everyone* after 1 minute and adding 50 every 15 seconds, which
  cut overall quality to 78%.

## By rating band (default preset)

| Band | Entries | Their matches within 150 (true) | Median wait | Over 5 min | Over 10 min | Carried (all kinds) | Not relaxed but over 150 | Gap at those positions (median) |
|---|---|---|---|---|---|---|---|---|
| below 1200 | 459,480 | 90.8% | 21 s | 3.2% | 0.3% | 4.3% | 1.0% | 198 |
| 1200-1399 | 85,072 | 83.7% | 37 s | 5.5% | 0.3% | 8.2% | 3.3% | 270 |
| 1400-1599 | 37,751 | 73.3% | 64 s | 12.5% | 1.8% | 12.0% | 6.3% | 249 |
| 1600-1799 | 14,135 | 53.0% | 87 s | 13.6% | 3.1% | 12.4% | 5.8% | 247 |
| 1800+ | 6,410 | 34.9% | 211 s | 34.5% | 10.9% | 11.1% | 6.0% | 240 |

Real matches today, same bands, all positions within 150: 65.1%, 51.1%, 38.1%, 25.7%, 12.6%.

## Variants of the default preset

| Variant | Within 150 (true) | Median wait | Over 5 min | Over 10 min | Carried |
|---|---|---|---|---|---|
| Default | 87.2% | 29 s | 4.7% | 0.6% | 5.6% |
| Parties do not wait for same-structure opponents (`party0`) | 88.4% | 12 s | 2.9% | 0.5% | 4.8% |
| Half of units accept relaxation (`opt50`) | 90.0% | 32 s | 7.2% | 1.4% | 4.2% |
| Half the population, whole matches removed (`half_s1` / `half_s2`) | 81.5% / 81.5% | 40 / 41 s | 9.3% / 9.3% | 1.4% / 1.3% | 8.3% / 8.3% |
| No wide-party rule (`no_wide_rule`) | 89.9% | 28 s | 4.4% | 0.5% | 4.8% |

- Party-vs-all-solo matches: real 43.0%, default 24.7%, `party0` 44.6%. Median wait by unit size (default): solo 13 s,
  duo 35 s, trio 131 s, quad 190 s.
- Relaxation (`relax.csv`): of entries that opted in and were matched after being asked, 60% were matched at
  cap 200 and 22% at 500 or more (mostly the fast high-tier schedule).

## Wide parties

Wide parties (spread over 500) are 3.3% of player entries. Each member is matched at "own rating + boost"
(2 / 3 / 4 players: +135 / +90 / +70); solos on their team get no boost; their rating changes are halved.

| | Default preset | Strict preset |
|---|---|---|
| Median wait | 194 s | 222 s |
| Over 10 min / unmatched | 5.6% / 0.3% | 22.5% / 1.4% |
| Other players' wait over 5 min | 4.0% | 11.8% (no wide-party rule: 11.3%) |
| Expected win rate (regression) | 46.5% (2 / 3 / 4 players: 43.5 / 46.6 / 48.5%) | 43.7% (42.3 / 44.3 / 44.2%) |
| Non-member teammates carried | 82.5% | 87.4% |

- **Calibration** (`../recompute/wide_boost_calibration.csv`): on the open data, wide parties win 57.1% (55.7-58.5%) of
  their matches against an Elo prediction of 52.0%. With a net-gap coefficient of 0.89 per 100 points of team-average
  difference and the excess they show over Elo, bringing them to 40% requires about +133 / +92 / +69 per member for
  2 / 3 / 4 players (rounded to 135 / 90 / 70). Patch 2.2.5 gives the same values.
- The boost was calibrated assuming the strict rule. Under the default preset opponents are pulled apart more easily
  by relaxation, and the expected win rate rises to 46.5%. If 40% is still the target, the boost should be
  re-calibrated under the default preset (roughly +30 to +50 more per member).
- Expected win rates are estimated (the simulation has no outcomes): logit P = a + b0 x side + b1 x true average gap /
  100, with a, b0, b1 fitted on the open data.

## Not usable / not done

- **Region locking**: in the real traffic the two sides are not balanced within a region (North America and Oceania
  have about 24% more Allies than Axis entries; Asia 6.7% more Axis). Split by region, 8.5% of entries are a structural
  surplus that can never be matched, and nearly all unmatched entries in a region-locked run are that surplus. The
  simulation cannot estimate the real cost of region locking.
- Rating and penalty rules are unit-tested only (no leave / AFK / family-sharing data).
- Medians and percentiles have no intervals; Wilson intervals treat entries as independent, which understates
  uncertainty because the same players recur.
