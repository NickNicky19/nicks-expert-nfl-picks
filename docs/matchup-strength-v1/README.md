# Fixed-input zero repair and frozen three-strength study

The 44-row INT sensitivity reproduces the supplied workbook: all 44 before factors/support counts and all 44 after values match; 42 factors changed (30 of 32 provider rows and all 12 history-fallback rows). The 48 explicit zeros were added under the separate history contract; 40 positive values corroborated native values and counted once. This is a partial source repair, not an accuracy gain or a count of changed picks. Original native caches, forecasts, selections and grades remain unchanged.

## Versions and timing

- Workbook SHA256 `b0fe332b765cd0ef72887e06f36debef76829089e4f3ceb563f0ed85d93d0762`; sensitivity source `ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f`. [Independent numerical sensitivity](../../output/data/matchup-strength-v1/INT_ZERO_SENSITIVITY_V1.json) and [metadata annotation V2](../../output/data/matchup-strength-v1/INT_ZERO_SENSITIVITY_BINDING_V2.json). V1 is retained byte for byte. Its trace defaults omitted season/cutoff/arm labels; V2 fixes those labels without rerunning or changing numbers.

- The separately declared W12 control uses complete retained Nov 25 source `6815eaa3e3b57eacc4833f43a5710c7bc09d49a5`, 11 prior-week caches, and the same 67 referenced supplemental source files, all hash checked. Actual hosted publication fence 23:02:27.8331881Z and job completion 23:03:00Z support the new counterfactual decision clock **2026-11-25 23:03:01 UTC**, before the earliest 01:00 UTC kickoff. Original board generation remains 23:02:15Z. No timestamp is reassigned to its original issuance. Original quote clocks are unknown.

- The original full factor roster was not retained. Both native-proxy and repaired-proxy controls hold the published 837-player roster fixed; this is explicitly a cohort proxy, not authenticated historical membership. Their 1,671 existing numeric query rows use the same prior-week history, literal saved provider values, formula and roster. Missing original query/provider fields are not invented. Event-membership repair is a separate version and is excluded from this experiment.

- On this different Nov 25 snapshot, fixed-proxy zero additions change **41 factors,39 forecasts and8 fallback bases**. That does not conflict with the44-row/42-change Dec 1 workbook fixture. [Fixed-input repair diff](../../output/data/matchup-strength-v1/FIXED_PROXY_REPAIR_DIFF_W12_V1.json) is separate from the mixed-vintage [original-to-proxy-control diff](../../output/data/matchup-strength-v1/ORIGINAL_TO_DECLARED_PROXY_CONTROL_DIFF_W12_V1.json). The latter cannot be attributed solely to repair.

## Study disposition

Exactly alpha 0,0.5,1 were frozen before grading, using each control's exact base and clipped/rounded factor with native Python arithmetic. Raw provider and the literal original published point are reference views. Raw provider and alpha 0 overlap on provider-base rows; history-fallback rows remain a separate stratum. Alpha1 reproduces its declared corrected control exactly. The original retained ranking also reproduces its own list membership and points; this mechanical parity does not authenticate its original factor cohort.

**All strength products remain SHADOW.** W12 is exposed, incomplete, conditional descriptive evidence. No development-based practical promotion tolerance was available before scoring; no favorable threshold is invented afterward. There are no new fits, issued research forecasts, probability products or live activation. A correction release has a separate technical/source validity route.

## W12 numerical and same-offer views

The primary predeclared objective is pass_int legacy-point MAE, not a claim that the point is a calibrated mean or median. Native W12 outcomes plus exactly two separately reviewed grading-only adjudications are used: Allen passing-TD zero and Higgins receiving-yard statistical DNP. Neither adjudication is fed backward into model inputs. All other missing components remain unknown. Original ordinary/alternate offer classifications are not retained for this frame; these offers remain UNCLASSIFIED, with DK/Sleeper sources reported separately. “Ordinary margin” below identifies the website margin rule, not authenticated ordinary-market classification.

