# Independent intake review — December 2, 2026

This review supports the updated Website/B/C instructions. It does not change a repository, forecast, grade, scheduler, execution account or live policy.

## Completed checks

- Standalone workbook and workbook inside the original ZIP are byte-identical: SHA-256 c85e4a874914fe02ebca6bc365d69d3c05dfaae371d546657ae275cda8681e0b.
- All 53 manifest-listed original-package entries match their lengths and SHA-256 hashes.
- Raw tables and workbook agree on 1,499 forecasts, 1,424 factor traces, 1,226 provider bases, 273 fallback bases, 7,385 distinct peer observations and 448 opponent/position/category groups across 28 opponents.
- The review compared 32,978 workbook/raw-table cells and reproduced all 1,499 final rounded base-times-factor calculations. This is not an independent full source-graph reconstruction.
- Passing-yard flags recount as 25/48 with a peer below 50% reported snaps; 19/48 below 25%; 21/48 with a one-other-known-result peer baseline; 30/48 with unknown results elsewhere in peer history. Flags overlap and do not establish prediction error.
- Dart's six uses agree across the delivered tables; none is in the pinned Top 24.
- All 28 supplied software tests passed. Both supplied context outputs reproduce byte for byte. These are evidence-handling tests, not NFL accuracy tests.

## Demonstrated admission gaps

The new adapter is context-only. The following probes concern qualification for future model use, not evidence that live production currently consumes defective context.

1. Injury relationships and forecast_binding are passed through without checking the forecast target/team relationship. An unrelated defender's injury can retain own_player.
2. Historical appearance actuals_binding is retained without reopening and verifying the actuals. A changed Dart passing-yard value is accepted as a diagnostic record with the unchanged binding.
3. Event neutral_site can contradict the source-bound value while the overall event binding says EXACT_JSON_FIELDS. Venue-coordinate identity also requires a qualified source beyond caller/NWS coordinate consistency.
4. The NWS body's internal update time is checked against later capture, but can conflict with an earlier capture anchor. The included probe demonstrates acceptance of an 18:30 update with an 18:00 first-capture claim and a 19:00 decision cutoff.

The review/probe_context_admission.py script reproduces these four cases locally against the supplied module. It performs no network calls or fits and does not alter the package. Website should turn the desired rejection or explicit-unverified behavior into integration regression tests. Its observed-gap result is not a test asserting that this behavior should continue.

An additional static audit assurance item: explicitly compare each target's category, opponent, position and target average with its referenced factor trace. Separately correct trace arithmetic is not a complete cross-binding check. No actual mislinked delivered trace was established.

## Scope and source limits

The complete factor audit requires existing Git objects at Website commit 6894e30222fd6523c31a4bcc726deadd91375fb3, including the board, scoring code, ranking and 26 source-graph objects. The original ZIP alone supports the two context examples, not that full reconstruction. Original third-party articles, gamebooks and ESPN bodies are intentionally excluded; factual derivatives and hashes do not independently authenticate them.

The official Giants article was separately opened during this review and corroborates Dart's opening-drive injury, halftime exclusion and 3-of-5 for 20 yards: https://www.giants.com/news/qb-jaxson-dart-knee-questionable-to-return-vs-rams-injury-update. This current read is not a claim of an original forecast-time capture or of byte equality with the earlier retained article.

The workbook renders an exact input cutoff at millisecond precision; raw JSON/CSV retains microseconds. Use the machine-readable binding for execution. The MetLife sample is explicitly late relative to Wednesday's primary origin and has no numerical forecast. No new injury/weather coefficient or predictive improvement has been established.

## Historical strength evidence already completed

Workflow 46937095569 completed successfully at head ee6f2f3d8fcee3f50e5792b1eca13554daec9aec. B's review at 0cca3ab3b330489fba671c765f330d7e541c4738 covers the provider panel, native lists and supported sequential prefixes. W9–12 Top Under records are no adjustment 31–14, half 34–11 and full 36–9, each with three unresolved. Each first-six arm had one all-hit week out of four. These historical findings do not depend on the new context module.

Sources: https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/46937095569 and https://github.com/NickNicky19/NFL-forecasting-V2/blob/0cca3ab3b330489fba671c765f330d7e541c4738/reports/website-w1w12-strength-review-20261202/B/provider-v1/README.md.
