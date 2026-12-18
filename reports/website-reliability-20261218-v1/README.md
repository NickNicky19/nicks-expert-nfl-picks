# Does the first six improve when we account for unstable comparisons?

**Keep production unchanged.** In Weeks 9–14, discounting picks sensitive to a single group of comparable players produced 31 wins and 5 losses in the first six Unders. Ranking by a player's previous forecast errors alone produced 28–8. The Website's original scaled-gap rule produced 25–11. The new ranking did worse than the previous error ranking at three and twelve picks. The first six is the only product for which I recommend a forward check of this change.

[Weekly and cumulative records](WEEKS.md) · [Ordered selections with exact thresholds](ORDER.csv) · [Coverage and paired comparisons](DEPTH.csv) · [Category breakdown](CATEGORY.csv) · [Full results](RESULTS.json.gz) · [Protocol](PROTOCOL.md) · [Execution](EXECUTION.json)

## What changed

The [prior error ranking](../website-ranking-20261218-v1/README.md) adjusts how high a pick ranks using earlier errors for that player relative to the category. Each new method adds one check to that ranking. The first checks how reliably the Website forecast other players facing this opponent. The second checks how consistent this player's workload has been. The third asks how much a role-aware estimate changes when we remove the comparison players' contributions against this defense in one week at a time. Other-game profiles stay fixed. A large change relative to the Website gap lowers the pick's rank. An unsupported signal keeps its prior score. All three retain the Website points, sides, eligibility and exact same candidate set. ROLE is an older, separate comparison that can change both points and membership.

| Weeks 9–14 | First 3 Unders | First 6 Unders | All six hit | Top 12 Unders | Top 12 Overs |
|---|---:|---:|---:|---:|---:|
| Website scaled gap (FULL) | 13–5 | 25–11 | 1/6 | 52–18 2D | 35–33 4D |
| Role-aware point (ROLE) | 12–6 | 25–11 | 1/6 | 51–19 2D | 32–36 4D |
| Previous error ranking (ERROR) | **16–2** | 28–8 | 1/6 | 51–19 2D | 34–36 2D |
| Opponent reliability (DEFENSE) | 14–4 | 28–8 | 1/6 | 51–18 2D 1? | 35–35 2D |
| Workload consistency (WORKLOAD) | 15–3 | 25–9 2D | 0/6 | 49–21 2D | 32–39 1D |
| Comparable-player stability (PEERS) | 15–3 | **31–5** | **2/6** | 49–21 2D | 35–35 2D |

D means statistical nonparticipation and ? means unknown. One workload ticket was incomplete and five failed. All six-hit counts refer to the ordered prefix without substitutions. No pushes on these external half-lines. No claim about venue settlement, prices or profit. Original quote clocks and ordinary versus alternate status remain unknown.

## How much of the gain holds up?

* PEERS selected 36 of 309 eligible Under opportunities (11.65%) across 32 games. The 31–5 record is 86.11% among decided selections. It had two perfect weeks, W9 and W12. Twenty-seven legs were identical to ERROR and went 24–3. The nine additions went 7–2 against 4–5 for the displaced legs. The difference of 8.33 percentage points has a game jackknife standard error of 6.49 points across 38 games in the union and a week standard error of 5.69 points. Deleting any one week leaves +3.33 to +10.00 points. Only six weeks contributed. The selections share games, players and information and several policies and depths were examined.
* Of 309 eligible Unders, 275 had the stability check, 33 lacked base error support and one lacked sufficient comparison history. Of the first 36, the 29 with stability support went 26–3 and the seven with fallback scores went 5–2. Four of the nine additions had the new signal (3–1). Five retained their prior score and moved up as other picks moved down (4–1). This effect belongs to the complete order. Restricting future choices to supported players would change the policy.
* The first-six PEERS picks included nine receptions (8–1), seven passing attempts (6–1), four completions (4–0), four rushing yards (4–0), three passing TDs (3–0), three passing yards (1–2), three combined yards (2–1), two rushing attempts (2–0), one receiving yardage selection (1–0) and no interceptions. All ten categories competed for the same six slots. These tiny subsets cannot establish category-specific advantages.
* All three additional wins against ERROR came on the repeatedly examined W9–12 strict-v2 boards (22–2 versus 19–5). The later W13–14 v3 boards tied 9–3. Opponent reliability lost one leg to ERROR on those two boards. W6–8 were fallback-only for all three additions. Including those weeks produced 41–12 for PEERS, 38–15 for ERROR and 35–18 for FULL, each with one unknown. PEERS had only 69–36 across nine Top 12 Under lists versus ROLE's 75–30, with two DNPs and one unknown each.
* Across the entire eligible W6–14 set, FULL, ERROR and the three new variants all yield 285–195 on 490 Unders (7 unknown, 3 DNP) and 314–305 on 642 Overs (13 unknown, 10 DNP). Reordering cannot improve the forecasts' full-board MAE or calibrate probabilities. [Prior full-board comparisons](../website-challengers-20261217-v1/README.md) cover 13,646 numerical rows and 4,878 external offers. The unadjusted provider had lower MAE than full on the ten supported provider panels. Selected MAE changes with membership. It measures a different population.

