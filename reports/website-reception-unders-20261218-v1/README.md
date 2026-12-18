# Which reception Unders survive a wider test?

**Keep the cross-category filter.** The earlier ROLE result was 20–3 with one unresolved among 24 reception picks that earned a place in the mixed Top 12. Restricting the contest to receptions before selecting 12 gave ROLE 68–37 with three unresolved. The full-strength Website rule did better on that wider list. A small historical sample selected across ten categories cannot establish a reliable future percentage.

[Registration](PROTOCOL.md) · [Ordered lists](LISTS.csv) · [Weekly results](WEEKS.md) · [Distributions, same-case controls and uncertainty](RESULTS.json.gz) · [Technical receipts](EXECUTION.json) · [Proposed capture](https://github.com/NickNicky19/nicks-expert-nfl-picks/pull/33)

## W6–14 reception-only Under lists

All nine pre-slate boards are exposed development data. W6–7 have unknown exact model tags, W8 classic, W9–12 strict v2 and W13–14 late v3. Lists use the same saved offers and parent eligibility criteria independently for each method. U means unresolved. Tickets always use the ordered first six with no replacement. A single statistical miss rules out all six hitting.

| Approach | Top 12 | Decided rate | First six legs incl. short lists | Six hits / complete lists | Other tickets |
|---|---|---:|---|---|---|
| Full | 71–34 +3 U | 67.62% | 35–18 +1 U | 1/9 | 8 failed |
| Role | 68–37 +3 U | 64.76% | 33–19 +2 U | 1/9 | 8 failed |
| Unadjusted base | 64–41 +2 U | 60.95% | 36–17 +1 U | 0/9 | 8 failed, 1 incomplete |
| Local agreement | 62–42 +2 U | 59.62% | 36–17 +1 U | 0/9 | 8 failed, 1 incomplete |
| Probability screen | 31–15 | 67.39% | 21–11 | 0/4 | 4 failed, 5 no ticket |

* ROLE and full shared 46 first-six selections. The eight replacements went 3–4 +1 U vs 5–3 displaced. ROLE minus full was −2.58 percentage points, whole-week jackknife SE 4.14 points, game SE 3.75. Equal-week difference −2.96 points. Both perfect weeks were W12. The nine-week count and repeated players limit inference. On the Top 12 the difference was −2.86 points (week SE 2.49). W9–14 Top 12 tied at 48–23 +1 U. W13–14 alone favored ROLE 16–8 vs 15–9, but its first six lost 6–6 vs 8–4.
* Local agreement requires eligible native ROLE, full and provider all leaning Under. Its first six gained one decided win over full. On the larger list, full at matched weekly depth scored 70–33 +3 U against 62–42 +2 U. These sources overlap. No independently issued second owner qualified at the same origin. C must bind such a procedure separately before a cross-owner test. The latest located A/B/C reporting tips 844e70d6, ca1268ba and 70106b10 do not establish this admission.
* The probability screen selected 46 of 845 estimates, all from W9–14. Full scored 32–14 at matched weekly depth. An earlier-only empirical error distribution supplied estimates for 796 known, 37 unknown and 12 statistical DNP offers. Brier 0.25620 and log loss 0.70971 both lost to 0.25000 and 0.69315 for 50/50. The Brier disadvantage persisted on all six week omissions. On 769 matched known cases the earlier CAL scored 0.25447 vs 0.25506 here. The new 70–80% band averaged 73.9% but scored 22/33. Only two known estimates exceeded 80%, with one win. None reached 90%. Do not use for confidence.
* The original mixed lists retain 20–3 +1 U for ROLE and 18–3 +1 U for full. Ordinary ROLE Unders were 243–167 +14 U and one DNP across 425 calls. Selectivity, competition from other categories and unobserved outcomes all matter. These comparisons isolate no causal effect. No verified bookmaker settlements.

## Numerical coverage

3,581 reception forecasts, 2,408 known, 1,121 unknown and 52 statistical DNPs. External half-lines covered 1,223 with 1,152 known, 59 unknown and 12 DNP. All Top 12 ROLE picks had native peer support and provider bases. Only 21 of 516 history-base points were known. Separate raw-base history MAE was 1.035, vs full 1.117 and ROLE 1.116. This thin fallback stratum is especially exposed to missingness.

| 2,387 known of 3,065 provider cases | MAE | RMSE | Prediction minus actual |
|---|---:|---:|---:|
| Raw provider | 1.1801 | 1.6527 | −0.1923 |
| Full | 1.1987 | 1.6715 | −0.2000 |
| ROLE | 1.2026 | 1.6783 | −0.1872 |

The W14 native edition 9cb7c4c4 had 129 known and 22 unknown of 151 offers. The existing 8be0c562 supplemental version used for the study had 144 known and seven DNP. Across all W14 receptions, 215 native known values agreed exactly, 116 unknowns gained statistics, 46 became statistical DNP and 54 remained unknown. ROLE reception-only first six changed from 1–3 +2 U to 3–3 on unchanged selections. Keep both editions. No later labels enter training.

## Earlier pregame evidence

The original PR 28 masked sources yield eight snapshots. Only events still pregame at that snapshot enter. Commit and generation times cannot authenticate original quote publication, ordinary/alternate tier or pregame server storage. No contemporaneous W1–3 boards were recovered. No W4 or combined W5 game-mask ranking.

| Separate evidence | Points / known | Offers / known | ROLE ordinary Under | Full ordinary Under |
|---|---:|---:|---|---|
| W4 last retained, two games | 49 / 29 | 27 / 25 | 2–2 +1 U | 3–3 +1 U |
| W5 last retained, 15 games | 399 / 214 | 177 / 154 | 25–24 +7 U | 30–26 +10 U |
| W5 excluding first stale game | 375 / 199 | 165 / 143 | 23–23 +7 U | 26–25 +10 U |
| W5 separate stale pre-slate | 391 / 208 | 40 / 38 | 7–7 | 9–7 |

W5 last retained overlaps the two sensitivities. It is one six-snapshot view, including the stale opener, with the shortest generation lead just 57 seconds. The stale whole-board ROLE mixed reception subset was 1–2. Its separate receptions-only list was 4–4 and the first six 3–3. No reconstruction is backdated or added to W6–14.

## Prospective handoff

Registration ba45a0d29b703c1647e673d65e85708e8d2a898b. Pregame inputs and historical list freeze 4b8f181d082d5837518f7ae4e29cc60976045b3c. W15 began before registration. Its [three preserved ROLE receptions](../website-challengers-20261217-v1/LISTS.csv) stay with that earlier study. No new W15 list. W16–18 use the existing Wednesday instrument and retain all missed windows. First assessment Dec 23, input cutoff 14:30 UTC, persistence deadline 16:00 UTC. A scheduled start alone cannot establish timely issuance.

If PR 33 lands, retrieve companions/REC-UNDER-<SHA256>.json inside the existing context-shadow artifact. Require genuine GitHub run, main commit, code, artifact digest, member, creation/completion and matching weekly proof. Count primary only when both complete server receipts precede the deadline and all origin checks pass. Preserve late pregame separately, missing after failure. The helper depends on the existing post-deploy context path succeeding and never retries a frozen origin. It adds no job. Actual future grading uses the published weekly grade revision after every game is final. Review and append any qualified supplemental edition separately. No current peer acceptance, public probability, production change or release authority follows.

## Reopen

Set N to the absolute path to this directory. Run public checks in this reporting checkout. For historical reconstruction run Python 3.12 without optimization from Website checkout eb737a324e6d75a59e671c1701e550aac62de669 with full original Git objects including PR 28 and reporting references. G is the already authorized aligned parent grade vector, never published here. Reproduction requires a fresh output directory. For test_history.py and future_grade.py use the PR 33 checkout with corresponding full Git history and matching grader. The native grade command checks statistical bindings only. Require independent publication audit separately.

```sh
(cd "$N" && sha256sum -c SHA256SUMS && python verify.py)
export PYTHONPATH="$PWD/tools:$PWD/pull"
OUT=$(mktemp -d)
python "$N/pre.py" "$OUT"
cmp "$OUT/ORDERS.json.gz" "$N/ORDERS.json.gz"
cmp "$OUT/LISTS.csv" "$N/LISTS.csv"
python "$N/verify.py" "$G"
python "$N/measure.py" "$G" "$OUT/RESULTS.json.gz"
cmp "$OUT/RESULTS.json.gz" "$N/RESULTS.json.gz"
python "$N/assemble.py" "$OUT"
python "$N/test_history.py"
# Only with an actual admitted research member and a later all-final grade
python "$N/future_grade.py" "$MEMBER" "$GRADE_COMMIT" "$GRADE_SHA256" "$OUT/statistical.json"
```
