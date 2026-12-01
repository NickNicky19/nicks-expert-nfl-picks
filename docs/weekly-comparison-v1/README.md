# Weekly reference and four-owner comparison v1

The registration is [config/weekly-comparison-v1.json](../../config/weekly-comparison-v1.json). It freezes the website's timing and first-six procedure before the first intended future comparison. It does not authorize a fit, recurring research budget, new collector, scheduler, publication destination, or model promotion. C remains research coordinator. Each owner retains its exact model and execution account.

The first intended common origin is Wednesday **2026-12-02**, for 2026 W13. Preparation targets **08:06 America/Chicago / 14:06 UTC** using the existing owned daily workflow. Full input availability must be established by **08:30 CST / 14:30 UTC**, and immutable issuance/persistence must be established by **10:00 CST / 16:00 UTC**. The same Wednesday rule applies consecutively through W18. A late job, input, or publication is labeled `LATE_ORIGIN_SHADOW`, even before kickoff. Missing deliveries remain missing. Neither outcomes nor a favorable snapshot choose the origin.

These are newly registered technical timings. C still must acknowledge the feasible common origin and supply A/B/C's exact product/update/conditioning, horizon, fallback, direct packet location and applicable recurring account bindings before an all-four primary common comparison can be claimed. Their old one-use allowances are not recurring funding. The website captures independently; absent research packets do not block it.

## Actual capture and immutable records

`tools/weekly_comparison_v1.py capture` reads the actual native full board and its actual typed ranking through the existing selector's authenticated pointer. It retains the original bytes and separate canonical hashes. The first supported reference in the registered window is create-only at:

`output/data/weekly-comparison-v1/2026/wNN/REFERENCE.json`

That record binds full player/game/category/role identities, literal forecast points, source type, exact available threshold and book, original ranking membership and policy hash. It preserves raw provider projection, exact forecast base and its source when present, `mf`, `mf_n`, `factor_binding_sha256` and `history_view_version`. An absent base remains unavailable; dividing rounded adjusted values by a rounded factor is forbidden.

The literal native `generated_at` is retained as `original_board_generated_at`. The native build assigns it before some later source acquisition, so it is **not** used as full-input availability or exact original forecast issuance. Ordinary weekly capture uses the actual post-build/post-selector reopening and snapshot completion clock as a conservative availability upper bound. The capture's later comparison issuance clock is explicit. Unknown source/offer publication times remain unknown; captured thresholds do not acquire invented quote clocks or alternate-line labels.

Primary status is pending until authentic server readback establishes immutable persistence by the registered deadline. `seal` makes one bounded own-repository immutable-body GET and records the actual GitHub Date/Age headers. Second-resolution Date supplies a conservative `persistence_not_after_utc` bound, not an invented exact first-persistence timestamp. Proof is written to the existing workflow's `RUNNER_TEMP` area, outside generated output. The original packet is unchanged. Root's existing owned workflow uploads the bounded proof as an Actions artifact in the same run; local proof writing is not proof publication. There is one normal generated Git commit, preserving the sealed publication guard.

`capture-early` may bind an already published native pregame board and its actual typed ranking before the registered preparation window. It requires the website owner's actual immutable body/run receipts, including exact byte/hash/commit and genuine HTTP readback or Git fetch/show object bindings. Its fixed `early/REFERENCE.json` is `EARLY_ORIGIN_SHADOW`; it does not occupy Wednesday's primary reference, relabel old weeks, generate a research forecast or activate a candidate. Old issued values and real native capture records remain intact.

The optional `future-preview` adapter is a distinct forecast-only provider preview. It selects the earliest future week actually covered by the retained future-provider file and records earlier unsupported schedule weeks. It validates the native successful run, its generated child commit and exact immutable future/teams bodies; uses exact native player IDs and supported current identity; and retains unknown participation. It provides no invented offers, recommendation list, confidence or matchup factor. Its two-hour native-input freshness and early-origin scope are independent of the primary comparison. W14 preview cannot become a W13 forecast. This path is optional; existing genuine current native forecasts take priority.

## Exact policy and first six

The website's actual typed ranking remains the selection reference. Candidate policy replay calls the shared wrapper around the existing production overlay and ranker, not another sorter. Native-only and baseline-fallback hybrids receive separate method IDs and explicit selected-row attribution. The wrapper preserves each policy's own started-player values and previously occupied slots; a final board cannot recreate an unavailable earlier batch.

