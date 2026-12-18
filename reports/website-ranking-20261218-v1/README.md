# Does a different order help the same Website picks?

**Keep the Website unchanged.** Ranking by players’ earlier forecast errors warrants a forward check for the first three and six Unders. No new method improved the all-six weekly record. The six weeks with eligible error history produced three more first-three wins but one fewer Top 12 win. No result establishes dependable 90% accuracy.

[Weekly records](WEEKS.md) · [Ordered picks](ORDER.csv) · [Matched comparisons and uncertainty](DEPTH.csv) · [Receivers](RECEPTIONS.csv) · [Machine results](RESULTS.json.gz) · [Protocol](PROTOCOL.md) · [Checks and costs](EXECUTION.json)

## Where the gain occurred

The live order ranks forecast gaps divided by the category scale. ERROR reduces the priority of players with large prior forecast errors relative to their category and raises priority for players whose errors were smaller. It uses only earlier outcomes visible in each pregame board, with four category pseudo-observations. The first three boards lacked sufficient history. No outcome from the grade vector enters ordering.

| Under product | Website W6–14 | ERROR W6–14 | Website W9–14 | ERROR W9–14 |
|---|---:|---:|---:|---:|
| First 3 | 18–9 | 21–6 | 13–5 | 16–2 |
| First 6 | 35–18 | 38–15 | 25–11 | 28–8 |
| Top 12 | 72–33 | 71–34 | 52–18 | 51–19 |
| Top 24 | 131–80 | 129–82 | 94–47 | 92–49 |
| All six correct | 1/9 | 1/9 | 1/6 | 1/6 |

Records count statistical wins and losses. Each W6–14 first six has one unknown. Each Top 12 has one unknown and two statistical DNPs, both DNPs in W9–14. Each Top 24 has three unknowns and two DNPs, with one unknown and two DNPs in W9–14. No half-line pushes or verified venue settlements. Unknown quote clocks and ordinary versus alternative market types limit interpretation.

* W9–14 had 309 eligible Under choices, 276 with error support. All 18 first-three choices had support, covering 5.8% of that pool, and were in 18 distinct games. Eight were passing attempts. The six new choices went 6–0 versus 3–3 for those displaced. Net +16.67 percentage points, game delete-one SE 8.42 points and week SE 7.45. Omitting one week at a time gives +13.33 to +20.00 points. Results include 12–0 on exposed W9–12 and only 4–2 on the two later v3 boards. There were no unresolved first-three outcomes. This is an exploratory secondary result among multiple comparisons, not an estimate for any individual future player.
* W9–14 first six had 34 supported and two fallback scores, and 13 replacements went 11–2 versus 8–5. Net +8.33 points with a 7.14-point weekly SE. It lost a leg relative to full in W9. The previously tested RAW method went 27–9 and ROLE went 25–11. ERROR added one win over RAW, without improving weekly ticket success.
* The prespecified primary test AGREE ranks by the weaker signed margin of ROLE and full on the same Website player-prop. It reached 74–31 versus 72–33 on W6–14, with one unknown and two DNPs each. Ten added bets went 6–4 and displaced bets 4–6. The +1.90 point difference has a game SE of 1.77 and a week SE of 1.26. Both additional wins came from W7–8. W9–14 tied at 52–18 and the earlier standalone ROLE system reached 75–30 across nine weeks. AGREE hurt Top Overs at 47–57 versus 52–52. Top Over records each omit four DNPs. Avoid replacing the existing ranker.
* SPREAD moved distinct games earlier within the same 12. Its six-leg lists covered 54 distinct games versus 50 for full but recorded 34–19 versus 35–18, both with one unknown. More distinct games did not improve the all-hit result.

## What stayed fixed

The ten scaled categories share one list per side, with unchanged eligibility, bookmaker, player, line, side, points and one-best-prop choice per player for each new ordering. The controls ROLE and RAW retain their own earlier choices. Across all 490 eligible Under and 642 eligible Over slots, the new orderings all return the same 285–195 and 314–305 as full, respectively. There are seven unknowns and three DNPs on Unders and 13 unknowns and ten DNPs on Overs. The full-board numerical errors, ordinary directions and probability evidence remain those of the [parent study](../website-challengers-20261217-v1/README.md). No point prediction, probability or model fit changed. Numerical comparisons preserve the unadjusted provider benchmark. Ranking positions are not calibrated probabilities.

W1–3 missing, W4 partial and W5 stale are excluded. These are nine single pre-slate historical snapshots covering mixed editions, not sequential in-game lists. W6–7 model tags are unknown, W8 classic, W9–12 strict v2, W13–14 late verified v3. The procedures use original offer ages and game-start limits from the [board freeze](../website-challengers-20261217-v1/FREEZE.md). Earlier-role survivorship, incomplete history, multiple comparisons and common games limit generalization. No promotion or membership changes in existing studies.

