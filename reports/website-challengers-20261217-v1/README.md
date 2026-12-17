# What changed when we tested three ways to improve the Website

**Keep the live forecast and selector unchanged.** The clearest result is that the unadjusted provider beat full strength on numerical MAE in all ten categories on the same known provider cases. The most promising selection change is weighting similar players by workload and snap share for Top Unders. That result reversed on some periods and came with worse Overs. The new probability model performed worse than 50/50. No challenger established dependable 90% accuracy.

[Weekly results and uncertainty](TABLES.md) · [Exact ordered lists](LISTS.csv) · [MAE, RMSE, bias and coverage](MAE.csv) · [Offered sides](OFFERS.csv) · [Selections and tickets](SELECTION.csv) · [Protocol](PROTOCOL.md) · [Execution](EXECUTION.json)

## Same games, different questions

Nine complete pre-slate boards cover 129 games in Weeks 6–14. The 13,646 numerical forecasts have 9,247 known outcomes, 4,181 unknowns and 218 statistical DNPs. Of 4,878 external half-line offers, 4,675 have known outcomes, 164 are unknown and 39 are DNP. There are no pushes on these half-lines. Actual quote times, alternate status and venue settlement remain unverified. The comparison uses the same board, eligibility rules and offers each week. Each policy chooses its own players and sides. These are counterfactual pre-slate lists, separate from actual later refreshes or archive results.

* W1–3 lack recoverable original boards. W4 has two partial fragments with 191 points and 95 offers. W5 has an older board with 1,503 points and 167 offers. Both are reported separately, excluded from training and the nine-board totals.
* Seven H1 boards cover W6–7 with unknown exact model tags, W8 classic and W9–12 strict v2. W13–14 are late v3 pre-slate captures. They do not fill missed primary origins. The nine-board comparison spans different production versions and timings. Only two boards use verified-history v3. The history has been examined repeatedly.
* Provider cases have 9,102 known outcomes in 11,224 rows. The history-average fallback has only 145 known in 2,422 rows. Missingness is a major limitation. The raw arm keeps the exact fallback base on these rows. In contrast, the learned gate retains full adjustment on fallbacks. The provider comparison isolates the question of modifying a provider point.
* All ten numerical categories use their own units. Anytime TD bypasses this adjustment and exact chart PPR is unsupported. Neither receives a fabricated forecast. Statistical grades never feed the learners. The revised W6–12 provider overlay gives 7,159 known, 20 DNP and 1,485 unknown. Across the entire H1 frame, native-only versus revised known totals are 5,025 versus 7,259. Top Unders shift from 56–24 to 57–24 for full and 58–22 to 59–22 for role.

## Results that matter for decisions

1. **Comparable players.** ROLE keeps the broad production band and gives more weight to similar workloads and snap fractions. POOL gives the same players equal weight. Both use the published player pool as a proxy, with 11,221 supported points and 2,425 unchanged full-strength fallbacks. This isolates weighting from the change in pool. It cannot reconstruct the exact historical league roster. Top Unders were ROLE 75–30, POOL 70–35 and full 72–33, each with one unknown and two DNPs. ROLE shared 92 of 108 slots with full. The +2.86 percentage-point difference versus full has a whole-week jackknife standard error of 2.85 points. Removing one week at a time gives +1.08 to +4.30 points. Yet W9–12 alone was 35–11 versus 37–9 and W9–14 was 51–19 versus 52–18. ROLE lost ground on Top Overs, 47–56 versus 52–52, and tied first-six Under legs at 35–18 with one unknown apiece. Both had one all-hit week out of nine. Keep the Under hypothesis in shadow. Do not apply it universally.
2. **When to use the adjustment.** GATE tested earlier provider errors by category and direction of adjustment. It removed 5,307 adjustments and retained 1,632. A further 3,472 rows lacked training support and used raw, and 813 already matched. W6–8 are cold starts. Only W9–14 could have learned choices. On all provider cases, raw passing-yard MAE was 57.070 versus 60.615 full and 57.070 GATE. On the 161 known passing-yard cases with gate support, raw and GATE both scored 56.601 versus 60.445 full. On 591 learned rushing-yard cases GATE scored 18.007 versus 18.047 raw and 18.602 full. On 162 learned completion cases GATE was worse at 4.650 versus 4.431 raw and 4.594 full. The biggest gain comes from leaving the base alone. GATE got 55–48 Top Overs, 72–35 Top Unders and two all-hit first-six tickets in nine weeks. On 43 known ordinary offers where GATE and full picked opposite sides, GATE went 16–27. A narrow list lead does not justify switching.
3. **Exact-line probabilities.** CAL estimates Over from earlier comparable gaps, with support checks and a fixed 60% side threshold. Of 3,351 offers in W9–14, 2,767 supported an estimate, with 2,628 known outcomes in 85 games, 101 unknowns and 38 DNPs. Brier / log loss were 0.25316 / 0.69989 versus 0.25000 / 0.69315 for 50/50. On 2,625 cases with a category prior the corresponding Brier scores were 0.25319 and 0.25186. Three W11 passing-TD cases lacked that comparator. Both Brier disadvantages persisted after omitting any single learned week. CAL picked 380 sides (11.34% of the six-week offers), 190–163 with 14 unknown and 13 DNP. The nominal 70–80% group averaged 73.2% estimated and won 28/48 decided (58.3%), with three unknown and one DNP. No estimates reached 80%. On 255 common decided picks CAL went 141–114 versus full 146–109. CAL produced only four Top Unders and no six-leg ticket. **Reject this recipe for confidence display or ranking.**

