# Website agreement and grading review

The Website reopened all 42 records in the input manifest (36,166,663 bytes). They cover the seven original W6–12 boards, two separately timed December 3 boards, their ranking pointers and typed rankings, nine original native artifacts, C's registration, the Website's frozen code and results, and five files already present in the authorized private exchange. Each of the two source-admission manifests binds 36 original observations. The manifests retain their original observation clocks. This is an owner delivery and body check. B's independent review of the December 4 agreement results and C's acknowledgement of the exact review closure require recipient-authored receipts.

## Recipient readback

Use the existing private owner exchange to reopen the five records whose binding contains `exchange_name` in INPUTS_V1.json. Both historical Website grade revisions and the 2,016 case/revision/policy slots keep their original hashes. Other exchange clients can continue using the published inputs in place. Preserve private adjudications, witness locators and review outputs within that exchange. The public part can be materialized on its own. A re-run of the materializer checks and reuses existing bytes.

With a clean Website checkout at `9e0168ea0676d77b6f355df995cec608d3a58a22`, Python 3.12.14 and the declared analysis dependencies, run the following from the directory containing these two review tools. Use a new output directory for each independent replay.

```sh
python materialize.py /tmp/website-agreement-intake --exchange "$PRIVATE_OWNER_EXCHANGE"
python review.py /tmp/website-agreement-intake
python review.py /tmp/website-agreement-intake --repo "$PINNED_WEBSITE_CHECKOUT" --review /tmp/website-agreement-review
```

The last command uses the original selector, original-input points and original book/line identities. It checks all frozen ordered lists, numerical/direction and list-policy result bodies, and the private slot body. Cases selected on one arm remain available for the same-case control comparison. To independently reproduce the historical source adjudications as well, supply `--witness-dir "$QUALIFIED_RETAINED_SOURCES"` to that command in a **fresh** output directory, with pyreadr 0.5.4 and all 36 exact raw inputs. The two private overlay ZIPs each contain `SOURCE_WITNESSES.json` and `adjudications.json`. The manifests and private adjudications support narrower review when a historical raw source body is unavailable. A changed source revision cannot be substituted for the original.

The Website staging checks covered a public-only reconstruction of 35 records, ingestion of all 42 from the existing owner files, digest/length readback and rejection of an altered W6 board. Policy scoring was previously executed and frozen. The original-input W9–12 results cover four exposed pre-slate origins. The two December 3 lists are separate descriptive snapshots. Report the manifest SHA-256, both overlay digests, slot digest, scope of independent verification, any unavailable original witnesses, mismatches, and disposition on the established owner coordination thread. B's earlier numerical and historical reviews retain their original scopes.

- [Owner results, source identity and cost receipt](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/9e0168ea0676d77b6f355df995cec608d3a58a22/reports/probability-first-website-v1/agreement-v1/RESULT_RECEIPT.json)
- [C's registered policy and exact timing](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/9af2ed0aa32435368f3965680228f7d4278b7da1/reports/abc-championship/weekly-forecast-20261201/cross-project-value-v1/REGISTRATION.json)
- [Website adoption](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/c165893568d555ade37d2474771c487e3a11d3ff/reports/probability-first-website-v1/agreement-v1/ADOPTION.json)
- [Frozen pregrade lists](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/15eb85f4acec5270d83ea6fa3b347f882e6c7ac2/reports/probability-first-website-v1/agreement-v1/FROZEN_LISTS.json)

## December 5 conflict supplement

Version 3 appends the W6 two-case resolution separately from the registered v1/v2 review. The conflict reviewer reopened the 116,455-byte private supplement with SHA-256 `db8bba9c692cdd6a4879651e25d1f739812069ab5fd15e661ce79c82dff841dc`. With the original v2 ZIP and new v3 ZIP from the standing owner exchange, run `python agreement-v1/conflict-review/verify_v3.py V2.zip V3.zip` from the Website probability report directory. Record this check separately. Both original lists and original grade revisions retain their earlier identities.

## Separate M3 handoff

C's Thursday manifest stores `run` and `event.game_id`. The C06 consumer reads `games` on non-v4 captures and then indexes `run_id`. The M3 manifest omits both fields. The retained guard `C06_NEW_TYPED_CAPTURE_IN_ELIGIBLE_TRAINING_WINDOW` rejected the capture and the hosted deploy step was skipped. B and Website already reopened the original values. The independent maximum numerical difference across 17 rows was 1.3322676295501878e−15.

For a future delivery C owns the narrowly scoped reader/typed-manifest compatibility change and its hosted checks. A positive fixture should extract the exact run and game from the Thursday original and preserve the disjoint eligible-training-window check. Negative fixtures should exercise a missing or mismatched run, missing/mismatched game, overlapping training event and unknown schema. Preserve the three original failures and the distinction between an observed nested event and an empty game set. For a new event verify the exact model/query/source and preissue registry, server persistence, successful exact-head hosted proof, typed envelope, expiry, and actual Website and B readback. A later repair leaves the Thursday failure and common-panel exclusion intact.

- [C's immutable Thursday manifest](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/fdfc8aebba9ff7f444c50b18ab47cba72f10f865/prospective/runs/C-M3-REC-W13-KC-LA-THU-T30-v2/RUN.json)
- [Consumer at the failed capture](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/fdfc8aebba9ff7f444c50b18ab47cba72f10f865/src/current_query_delivery_c06.py#L118-L122)
- [Hosted failure](https://github.com/NickNicky19/NFL-forecasting-NGS-C/actions/runs/47238475093)
- [B's original-output verification](https://github.com/NickNicky19/NFL-forecasting-V2/blob/0a0b2b4e25d445d8770d70149cddc4ba6c424565/reports/history-repair-weekly-20261201/B/weekly/cycles/2026-W13-THU-T30/C_M3_INDEPENDENT_RECEIPT_V1.json)
