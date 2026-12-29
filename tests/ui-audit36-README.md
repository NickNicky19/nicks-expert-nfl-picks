# Website measurement regression

The pinned comparison uses Website commit `40a41db6e204aa79e51a64d9bf9bc6bd43130006` and board SHA-256 `d0012b1bdd67298aeb67354ee30518c91b9daed8727cd8b7be39ca3f1820c748`. The old and candidate renderers read the same local data. Chromium uses a temporary profile and intercepts every request. No sportsbook, account, external provider or public site is contacted.

From a candidate checkout with the baseline commit in history and the pinned data present, use Python with Playwright and Chromium, and Node with Playwright. Set `NFL_CHROMIUM_PATH` if Chromium is outside `/usr/bin/chromium`.

```sh
python tests/ui-audit36-browser.py
node tests/test-presentation-browser.cjs
node tests/test_weekly_public_feed_caption.cjs
```

The pinned browser test counts card cells and validates each game summary, including incomplete legacy rows. Test evidence for the isolated display revision with app.js SHA-256 `5eb40afe41a551fe9686a8c2890cb9b85c0186859bdab1feeba5032efc9ad46e` precedes owner integration.

| W1–16 past closing-line cells | Above | Below | Equal | Unknown |
|---|---:|---:|---:|---:|
| Original browser | 5,428 | 6,127 | 0 | 0 |
| Candidate browser | 5,415 | 4,597 | 0 | 1,543 |

Across 240 games and 11,555 cells, all 987 presence-marked nulls and 556 sparse legacy cells lack a required component. The corrected status removes directional credit from 13 previously shown above and 1,530 below. Kenny Gainwell at combined 26.5 in event 401873018 remains unknown on that past-stat source. This display test makes no changes to the independent archived lean ledger or training features.

The old view flagged all 14 weeks as in progress. The candidate distinguishes 13 weeks with games final and grading incomplete. W17 skill logs contain 0 computed PPR totals and 4,274 reported PPR fields in 6,141 entries. The test verifies player, season, opponent and week on reported fields. It does not admit those totals as reconstructed scores. Compare labels the provider fallback, and the historical Research panel gives its own date and links to the separate Record view.

On Pat Bryant Under 5.5, editing to 4.5 wrongly showed a check and a click removed 5.5. The candidate saves the custom line separately. Toggling again leaves the original intact after reload. The additive v2 offer fields retain the existing v1 player and game contract. Older unbound entries stay unbound. Editing the exact record in My Picks stores its previous revision and strips prices on the custom replacement. No quote time or straight price is inferred. A Sleeper multiplier is retained only as that product's unit. Explicit user removal or clearing still deletes local records.

The default Props sort is the selected forecast gap with all cards closed, both initially and after full reload. Sorting by another control remains available. The public forecast caption excludes internal IDs. Closed provenance details disclose the method. The standalone tests now check these policies, use explicit fictional score components and confirmed final event evidence, and test integer pushes. Additional cases cover negative yards, literal zero, missing values, custom bonus prerequisites, price and period mismatches, and one offline News request across repeated refreshes with a five-minute retry interval.

These tests establish display behavior and local storage semantics. Live deployment, device-specific Safari behavior, provider authenticity, all custom league rules, settlement and predictive qualification require separate evidence.
