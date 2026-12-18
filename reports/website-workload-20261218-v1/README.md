# What happens beyond the Top 12?

**Keep testing every player. Keep the list selective.** The observed improvement from weighting comparable players appeared in ranking, with no improvement for the first six Under legs. Giving additional weight to a player's own recent workload did not reliably improve on the unadjusted provider. Keep the Website unchanged.

[Every week's records](WEEKS.md) · [Results by rank and category](DEPTH.csv) · [All eligible ordered lists](ORDER.csv) · [Errors](ERROR.csv) · [Paired metrics](RESULTS.json.gz) · [Protocol](PROTOCOL.md) · [Accounting](EXECUTION.json)

## Week 15 original ROLE first six

These are saved DraftKings half-lines from the December 17 Website snapshot, with ROLE points read back from GitHub by 23:37:53 UTC. [Parent freeze](../website-challengers-20261217-v1/FREEZE.md). Market tiers and original quote clocks unknown. Live full and ROLE chose the same six and same twelve with different order. Three players share event 401873131. None are graded here.

| Rank | Player | Under | ROLE | Full | Full rank |
|---|---|---|---:|---:|---:|
| 1 | Patrick Mahomes | 33.5 passing attempts | 26.13 | 26.07 | 1 |
| 2 | Anthony Richardson Sr. | 48.5 rushing yards | 21.38 | 21.63 | 2 |
| 3 | CeeDee Lamb | 7.5 receptions | 4.88 | 4.99 | 4 |
| 4 | Cam Ward | 22.5 completions | 17.54 | 17.71 | 5 |
| 5 | Carnell Tate | 6.5 receptions | 4.35 | 4.40 | 6 |
| 6 | C.J. Stroud | 37.5 passing attempts | 32.40 | 30.88 | 3 |

## Selection depth

The nine W6–14 pre-slate boards cover 574 players, 4,012 player-games, 13,646 points and 4,878 external half-lines for 341 distinct players across 1,589 player-games. Numerical grades have 9,247 known results, 4,181 unknowns and 218 statistical DNPs. Actual quote time, alternate status and venue settlement remain unverified. Keep the results of the 129 NFL games together. Only two boards were the later v3 snapshots. W1–3 are unavailable. W4 partial and W5 stale remain separately reported in the [parent tables](../website-challengers-20261217-v1/TABLES.md). Those older inputs cannot supply the required same-team history. Anytime TD bypasses the adjustment and chart PPR is unsupported.

All ten numerical categories competed together each week. The nine-week cross-category ROLE Under slots include 24 receptions (20–3 and one unknown), 22 passing attempts (14–8), 19 rushing yards (13–6), 14 passing yards (6–7 and one DNP), nine carries (6–2 and one DNP), six completions (6–0), six receiving yards (4–2), six combined yards (4–2), two passing TDs (2–0) and no interceptions. One W6 rush-yard row used the existing fallback. Nine weeks of lists do not establish category-specific superiority.

All 108 ROLE Under slots were also ordinary Under calls under full strength. The two policies shared 92 exact Top 12 bets (63–26, two DNP, one unresolved). ROLE's 16 replacements went 12–4 versus 9–7 for the 16 displaced bets. The gain came entirely from which picks reached the cutoff. The first six legs of each method went 35–18 with one unknown. Ranks 7–12 were 40–12 for ROLE versus 37–15 full. Do not retrospectively select just those ranks.

| Under population | ROLE | Full |
|---|---:|---:|
| Top 12 | 75–30 (71.4%) | 72–33 (68.6%) |
| Ranks 13 and lower | 208–174 (54.5%) | 213–162 (56.8%) |
| All eligible distinct players per side | 283–204 (58.1%) | 285–195 (59.4%) |
| All ordinary Under calls before Top filters | 698–554 (55.8%) | 720–547 (56.8%) |

These rows overlap. Members can differ by policy. Nine weekly lists are a small sample. The ROLE Under advantage over full is 2.86 percentage points with a 2.85-point whole-week jackknife standard error. On W9–14 it went 51–19 versus 52–18. This merits a frozen forward comparison, without changing the production ranker.

## Incremental workload test

The new volume arm adjusts only the provider opportunity estimate by one quarter of the difference between the latest two same-team appearances and earlier appearances, limited to 25% movement. It holds provider conversion fixed. Unsupported rows use the exact unadjusted base, including explicit historical averages. No injuries or hidden team totals are inferred. In W6–8 there were 3,645 provider rows without the strict source bindings. Across all nine boards, 2,422 rows used a history base, 2,624 lacked required counts, 1,266 had short or stale support and 17 lacked usable projected volume. The new relationship applied to 3,672 forecasts in W9–14, with 3,393 known outcomes, 216 unknowns and 63 statistical DNPs.

The primary reception test involved 939 known outcomes across 87 games with 74 unknowns and 19 DNPs. MAE was 1.4216 versus raw 1.4147 and full 1.4369. Paired change versus raw was +0.0069 (worse), game delete-one SE 0.0105. It remained worse after each single week omission. RMSE increased from 1.8570 to 1.8692. Mean signed error moved from −0.0805 to −0.0883. Across native supported rows the new method lost to raw in nine categories. Interception error fell only 0.0007 with SE 0.0043. Passing attempt MAE rose from 6.417 to 6.547. Carry MAE rose from 3.749 to 3.833. No aligned target-count grade was added.

W9–14 Top Overs were 38–32 versus 36–34 raw and 35–33 full. Top Unders were 43–27 versus 51–20 and 52–18. Every arm in this report had one all-hit first-six Under week across W6–14. On 1,264 native ordinary decisions common to raw and volume the new arm lost a net five wins. No policy switch.

The uncalibrated reception distribution covered 707 of 846 W9–14 offers. Among 673 known, 23 unknown and 11 DNP, the known-case Brier score increased from 0.25784 to 0.26319 versus flat 0.25. Log loss rose from 0.71815 to 0.72890. Paired Brier change +0.00534 (game SE 0.00236) remained adverse in every leave-week-out view. The 60% screen went from 190–135 (10 unknown, four DNP) to 194–159 (13 unknown, seven DNP). Both unscreened sides combined went 359–314 for each version. The fixed catch-rate distribution did not establish calibration. No confidence product follows.

## Evidence and reproduction

The Website report branch contains the parent inputs and this directory. SHADOW.json.gz binds to the parent ordered rows and adds only workload attributes, two diagnostic probabilities and uncapped order indices. ORDER.csv includes all 5,154 eligible slots across methods and weeks including W15. Slots repeat bets across methods. DEPTH.csv scopes overlap. ERROR.csv changed counts are relative to the raw base. Results are historical pre-slate replays with exposed outcomes, separate from live refreshes. Input source means the exact board, with no separate authentication of component issue time. Statistical DNP is distinct from venue void. No production or workflow edits.

Use Python 3.12 without optimization. Set E to this reporting directory. Run from the same 6572a421 analysis checkout as the parent with all pinned objects. The registered outcome vector stays in its existing restricted exchange. The private recheck also verifies the swaps. Paths for new outputs must be unused. For the future grade step use the matching daily published grader checkout, tested at 45846e307c6a0d2e3356ecc7e1a76a494bd10651.

```sh
(cd "$E" && sha256sum -c SHA256SUMS && python check.py)
python "$E/test_project.py"
python "$E/project.py" "$FRESH/shadow.gz"
cmp "$FRESH/shadow.gz" "$E/SHADOW.json.gz"
python "$E/analyze.py" "$ORDERED_GRADES" "$FRESH/results"
python "$E/check.py" "$ORDERED_GRADES"
cmp "$FRESH/results/RESULTS.json.gz" "$E/RESULTS.json.gz"
# Production grader checkout for these two lines
python "$E/test_later.py"
python "$E/later.py" "$FINAL_COMMIT" "$GRADE_SHA256" "$FRESH/next.json"
```

The new Week 15 research file was reopened at 00:06:19 UTC December 18 before the first scheduled kickoff at 01:15 UTC. It includes 729 supported workload rows and 142 reception probability pairs. These are separate late research records. The read-only adapter rejects incomplete finals, binds exact forecasts and verifies published control grades. It is not a scheduler. Keep all older assessment windows, original frozen picks and the production writer intact. No new peer disposition has been received.