The primary first-six policy is `website-ordered-under-first-six-v1`: the ordered prefix of six from the actual UNDER list, frozen before the earliest included kickoff. No later replacement is allowed. Fewer than six means `NO_TICKET_INSUFFICIENT_PICKS`; an already-started included leg means no original pregame ticket. Later live rankings and secondary early captures remain separate snapshots. Leg crossings, whole-ticket statistical success, push/DNP/unknown and bookmaker settlement are distinct. An Under ticket is not a cross-side hindsight selection.

All twelve category states appear in the expected/issued/graded view. The website's legacy Sleeper `fpts` contract is retained as related but incompatible with exact `nick-chart-ppr-v1`; exact chart PPR is unsupported until independently qualified. Anytime TD keeps the inherited rushing-or-receiving event and does not invent a NO market. A point-only challenger does not supply a probability or arbitrary-line law.

## Grading and delivery states

`grade` is a bounded cache-only sweep of W13–18's fixed primary and early references. It consumes the existing native presence-aware weekly stat cache and current/past weekly game records. No source request occurs. A post flag, score or older week alone is insufficient: the same existing confirmed-final conditions require `state=post`, explicit `completed=true` and past kickoff. Missing qualified bodies remain visible pending tasks. It uses `pull.grade` identity, participation, statistic-component, result and tally functions, preserving genuine zeros, unknowns, pushes and DNPs.

Each grade is append-only and content-addressed with hashes of the frozen packet, original board, native outcome body, final-game body and grader code. It does not modify those bodies, old grades or old forecasts. Numerical MAE/MSE/RMSE/bias, strict offered-threshold direction, ordinary-margin direction, full actual selected lists and the original first-six ticket are separate products. Own Over/Under/combined records include selection volume, unknowns and abstentions. Numerical loss history is not recommendation-policy qualification.

The separately versioned `weekly-anytime-td-event-probability-grade-v1` measures native YES probabilities with Brier and proper log loss on qualified known events. The existing source/identity/presence and played-participation contracts apply. A positive qualified rushing or receiving TD component proves YES; NO requires both components explicitly zero. Missing components, absent/contradictory role or source identity, unconfirmed final status and unresolved participation remain unknown; authenticated DNP is reported separately. A wrong probability endpoint receives an explicit infinite-log-loss state and count with a JSON-null aggregate, never outcome-driven clipping. Known-case event rates and scores retain missingness limitations and make no calibration claim. This does not create a count-MAE product, strict direction, or an offered NO market.

`EXPECTED-<hash>.json` has 48 owner/category cells. A/B/C missing deliveries are not forecasting losses. Received unverified packets are not admitted common-origin results. The current module exposes source-neutral native/hybrid replay and expected-state APIs, but it does not claim live research intake where the owner product, source, account and packet bindings remain absent. C's consolidated package must resolve exactly those missing owner bindings.

## Existing workflow hooks

The parent website owner inserts these into the existing serialized writer, after the normal native build and actual typed ranking:

```sh
python tools/weekly_comparison_v1.py --root "$GITHUB_WORKSPACE" capture > "$RUNNER_TEMP/weeklycapture.json"
python tools/weekly_comparison_v1.py --root "$GITHUB_WORKSPACE" grade > "$RUNNER_TEMP/weeklygrade.json"
```

When capture returns a packet path, after the normal generated commit/push the same workflow calls `seal --packet <path> --published-sha <actual-generated-commit> --proof-root "$RUNNER_TEMP/weeklyproof"` and uploads that bounded proof through the existing run artifact route. There is no second commit, new scheduler or independent writer. `capture-early` and optional preview are explicit owner actions through the same publication controls.

At source inspection, `hourly.yml` configured a daily 08:06 America/Chicago schedule plus push/manual triggers. Recorded observed runs were not consistently at that wall-clock time. The next configured trigger is 2026-12-02 14:06 UTC / 08:06 CST; this is a schedule target, not an observed successful run or guaranteed delivery. Actual run IDs, timings, resulting packet/proof artifacts and any cutoff failures must be reported after execution.

The workflow hook implementation and a passing test are prepared capability. Published packets, receipt, grading, deployment and primary activation remain separate states. No A/B/C product is activated by this registration or by baseline capture.
