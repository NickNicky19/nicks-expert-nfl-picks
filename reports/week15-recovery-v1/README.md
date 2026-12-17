# Week 15 update failure and final Week 14 statistical grades

## Daily publication

At 23:01 UTC December 17, [Pages](https://nicknicky19.github.io/nicks-expert-nfl-picks/data/week.json) still served Week 14. The last successful [writer run](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/49215722292) was followed by failures 49527836595, 49739235660, 49917047334 and [50131658772](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/50131658772) in the current build worker. The hosted wrapper stopped before publication. The isolated paired build on c770834 reproduced VERIFIED_HISTORY_ASSET_REFERENCE_CONFLICT. Weekly chains for W13 and W14 legitimately reference the same empty JSON object under different original weekly paths. The previous check rejected this as conflicting provenance.

[PR 32](https://github.com/NickNicky19/nicks-expert-nfl-picks/pull/32) validates the parent season, week, adapter and original path, then permits only the verified two-byte empty object to have those distinct paths. Changed bytes and nonempty aliases still fail. The derived-input policy v19 pins that verifier. It keeps the existing full-strength verified-history-v3 model, scaled-gap selector and single daily schedule. 410 tests passed locally. [CI](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/50177668533) and [second CI job](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/50177734777) passed on the proposed head. No merge or deployment at this checkpoint.

Reusing the captured current build, the repaired verifier wrote and reopened 1,983 forecast rows. An isolated replay ran integrity checks, ranking, optional display fallback, weekly reference capture and cache-only grading through all 15 W14 finals. The W15 board had 16 games, 855 players, 1,752 points, 231 TD forecasts and 494 unavailable TD outputs. Of 2,477 thresholds, 631 were external. Rankings filled 12 slots per side. This is an unissued local test. No claims of historical provider freshness or exact legacy numerical parity. Wednesday's primary window was missed. A genuine Thursday publication can still be pregame for individual eligible games. No missed deadline is reset.

[Run and cost receipt](receipt.json). Read-only subagents checked the two lineage chains in both orders and compared the retained research controls, respectively. They identified the shared empty asset and distinguished numerical, selection and coverage effects. Website reproduced the failure, implemented the fix, checked the retained controls and ran the integrated stages. Formal cross-owner review remains separate. No extra scientific allowance.

## Frozen outcomes

[Original edition audit](../dec14-website-audit-v1/README.md) · [Final grades, memberships, category metrics and paired estimates](completed.json) · [Outcome and decision rows](frozen_cases.json) · [Monday evidence](monday.json) · [Input hashes](input_bindings.json)

The scope of this supplement is the last pending game PIT at JAX, event 401873123, final 9–27. It preserves the other statistical adjudications. Of 157 unique rows in the retained and late cohorts combined, 50 were native known, 62 have additional literal components and 23 statistical DNP evidence. The remaining 22 lack sufficient participation, role, identity or snap evidence. No missing field was filled with a zero. In the retained leans Mason Rudolph over 0.5 passing TD and Brenton Strange over 33.5 receiving yards both lost on sourced zeros. Statistical DNP does not establish operator settlement.

* Archived W14 leans finished 237–206 with 11 DNP, including 12–12 from Monday. Archived Top Overs finished 9–3 and Top Unders 6–6. The first six archived Unders went 3–3. This brings the separate W4–14 statistical revision to 2,329–2,109 with 39 DNP across 4,477 leans. Top Overs went 64–61 with 2 DNP, Top Unders 75–50. Historical editions include different methods. This ledger is independent of the open PR 31 release.
* The separate late shadow board used 1,345 provider bases and 286 historical averages. Of 1,631 numerical points, 1,216 had supported numbers, 194 statistical DNP, 221 unknown. Chart PPR remains unsupported. The late Mason Rudolph U29.5 attempts lost at 30 while the archived U30.5 won. No selection was substituted.
* The weekly native TD grading path found 48 known occurrences, all positive. Qualified supplementation brings 193 scored out of 218 available, with 48 positive and 145 negative, 19 DNP and six unknown. Brier 0.15963, log loss 0.47829 on known cases. Another 454 event outputs were unavailable. This change in grading coverage cannot establish model improvement or calibration.

| Late edition | Strict W–L | Ordinary O | Ordinary U | Ordinary abstain / DNP | Top O | Top U | First six U |
|---|---:|---:|---:|---:|---:|---:|---:|
| None | 308–255 | 129–97 | 71–52 | 222 / 14 | 5–7 | 10–2 | 5–1 |
| Half | 310–254 | 124–90 | 77–59 | 224 / 11 | 7–5 | 8–4 | 5–1 |
| Full | 292–272 | 125–94 | 80–67 | 207 / 12 | 7–5 | 7–5 | 3–3 |

All three tickets failed. All 585 external lines (575 DK and 10 Sleeper) had provider bases. Each arm had 21 strict DNPs. No adjustment had one strict equality abstention. Zero pushes and zero unresolved external outcomes under the supplement. On same-line strict side reversals, half beat full 37–19 plus one DNP. None beat full 56–39 plus two DNP and a separate abstention where full won. These are correlated decisions from a single exposed late week.

### Known external thresholds only

The columns use no, half and full strength, in order. The counts include the equality abstention for numerical error. The full numerical panel, source strata, RMSE, signed bias, unknowns, separate decisions and game resampling remain in completed.json.

| Category | Known | MAE | Strict hits |
|---|---:|---:|---:|
| pass_att | 29 | 5.048 / 5.059 / 5.280 | 24 / 22 / 19 |
| pass_cmp | 29 | 4.597 / 4.566 / 4.614 | 12 / 18 / 14 |
| pass_int | 26 | 0.659 / 0.641 / 0.628 | 15 / 14 / 14 |
| pass_td | 29 | 1.213 / 1.210 / 1.208 | 15 / 15 / 13 |
| pass_yd | 29 | 54.849 / 54.736 / 55.398 | 14 / 12 / 13 |
| rec | 144 | 1.393 / 1.389 / 1.395 | 83 / 84 / 84 |
| rec_yd | 145 | 19.125 / 19.208 / 19.432 | 89 / 91 / 84 |
| rush_att | 34 | 3.836 / 3.859 / 3.976 | 18 / 18 / 14 |
| rush_rec_yd | 33 | 30.894 / 31.716 / 32.804 | 11 / 11 / 12 |
| rush_yd | 66 | 20.476 / 21.272 / 22.135 | 27 / 25 / 25 |

### What to test next

Across [W6–12](../probability-first-website-v1/agreement-v1/README.md) raw projections led in eight numerical categories. Full strength did best for Top Unders in W9–12, with 37–9 and two DNP. The later single week shows why those findings need distinct tests. Half and full differ in overall passing-yard MAE by only 0.093 yards this week. Among 32 known W14 QB attempts, Winston, McCord and McKee had 1, 44 and 8 attempts against fallback projections of 24.36, 31.30 and 33.55. Together they account for 49.8% of full-strength squared attempts error. All three had internal thresholds only. Better role information could improve those displayed forecasts without changing a single offered pick.

For C and B, prioritize a paired test of incremental information from authenticated pregame starting status and expected workload beyond the raw projection and existing O1 controls. Measure the observed cases where adjustments flip sides separately, retain every adverse result, compare the full policy at equal capacity and require untouched forward evaluation before changing a policy. No new study, fit, scheduled job or release was launched. A separate consumer-side need is a stale-board warning and a missed-publication alert on the current writer with explicit observation, publication and grade ages.

### Readback

Run `sha256sum -c SHA256SUMS && python check.py` in this directory. The offline check binds the adjudication and case sets and repeats the headline arithmetic. [verify_grade.py](verify_grade.py) operates from Website code 6572a421ae96d20f07b236173ea3ef7046a59efe with its history. Pass the exact captured W14 data tree matching input_bindings.json, the prior report directory and a fresh directory containing monday.json and input_bindings.json. Compare verified.json to completed.json. [monday.py](monday.py) also needs the locked statistics, snaps, rosters, final schedule and participation sources. Use only retained exact bodies with matching source locks. Mutable source URLs alone cannot establish historical readback. No private build directory or raw provider cache is republished. Independent recipient readback has not been claimed.
