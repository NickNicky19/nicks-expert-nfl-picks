# KC at Los Angeles, Thursday Week 13

Kansas City won 17–10. Website issued 98 numerical points and 10 uncalibrated anytime-TD event outputs. The 37 further target slots all had unavailable anytime-TD projections. The exact chart-PPR contract had no issued rows. The frozen algorithm was full-strength verified-history-v3 with the scaled-gap selector.

The native grader resolved 52 numerical outcomes. Revision 1 admitted 68, 15 statistical DNPs and 15 unknowns. Revision 2 admits 80, 16 statistical DNPs and two unknowns. All 80 known numerical observations had provider bases. The 18 history-based forecasts comprise all 16 DNPs and the two unknowns. Venue settlement remains unverified.

| Category | Known / issued | DNP | Unknown | Website MAE | RMSE | Bias (forecast − actual) | Raw provider MAE, paired |
|---|---:|---:|---:|---:|---:|---:|---:|
| pass_att | 2 / 2 | 0 | 0 | 11.270 | 11.325 | +1.110 | 9.400 |
| pass_cmp | 2 / 2 | 0 | 0 | 7.965 | 7.965 | +0.045 | 6.555 |
| pass_int | 2 / 2 | 0 | 0 | 0.985 | 1.031 | -0.305 | 0.975 |
| pass_td | 2 / 2 | 0 | 0 | 0.835 | 1.074 | +0.835 | 0.910 |
| pass_yd | 2 / 2 | 0 | 0 | 93.820 | 93.928 | +4.510 | 79.100 |
| rec | 23 / 30 | 7 | 0 | 1.059 | 1.647 | -0.012 | 1.029 |
| rec_yd | 23 / 30 | 7 | 0 | 13.106 | 19.113 | +0.970 | 13.996 |
| rush_att | 6 / 7 | 0 | 1 | 3.633 | 4.418 | +0.410 | 3.267 |
| rush_rec_yd | 10 / 11 | 1 | 0 | 15.766 | 20.659 | +0.868 | 15.622 |
| rush_yd | 8 / 10 | 1 | 1 | 15.054 | 19.475 | +0.146 | 15.614 |

**Thresholds.** Across 58 original external thresholds the strict comparison scored 19–13 Over and 12–13 Under with one point-equals-line abstention. Ordinary margins scored 13–9 Over and 8–9 Under with 19 abstentions. All selected external outcomes were known and none pushed. DraftKings and Sleeper provenance and unclassified offer status are retained on the individual records. The 40 internal thresholds have separate direction and uncertainty counts. No original bookmaker quote timestamp is authenticated.

**Anytime TD.** The player appearance and rushing/receiving TD components support 10/10 issued probabilities, one YES and nine NO. Brier score was 0.0784192 and mean log loss 0.273504. The other 37 players had no probability to score. One game cannot establish calibration.

**C scientific originals.** C issued 17 reception means. Sixteen overlap the Website in event, athlete, role and target. All 17 now have a statistical actual. On the 16 matched rows C’s MAE/RMSE/bias were 0.974596/1.402212/+0.120297 versus 1.120000/1.766660/−0.207500. On 12 compatible external thresholds C scored 11–1 strict and 7–0 ordinary with five ordinary abstentions. Website scored 5–6 with one strict abstention and 4–5 with three ordinary abstentions. These are postgame receiver-only diagnostics at the saved Website line. C did not publish these as original side picks. The mean supplies no probability. C-only John FitzPatrick had zero catches. Fourteen Website reception rows were outside C’s supported population. C’s original readback and the failed hosted-proof run have separate receipts. Website inputs were available by 00:17:21Z and C observed native status at 00:40:03Z. C remained excluded from the registered common panel. All 16 paired rows are from one game, with no independent game-cluster interval.

**Source evidence.** Final ESPN and the immutable final Website board agree on the event, teams and score. The strict Sleeper cache was observed on December 4 at 21:56:25Z. Supplemental fields use explicit event/player/role/season/week scores in the ESPN box or a named nflverse game-week row with appearance evidence. The nflverse weekly box was last modified December 4 at 17:54:24 UTC. The week-specific roster and snap tables were last modified at 07:01:51 and 12:01:02 UTC. Individual source observation clocks and hashes are in SOURCE_LOCK.json. Rushing plus receiving requires both components. The second revision additionally binds four ESPN game logs with explicit event rows to independent snaps, team/opponent and final score. This resolves Ronnie Rivers, Jaydn Ott, Jack Stoll and C-only John FitzPatrick. Justin Fields has an explicit team/event roster didNotPlay field. Seven other players have dated official reserve transactions plus W13 reserve status and no contrary game appearance. Nate Carter’s two projections remain unknown. His practice-squad status, absent game-log entry and absent snap entry do not settle participation.

**Whole-slate selections.** The immutable 12 Overs and 12 Unders span ten games. Each was still scheduled when the scoreboard was observed on December 5 at 03:09:28Z. There are 24 pending legs and six pending first-six members. The initial full-slate snapshot preserves all original line sources and order. Future grade revisions use those members. Thursday KC–LAR supplied none of the 24.

The source lock identifies revisions of all inputs. The compact statistical evidence and grade bodies are retained in the established private exchange. Current ESPN and release-asset URLs may change after this receipt. The archived normalized fields support offline replay. Original raw third-party bodies were read in the grading environment and are excluded from the exchange package. The private locator is on the authorized owner exchange.

Run the following from the repository root. The first command reproduces the summaries from retained witnesses. The second additionally validates original source hashes, native grader parity, append-only grade conservation, and all re-extracted witnesses when the locked source directory is available.

```sh
python reports/probability-first-website-v1/w13-thursday/grades/grade_originals.py verify
python reports/probability-first-website-v1/w13-thursday/grades/check_native.py /path/to/locked-source-bodies
```
