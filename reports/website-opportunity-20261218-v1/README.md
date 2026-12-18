# Did projected passing volume improve reception forecasts?

**Keep the new rule in shadow.** On the same 659 graded player-games it slightly beat the Website's adjusted reception point, but the raw provider had the lowest absolute and squared error. The change also worsened the probability scores and lost two Top Under wins against the raw baseline. No activation.

[Weekly records](WEEKS.md) · [All frozen lists](LISTS.csv) · [Results and uncertainty](RESULTS.json.gz) · [Pregrade points](POINTS.json.gz) · [Protocol](PROTOCOL.md) · [Source handoff](MARKET.md) · [Costs](EXECUTION.json)

## The comparison

We compared each receiver's earlier targets with the corresponding pregame QB attempt projections. We combined that ratio with the current provider expectation and held the provider catch rate fixed. This tests whether accounting for the projected passing volume adds information beyond a direct receiver projection. QB projections are a proxy for team opportunity. They do not identify actual team attempts or a confirmed starter.

All nine complete W6–14 boards were used. Weeks 6–9 had no native support. Weeks 10–14 had 724 supported reception points, of which 659 in 69 games were statistically known, 48 unknown and 17 DNP. There were 720 changed points. Of the 3,581 total reception rows, 970 lacked compatible components, 1,371 lacked adequate aligned history, and 516 used historical bases. The latter three groups retained the unadjusted base. The other nine numerical categories also retained those bases. Anytime TD bypasses this adjustment and exact chart PPR remains unsupported. Weeks 1–3 lack original boards, W4 is partial and W5 stale. W13–14 were late v3 boards. These are exposed single-snapshot replays, with no new W15 issues or comparison to subsequent outcomes.

| 659 known reception outcomes | MAE | RMSE | Bias | Ordinary Over | Ordinary Under | Abstentions |
|---|---:|---:|---:|---:|---:|---:|
| Raw provider | 1.3738 | 1.8036 | −0.0831 | 75–54 | 95–57 | 189 |
| Full Website | 1.3929 | 1.8260 | −0.0916 | 72–60 | 104–58 | 178 |
| Role-aware peers | 1.3926 | 1.8299 | −0.0878 | 74–64 | 109–58 | 165 |
| Earlier volume rule | 1.3792 | 1.8129 | −0.1016 | 74–52 | 103–59 | 184 |
| New opportunity rule | 1.3866 | 1.8123 | +0.0738 | 87–75 | 70–44 | 193 |

Bias is prediction minus actual. The new point exceeded, fell below and equaled the result 362, 293 and 4 times respectively. The MAE disadvantage vs provider was 0.01284 receptions (game delete-one SE 0.01661, week SE 0.01290). Removing any one week leaves a disadvantage of 0.00596–0.02359. The 0.00627 advantage vs full changes sign when omitting a week. W13 beat the provider, W14 lost. Across the broader 2,408 known reception rows with fallbacks, MAE was 1.18236 versus 1.17885 raw. Small differences and five supported weeks limit inference.

### Exact lines and probabilities

Side records above use each policy's own calls among 487 external half-lines. The new margin rule made 294 calls including 11 unknown and seven DNP, with 157–119 decided. Raw made 298 including ten unknown and seven DNP, with 170–111 decided. The new strict crossing rule had 247–210, five abstentions, 15 unknown and ten DNP. The corresponding raw record was 258–201, three abstentions, 15 unknown and ten DNP. No pushes. Quote times, ordinary versus alternate classification and venue settlement remain unverified.

With the same historical target distribution and catch rate on 462 known offers, the new volume produced Brier 0.25514 and log loss 0.70621. Original provider volume scored 0.25210 and 0.70618. A flat 50% scored 0.25000 and 0.69315. At the prior 60% threshold the new estimate went 122–99 with 252 abstentions, nine unknown and five DNP, versus 157–98, 222 abstentions, six unknown and four DNP. These are uncalibrated research estimates. Do not display confidence from them.

### Each method's own cross-category lists

| W6–14 | Top Overs | Top Unders | First-six Unders | Perfect weeks |
|---|---:|---:|---:|---:|
| Raw | 54–49 3? 2D | 71–35 1? 1D | 36–17 1? | 1/9 |
| Full | 52–52 4D | 72–33 1? 2D | 35–18 1? | 1/9 |
| Role | 47–56 1? 4D | 75–30 1? 2D | 35–18 1? | 1/9 |
| Earlier volume | 56–47 3? 2D | 63–42 2? 1D | 35–18 1? | 1/9 |
| New opportunity rule | 55–48 3? 2D | 69–37 1? 1D | 35–18 1? | 1/9 |

? unknown, D statistical DNP. Against raw, the only new Top Over hit and displaced a miss. Fourteen new Top Unders went 10–4 vs 12–2 removed. The five replacements in the first six went 4–1 vs 5–0 removed. Only W12 had six hits. These comparisons do not alter the prior stability study. Machine results include matched controls, overlap, side outcomes, uncertainty and support.

## What to collect next

Of 2,422 history-based forecasts, 145 have known results, 81 DNP and 2,196 unknown. Of 689 fallback player-games, 640 had at least one unknown. Exactly 487 lacked both receptions and receiving yards. However, only **four** history-based points had external lines, all unknown. No historical-average base appeared in the FULL, RAW or ROLE Top 12 on either side. This is separate from fallback to another ranking signal. Of 4,878 offered lines, 4,675 were known, 39 DNP and 164 unknown. For selection work the first statistical recovery target is those 164 offers. See the [complete partition](COVERAGE.json). For future research prioritize qualified same-line two-sided prices and independently observed role or participation, rather than tuning this historical rule.

## Release and verification

[PR 31](https://github.com/NickNicky19/nicks-expert-nfl-picks/pull/31) at eb737a324e6d75a59e671c1701e550aac62de669 integrates the v18 record repairs with the v19 Week 15 recovery under v20. Its two CI runs passed. It awaits exact-head merge authority. The [production readback](PRODUCTION.json) verifies the existing main at 42ec4e04dc96ed9aec63ee480c4f1bb3b079c148. No deployment or automatic challenger run. Existing 08:06 Chicago scheduling, weekly capture and grading remain enabled. The next scheduled run after the repair was unobserved at this check. Week 16 has a December 23 14:30 UTC input cutoff and 16:00 UTC immutable issue deadline. Its separate read-only stability comparison still needs both actual packets and server proof.

## Reproduction

Use Python 3.12 with assertions, the original analysis checkout 6572a421ae96d20f07b236173ea3ef7046a59efe and the [parent Git objects](../website-challengers-20261217-v1/FREEZE.md). Retain sibling reporting directories and set P to this directory. Use a fresh external directory FRESH and the existing restricted aligned grade body ORDERED_GRADES only on the authorized route. The public check and market fixtures require no private data.

```sh
(cd "$P" && sha256sum -c SHA256SUMS && python check.py && python test_market.py)
python "$P/test_rec.py"
python "$P/forecast_rec.py" "$FRESH/POINTS.json.gz"
cmp "$FRESH/POINTS.json.gz" "$P/POINTS.json.gz"
python "$P/grade_rec.py" "$ORDERED_GRADES" "$FRESH"
cmp "$FRESH/RESULTS.json.gz" "$P/RESULTS.json.gz"
cmp "$FRESH/LISTS.csv" "$P/LISTS.csv"
python "$P/check.py" "$ORDERED_GRADES"
python "$P/missing.py" "$ORDERED_GRADES" "$FRESH/COVERAGE.json"
python "$P/tables.py" "$FRESH/WEEKS.md"
```