| Category | Known / available | MAE alpha 0 | MAE alpha 0.5 | MAE alpha 1 | Alpha1 strict O / U / combined W–L, decided | Unknown numerical |
|---|---:|---:|---:|---:|---|---:|
| anytime_td | N/A | N/A | N/A | N/A | ANYTIME_TD_FACTOR_BYPASS_NO_STRENGTH_ARM | N/A |
| fpts | N/A | N/A | N/A | N/A | NO_EXACT_FPTS_NUMERIC_PROP_IN_FROZEN_BOARD | N/A |
| pass_att | 30 / 52 | 7.2963 | 7.2177 | 7.1637 | 4–3 / 7; 14–5 / 19; 18–8 / 26 | 22 |
| pass_cmp | 29 / 51 | 4.9914 | 4.9869 | 4.9786 | 5–7 / 12; 8–6 / 14; 13–13 / 26 | 22 |
| pass_int | 17 / 42 | 0.8159 | 0.8347 | 0.8618 | 8–0 / 8; 0–5 / 5; 8–5 / 13 | 25 |
| pass_td | 22 / 44 | 0.5127 | 0.5036 | 0.5173 | 4–4 / 8; 11–2 / 13; 15–6 / 21 | 22 |
| pass_yd | 29 / 51 | 48.3717 | 48.7359 | 49.7024 | 9–4 / 13; 9–5 / 14; 18–9 / 27 | 22 |
| rec | 208 / 443 | 1.3318 | 1.3327 | 1.3440 | 37–25 / 62; 46–31 / 77; 83–56 / 139 | 235 |
| rec_yd | 206 / 443 | 18.3381 | 18.5658 | 18.9050 | 60–35 / 95; 25–19 / 44; 85–54 / 139 | 237 |
| rush_att | 69 / 127 | 3.6271 | 3.7080 | 3.7994 | 9–13 / 22; 10–6 / 16; 19–19 / 38 | 58 |
| rush_rec_yd | 58 / 239 | 29.9952 | 31.0786 | 32.4369 | 8–4 / 12; 7–8 / 15; 15–12 / 27 | 181 |
| rush_yd | 97 / 179 | 19.9144 | 20.5386 | 21.2398 | 24–24 / 48; 7–9 / 16; 31–33 / 64 | 82 |

On the 17-known-outcome pass_int panel in 13 games, alpha 0 minus alpha 1 MAE is −0.04588 (descriptive game-cluster 95% interval −0.07176 to −0.02000). **Missing INT zeros in the W12 grading population are not inferred**; this incomplete panel is biased toward reported positive outcomes and cannot establish population superiority. The 13 both-decided same-offer cases have zero direction disagreements. Numerical differences do not establish better recommendations. Full MSE/RMSE/bias, own Over/Under/combined records, source strata, coverage, unknowns, abstentions and game-aware intervals are in the matching [JSON](../../output/data/matchup-strength-v1/W12_STRENGTH_RESULTS_V1.json) and [CSV](../../output/data/matchup-strength-v1/CATEGORY_METRICS_W12_V1.csv).

## One complete pre-slate policy replay

The existing real selector supplied the margins, eligibility, best-per-player-per-side, unrounded scaled scores, capacities and tie rules. Every alpha owns its list; original incumbent frozen picks are not imported. The helper also supports sequential own-history replay and rejects a first batch with already-started slots. Compatible later complete batches were not supplied in this frozen frame, so **full-week sequential policy evidence is unavailable here**. The single complete common-time first-six snapshot is independently supported. These lists are counterfactual, not actual issued research tickets.