Half strength led ordinary margins at 1,568–1,308 versus full 1,625–1,421. Both went 1,425–1,213 on the 2,638 cases where both selected and settled. This is a coverage difference. For all methods, see the full own-list and equal-capacity comparisons, plus incumbent ordinary decisions on the challenger's cases. CAL first-six cells with fewer than six entries describe the available prefix only. They are NO_TICKET. Overlap and capacity are per comparison, not additional samples. Rates exclude unknowns and DNPs. The leave-out statistics are descriptive and cannot correct incomplete outcome coverage, repeated-player dependence or selection across categories.

## Frozen pregame follow-up

Week 15 uses the Thursday Website board at 42ec4e04dc96ed9aec63ee480c4f1bb3b079c148. The original comparison packet clock was 23:11:02 UTC December 17. The separate forecast freeze at 566f18e1e00ebee4f08ee414998e1325305c1719 was read back byte-for-byte from GitHub by 23:37:53 UTC before the first scheduled kickoff at 01:15 UTC December 18. There are 1,752 points, 636 offers, 1,569 role-supported rows and 606 probability estimates. CAL chose 12 Top Overs and three Top Unders. The other six arms filled both lists. No Week 15 grades enter these results. This is a late-origin pregame research capture. No Wednesday origin is recreated.

The existing main daily writer still captures Website originals and appends grades at its scheduled 08:06 Chicago run or an eligible existing trigger. [Run 50180106332](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/50180106332) succeeded on push. The three preceding scheduled runs had failed on the older main. The next scheduled run after the fix remains unobserved at this checkpoint. No new job, production integration or automatic challenger grading has been installed. Once a complete all-final Week 15 edition exists, the read-only follow-up uses that exact grade revision and a matching production checkout. It refuses partial final sets, a different board or grader, and reference-grade differences. Preserve the pregame lists even if the live roster changes.

## Reopen and reproduce

Use Python 3.12 without optimization. From the reporting checkout set D to this directory. Use [FREEZE.md](FREEZE.md) for forecast dependencies and worktree pins. The public checks need only the standard library.

```sh
(cd "$D" && sha256sum -c SHA256SUMS && python verify.py)
# Working directory for these lines is the 6572a421 analysis checkout with full Git objects.
python "$D/test_forecast.py"
python "$D/forecast.py" "$FRESH/points.gz"
cmp "$FRESH/points.gz" "$D/FORECASTS.json.gz"
# Authorized holder of the exact W6–12 overlay only.
python "$D/score.py" "$OVERLAY_V3" "$FRESH/grades"
python "$D/verify.py" "$FRESH/grades/private.json.gz"
cmp "$FRESH/grades/adjudicated.json.gz" "$D/adjudicated.json.gz"
cmp "$FRESH/grades/native_H1.json.gz" "$D/native_H1.json.gz"
# Later, in the published grader checkout with all required objects.
python "$D/follow.py" "$FINAL_COMMIT" "$GRADE_SHA256" "$FRESH/week15.json"
```

Compare unpacked payloads if gzip versions differ. The protected outcome vector is aligned to each snapshot then row in FORECASTS.json.gz, omitting W15. Its receipt is in EXECUTION.json. The two public compressed score reports contain aggregates only, including paired game and week delete-one statistics. Run tables.py to regenerate the public tables. The graded vector and source overlay stay in the authorized exchange. Report publication requests C intake and B review. Neither is claimed complete. All alternatives remain SHADOW and no production rollback is needed.