## Separate receiving diagnostic

The [frozen grouping](RECEPTION_PROTOCOL.md) compares the identity of the only QB with positive projected attempts in consecutive team boards. This is a provider expectation proxy. It cannot establish starter, injury or participation status.

* W7–14 had 20 changed and 181 stable team pairs, with 29 unclassified. The 277 affected reception rows included 41 history bases and 236 provider rows. The latter had 179 known, 53 unknown and four DNPs. Stable provider rows had 1,678 known, 461 unknown and 32 DNPs.
* Raw reception MAE was 1.198 changed versus 1.182 stable. The +0.017 difference had a 0.102 game-block SE and changed sign across week omissions. Full MAE was 1.210 versus 1.206 and ROLE 1.205 versus 1.210. On strict W9–14 the raw difference was +0.042 with game SE 0.108. There is no clear basis for an automatic penalty or attribution to the QB.
* Existing paired reception probability estimates scored 0.2533 versus 0.2521 Brier for provider versus revised volume on 62 known change cases, and 0.2563 versus 0.2639 on 540 stable cases. All four exceed the 0.25 reference. The revised 60% screen recorded 14–12 with two unknowns for changed and 165–132 with 11 unknowns and six DNPs for stable. No confidence label follows.
* W15 had 30 comparable teams, zero changes and two unknown. The boards lacked complete origin-qualified route, target-share denominator, depth, defensive assignment and confirmed inactive histories. They cannot support those tests. Do not backfill them from later games.

## Week 15 freeze and readback

At 00:45:25 UTC December 18 GitHub returned the exact frozen 34,388-byte RANKS.json.gz from commit 68de05575f2209898d4ec4a34a914f2dfa5d2ab6. First scheduled kickoff was 01:15 UTC. This is research using the December 17 23:11:02 UTC input packet from main 42ec4e04dc96ed9aec63ee480c4f1bb3b079c148. It cannot restore an earlier primary origin. No W15 grades were used. Of 72 eligible Unders and 92 Overs, 67 and 89 had enough prior error history respectively.

| ERROR Under | Saved DraftKings line | Existing point | Previous rank | Prior error observations |
|---|---|---:|---:|---:|
| Patrick Mahomes | 33.5 pass attempts | 26.07 | 1 | 9 |
| C.J. Stroud | 37.5 pass attempts | 30.88 | 3 | 8 |
| Anthony Richardson Sr. | 48.5 rush yards | 21.63 | 2 | 1, fallback |
| Jared Goff | 33.5 pass attempts | 28.50 | 7 | 8 |
| Cam Ward | 22.5 completions | 17.71 | 5 | 8 |
| Jordan Love | 32.5 pass attempts | 28.03 | 9 | 6 |

AGREE kept the original six Under bets in a different order. ERROR moved Goff and Love ahead of Lamb and Tate. All original selections remain permanently separate. No scheduler or deployment was changed. The read-only follow-up refuses incomplete finals, requires live grader parity, and preserves every slot. The next available genuine all-final production edition is needed.

## Reproduction

Keep the reporting tree together. Set F to this directory. Use Python 3.12 with assertions, the parent Website analysis checkout at 6572a421ae96d20f07b236173ea3ef7046a59efe and pinned Git objects. The outcome vector stays restricted and is the unchanged vector from the December 17 parent. Use fresh destinations. The public check requires only this and the parent reporting directories.

```sh
(cd "$F" && sha256sum -c SHA256SUMS && python check.py)
python "$F/test_rank.py"
python "$F/rank.py" "$FRESH"
cmp "$FRESH/RANKS.json.gz" "$F/RANKS.json.gz"
python "$F/qb.py" "$FRESH/QB.json"
cmp "$FRESH/QB.json" "$F/QB.json"
python "$F/history_check.py"
python "$F/evaluate.py" "$ORDERED_GRADES" "$FRESH/results.gz"
cmp "$FRESH/results.gz" "$F/RESULTS.json.gz"
python "$F/check.py" "$ORDERED_GRADES"
# In the matching live grader checkout, tested at 45846e307c6a0d2e3356ecc7e1a76a494bd10651
python "$F/test_later.py"
python "$F/later.py" "$FINAL_COMMIT" "$GRADE_SHA256" "$FRESH/next.json"
```

The public results include memberships by zero-based frozen row index, category summaries, matched capacity, common and differing slots, and uncertainty. DEPTH.csv uses fractions for rates and errors. The public CSV has one line per ordered slot per method, so repeated bets are not additional trials. Experimental support and fallback counts refer to the ranking signal. Registered alternatives and the Website production originals remain separate. Independent B review and C intake are pending.
