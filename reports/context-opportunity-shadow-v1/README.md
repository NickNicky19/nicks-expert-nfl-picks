# Website context and passing-yard opportunity study

**Decision: keep the released verified-history-v3 full-strength policy.** Website issued 48 genuine passing-yard shadow forecasts for W13 and verified their immutable bytes before the first kickoff. Of 51 scheduled QB queries, 47 used the opportunity procedure, one used the control fallback and three had no point. The 20:22:43 UTC issue was after the Wednesday deadline. The later cross-category rankings and their first-six Under prefixes were separately frozen at 20:27 UTC. Both packets await qualified final statistics. [Point packet](w13-capture/qb-shadow.json) · [Ordered selections](w13-companions/selections.json.gz) · [Remote readback](evidence/REMOTE_FREEZE_READBACK.json)

## What changed in historical decisions

O1 estimates opponent effects on pass volume and yards per attempt separately. Both terms use earlier, paired QB histories and start from the exact provider or historical-average base. O0 is the literal saved full-strength point. For ranking, only the QB passing-yard lane changes. All other lanes use their reference inputs. Neither arm consumes weather or injury status. [Frozen formula, clocks and decision rule](PROTOCOL.md)

| Historical passing yards | Known paired | Unknown with point | Missing point | O0 MAE | O1 MAE | O1 minus O0, game-cluster 95% interval |
|---|---:|---:|---:|---:|---:|---|
| W6-7 | 58 | 22 | 0 | 54.71 | 54.62 | -0.09 [-1.34, +1.07] |
| W8 | 26 | 14 | 0 | 65.16 | 64.05 | -1.11 [-3.51, +0.84] |
| W9-12 | 115 | 63 | 13 | 60.31 | 60.27 | -0.04 [-1.36, +1.37] |

W6–7 use an unidentified historical build, W8 the classic FG-identity version, and W9–12 the strict-v2 lineage. The four later weeks were already exposed. Their 0.04-yard MAE reduction falls short of the protocol’s one-yard materiality threshold, with uncertainty spanning both directions. Provider-base MAE fell by 0.11 yards on 112 known outcomes. Fallback-base MAE rose by 2.52 on three known outcomes, with 59 more unknown. Overall RMSE moved from 75.37 to 75.27 and signed bias from +6.27 to +5.53 yards. O1 was above/below/equal to the actual on 58/57/0 known cases versus 59/56/0 for O0.

| W9–12 product | O0 | O1 |
|---|---|---|
| Passing-yard strict Overs | 31–31 + 1 unknown | 32–35 + 1 unknown |
| Passing-yard strict Unders | 25–23 + 1 unknown | 21–22 + 1 unknown |
| Passing-yard ordinary Overs | 25–28 + 1 unknown | 25–25 |
| Passing-yard ordinary Unders | 17–19 + 1 unknown | 17–18 + 1 unknown |
| Ordinary abstentions on offered lines | 21 | 26 |
| Whole-board Top Overs | 24–18 + 5 unknown, 1 DNP | 24–18 + 5 unknown, 1 DNP |
| Whole-board Top Unders | 36–9 + 3 unknown | 36–9 + 3 unknown |
| All-hit first-six Under weeks | 1 of 4 | 1 of 4 |

The later ranked lists shared 47 of 48 memberships on each side. In W8 the control Top Overs scored 5–7 and O1 scored 4–7 with one unknown. The ticket is the original ordered prefix of each arm’s pre-slate list. Prefixes from later batches describe separate list updates. The statistical results establish neither bookmaker settlement nor ticket payout.

| Week | O1 Top Overs H–M | O1 Top Unders H–M | Under first six |
|---|---|---|---|
| 6 | 4–7 + 1 unresolved | 8–4 | FAIL |
| 7 | 8–4 | 6–5 + 1 unresolved | FAIL |
| 8 | 4–7 + 1 unresolved | 6–6 | FAIL |
| 9 | 5–5 + 2 unresolved | 10–1 + 1 unresolved | FAIL |
| 10 | 7–4 + 1 unresolved | 7–4 + 1 unresolved | FAIL |
| 11 | 7–4 + 1 unresolved | 8–4 | FAIL |
| 12 | 5–5 + 1 dnp + 1 unresolved | 11–0 + 1 unresolved | ALL_HIT |

The case file contains both arms’ actual-line strict and ordinary decisions on identical offers, including control abstentions. The metrics file contains per-week and historical-model-period category results, base strata, coverage, signed error and paired game-cluster intervals. The selection files retain ordered memberships, same-offer control states, overlap, first-six outcomes and each arm’s frozen started-game slots. There are 44 supported sequential updates across W8–12. Inferential units are games or whole weeks. Missing outcomes may be selective. [Cases](grades/case-grades.json.gz) · [Metrics](grades/metrics.json.gz) · [Weekly lists](grades/lists-graded.json.gz) · [Sequential prefixes](grades/sequential-graded.json.gz) · [Week-cluster summaries](grades/selections.json)

W1–3 lack recovered pregame boards. W4 is partial and W5 exceeds the common-origin age cap. W6–12 use the original boards and historical roster proxies. These results do not reconstruct historical v3 event membership. Passing TDs, completions, attempts, interceptions, rushing yards, rushing attempts, receptions, receiving yards and combined yards retain reference-only behavior and have numerical and selection accounting in the metrics. The inherited anytime-TD event bypasses the factor and has a separate unchanged event scorecard. Exact chart-PPR remains unsupported. [Native event scorecard](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/13a63adf9630b4d0f4b83bdcbfcb061771a87861/reports/matchup-strength-2026-w1-w12-v1/native/anytime.json.gz)