| View | Own Top Overs W–L | Other Over outcomes | Own Top Unders W–L | Other Under outcomes | First six ordered Unders |
|---|---:|---|---:|---|---|
| published_reference | 5–5 | 1 unknown; 1 DNP | 11–0 | 1 unknown; 0 DNP | 6–0, ALL_SIX_STATISTICAL_HITS |
| 0 | 9–2 | 0 unknown; 1 DNP | 11–1 | 0 unknown; 0 DNP | 6–0, ALL_SIX_STATISTICAL_HITS |
| 0.5 | 6–5 | 0 unknown; 1 DNP | 12–0 | 0 unknown; 0 DNP | 6–0, ALL_SIX_STATISTICAL_HITS |
| 1 | 5–5 | 1 unknown; 1 DNP | 11–0 | 1 unknown; 0 DNP | 6–0, ALL_SIX_STATISTICAL_HITS |

Each list selected 12 records per side because the admitted rule found sufficient eligible rows; capacity is not forced. The identical 6/6 first-six leg records are not independent discoveries, future probabilities or verified venue-ticket settlements. The actual Nov 25 six remains a separate immutable historical snapshot. [Selected-policy contrasts](../../output/data/matchup-strength-v1/SELECTED_POLICY_CONTRASTS_W12_V1.json) report changed membership and each method's own capacity-matched choices, plus direction controls on candidate-selected, control-selected and shared cases.

## Reopening and future evaluation

The source, control, original/new point and per-factor hashes are retained in [CONTROL_BINDING_W12_V2.json](../../output/data/matchup-strength-v1/CONTROL_BINDING_W12_V2.json). Its V1 is preserved. The final canonical peer-accumulation order was technically checked against all 1,671 frozen numerical outputs; [parity receipt](../../output/data/matchup-strength-v1/CANONICAL_SOURCE_PARITY_V1.json) records any metadata-only update. The [isolated clean-checkout reopening](../../output/data/matchup-strength-v1/CLEAN_REOPEN_RECEIPT_V1.json) passed with the exact prepared code/input hashes and a separately launched Python process: player 6770 pass_int factor 0.933, n 4. Existing Git objects were read through a local read-only alternate; no new raw-source copies or network requests were made. Initial missing-object and concurrent-static-helper readiness stops are preserved in the receipt. This verifies technical reproducibility, not the unavailable original factor cohort. A source-bound [example factor](../../output/data/matchup-strength-v1/REOPENED_FACTOR_EXAMPLE_W12_V2.json) includes target known history, similarity bounds, included/excluded peer references, actual/expected totals, player-game n, distinct games, ratio, shrinkage, clipping, rounding and neutral-evidence reason. Reopen from a checkout containing the pinned source object and prepared files:

```sh
python3 -B tools/matchup_strength_study_v1.py reopen-factor \
  --binding output/data/matchup-strength-v1/CONTROL_BINDING_W12_V2.json \
  --player-id 6770 --category pass_int --out /tmp/reopened-factor.json
```

The registered prospective assessment covers the first four consecutive weekly origins beginning **Dec 2 14:30 UTC / 08:30 CST cutoff, 16:00 UTC / 10:00 CST immutable issuance deadline**, conditional on released qualified corrected inputs. Missing/late packets and insufficient support remain visible; four assessment origins do not replace the existing five-compatible-week minimum for a new primary product. Late-origin forecasts remain separately labeled SHADOW. No outcome-driven extension, early stopping, new strength arm or weather multiplier is authorized.

Tests cover explicit zeros versus unknowns, exact bases, unchanged original objects, alpha 1 parity, actual selector invocation, each arm's own started slots, first-six/no-ticket, paired game uncertainty and duplicated view handling. Thirteen targeted tests pass. Scoring/replay/cluster summaries consumed 4.216 CPU and 4.229 wall seconds, excluding prior preparation and final serialization. Initial preparation produced its outputs but metadata-freeze finalization first failed on a wrong dependency directory; it was repaired without recomputing outputs or inspecting target grades. Its whole-worker CPU/wall instrumentation was not retained and is disclosed, not presented as a metered total. No simulator/A/TabICL allowance is borrowed.