W1–3 missing, W4 partial and W5 stale remain excluded. W6–7 have unknown exact model tags, W8 classic, W9–12 strict v2, W13–14 late verified v3. These are single pre-slate counterfactuals. Snapshots do not recreate sequential updates or missed scheduled origins. Current-board membership limits the historical peer pool. Anytime TD and exact chart PPR stay outside the numerical selector. No new fitting, probability, numerical policy, release or scheduler.

## Forward check

Week 15 was already underway at registration. Keep previously frozen Week 15 methods and their pending outcomes separate. No Week 15 ranking for the new methods. The read-only Week 16 helper is prepared for the December 23 Website origin. It consumes the canonical unmodified v3 board and typed ranking from the existing writer. Inputs must meet 08:30 Chicago (14:30 UTC). The reference and shadow must each have independent server persistence evidence by 10:00 Chicago (16:00 UTC) before the earliest game. The helper checks timing and writes a fresh external review file only. It cannot prove server persistence, guarantee an attended run or create a scheduled forecast.

For that origin retain the same first-six Under comparison against ERROR and FULL, all slots, exact offers, fallback flags, game and outcome revisions and all-hit status. Use the unchanged frozen formulas with the W6–15 prior boards, without W15 grading data. A missing, late or unsupported packet stays outside the on-time comparison. One future week is descriptive. No promotion rule has been added. The existing forecast and study schedules are unchanged.

## Review and reproduction

The [ordered data](ORDERS.json.gz) were committed at 78eef8875d692315d5891417329ad54b38cc0432 before joining outcomes. ORDER.csv uses one-based ranks. Repeated rows across methods are the same opportunities. The results file includes weekly and aggregate own records, capacity-matched results and differences against ERROR, coverage, selected category errors, scaled errors and jackknife diagnostics. Rates and differences in DEPTH.csv are fractions. CATEGORY.csv retains empty cells. ERROR support is in its parent study. All private outcomes stay in the approved restricted exchange. B review and C intake of this extension remain unconfirmed.

Use Python 3.12 with assertions enabled. Set H to this report directory. Keep its sibling report directories together. Run the public check from that tree. For replay use the analysis checkout 6572a421ae96d20f07b236173ea3ef7046a59efe as working directory, pinned Git objects and dependencies from the parent study, a fresh external FRESH directory and the original restricted ORDERED_GRADES body. The Week 14 fixture checks a real historical board and synthetic clock edges only.

```sh
(cd "$H" && sha256sum -c SHA256SUMS && python check.py)
python "$H/test_signals.py"
python "$H/test_forward.py"
python "$H/signals.py" "$FRESH"
cmp "$H/ORDERS.json.gz" "$FRESH/ORDERS.json.gz"
cmp "$H/ORDER.csv" "$FRESH/ORDER.csv"
python "$H/assess.py" "$ORDERED_GRADES" "$FRESH/RESULTS.json.gz"
cmp "$H/RESULTS.json.gz" "$FRESH/RESULTS.json.gz"
python "$H/check.py" "$ORDERED_GRADES"
python "$H/export.py" "$FRESH"
```