## Completed strength study

The seven-week native execution succeeded at ee6f2f3d. On the W9–12 provider panel, no adjustment had the lowest MAE in nine of ten categories. Passing attempts favored full strength on provider rows and half strength when eligible fallback rows were included. Half strength led eight ordinary-margin categories, with varying selection populations. In order of none/half/full, each arm’s full-board Top Overs scored 27–20, 23–20 and 24–18, including one DNP per arm and 0/4/5 unknown. Top Unders scored 31–14, 34–11 and 36–9 with three unknown per arm. Each first-six procedure had one all-hit week out of four. Full strength’s observed 80% Top Under rate concerns 45 decided picks per arm. All W9–12 outcomes were exposed. [Hosted native run](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/46937095569) · [Native result bodies](https://github.com/NickNicky19/nicks-expert-nfl-picks/tree/13a63adf9630b4d0f4b83bdcbfcb061771a87861/reports/matchup-strength-2026-w1-w12-v1/native)

B independently reopened the 5,239,984-byte hosted artifact (15638770626, SHA-256 dfbb533920cf8c1974dae65b59f30a4da98ea95d93840a15194f0949b208729f), reproduced 90 strength lists, checked 44 original lists, 45 first-six prefixes and 44 sequential updates within the delivered scope, as well as the provider intervals. The later-corrected W6 proxy extension in the Website branch is outside that B receipt. The authentic historical v3 lane remains unavailable. B’s prior PASS applies to the named strength outputs. B subsequently checked the successor and C acknowledged its scoped result. [Follow-through receipt](CAPTURE_RELEASE_REVIEW_V1.json) [B review](https://github.com/NickNicky19/NFL-forecasting-V2/blob/0cca3ab3b330489fba671c765f330d7e541c4738/reports/website-w1w12-strength-review-20261202/B/provider-v1/README.md)

## Source qualification and live context

Both original context examples reproduced byte for byte. All 28 original tests passed, and all four original review probes exposed their reported admission gaps. Website v2 isolates unbound target/injury relationships, reopens exact pinned player-game actuals, checks neutral-site field agreement, labels unverified coordinates, and compares raw NWS hourly/grid revisions with the earliest claimed observation. The event-specific roof decision stays unknown unless sourced. A matching hash verifies bytes only. [Tests](evidence/admission-tests.log) · [Four original probes](evidence/original-probes.json) · [Original package, workbook and attempts](evidence/nfl_matchup_context_package_20261202.zip)

Both factor reconstructions matched 1,499 numerical targets, 1,424 traces, 1,226 provider bases, 273 fallback bases and 7,385 distinct player-week-category peer observations. The versioned second check bound category, opponent, position and target average for all 1,499 targets. Missing event IDs affect 1,131 distinct peer observations and 1,201 target factors. Twenty-five factors were neutral without qualifying evidence. The audit graph includes one membership conflict exclusion. No team/week pair with multiple explicit event IDs was found in the inspected peer graph. Missing IDs remain unassigned. Dart’s 20 yards on five attempts stands; the 230-yard comparison is one other historical observation. The later injury-exit annotation enters neither numerical history. [Source graph and audit](evidence/factor_audit_summary.json) · [Identity limits](evidence/factor-identity-scope.json)

The new W13 capture bound 14 of 14 events. Eight had a source-matched venue location and fresh hourly coverage for the four-hour window, with NWS grid series and their own per-field validity. Six lacked a unique matched coordinate row under the executed parser. Partial, stale and missing weather counts were zero within that partition. The supplied late MetLife example has a different capture identity. It remains separately available for diagnostic review. The 145 board-reported restriction rows cover 58 WR, 41 RB, 32 TE, 13 QB and one kicker. QB-specific relation references distinguish the target, teammates and other quarterbacks. The source cannot authenticate complete offensive-line or opposing-defender availability, role changes or unreported health. No weather or injury coefficients were used. [Capture and NWS bodies](w13-capture/) · [Event-bound relationships](w13-companions/relations.json.gz)

Production served verified-history-v3 at full strength at 20:28:54 UTC. The original output bytes matched the shadow reference board. The capture integration is prepared on the research PR and publishes separate artifacts after successful deployment using the existing job. It has no production forecast or ranking consumer. W13 Wednesday remains missed. The next shared-calendar Wednesday is December 9, with the Website cutoff at 08:30 CST (14:30 UTC) and issuance deadline at 10:00 CST (16:00 UTC). Receipt of an early, late or missing packet is recorded at its actual horizon. The incumbent strength study’s December 2/9/16/23 schedule is unchanged. [Served-byte receipt](evidence/served.json) · [Frozen successor protocol](PROTOCOL.md)

## Reproduction

Use a full checkout with Python 3.12 and the repository requirements. The retained historical result commit must be available in Git. The verification directory must be new and outside the checkout. The full verifier reopens original source bodies, checks the eight live weather captures and actual issued points, rebuilds the factor audit and regenerates the historical lists, prefixes and grades byte for byte.

```sh
python -m unittest discover -s tests -p test_context_shadow_v2.py -v
python tools/context_shadow/verify.py --full /tmp/website-context-verify-new
```

[Website execution and review scope](EXECUTION.json) · [Source packet commitments](frozen/FREEZE.json) · [Grade commitments](grades/GRADES.json)
