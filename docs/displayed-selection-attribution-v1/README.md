# Displayed selection attribution and versioned W12 grading

The W12 typed ranking and the archived list have different Over membership. This
derived report grades each list independently through the existing
`pull/grade.py` participation, arithmetic and tally helpers. It does not replace
an issued forecast, selected line, original grade, archive or native stat cache.
No research model or recommendation policy is activated.

| Frozen list | Over | Under | Other outcomes |
| --- | --- | --- | --- |
| Actual typed W12 ranking, appended source adjudications | 6–5 / 11 decided | 10–2 / 12 decided | Higgins statistical DNP |
| W12 archive, original grade | 7–5 / 12 decided | 9–2 / 11 decided | Allen passing TD unresolved |
| W12 archive, appended source adjudication | 7–5 / 12 decided | 10–2 / 12 decided | None unresolved |

The typed Overs contain Tee Higgins O66.5 receiving yards; the archive contains
Bijan Robinson O75.5 rushing yards instead. Eleven Over selections and all
twelve Under selections match. These are statistical results. Venue-specific
DNP rules, voids, prices, settlement and payouts have not been authenticated.

## Exact bindings

- Reviewed historical source: `ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f`.
- Typed ranking: `0a47da22ce385e9b8048630b93fb59e4735998e4176c413903e654a8fc2fac72`.
- Canonical display board: `ce6a68ea71c61326fd4fdecdc0bd35546021719f5a93a13548c0e525ee5490fe`.
- Selector policy: `551ee07861774ba2c90ad0e8097136c359807f92843dde5cd4b96ecffbe958ed`.
- Appended grading version: `displayed-selection-source-adjudication-v1-20261201`.

The [machine-readable discovery pointer](../../output/data/displayed-selection-attribution-v1/pointer.json)
binds the immutable report bytes, ranking, board and policy. Its report contains
every displayed and archived row's player/game/stat/side/line identity, exact
known model tag, selector provenance, grading version and source adjudication.
It also binds the actual board, archive, stat cache, prior track record, grader
and stat-extractor bytes used when the report was built. The reviewed historical
pin is separate from those actual input bindings.

An application must verify the report's hash and byte length and match the
currently displayed ranking, board, policy and ordered visible selection
identities/lines before attaching this scoreboard to that list. A stale or
different ranking must not inherit these grades. The archive Track Record
remains a separately identified saved-list product.

## Narrow source adjudications

[ADJUDICATIONS_V1.json](../../output/data/displayed-selection-attribution-v1/ADJUDICATIONS_V1.json)
is a reviewed, hash-bound safe projection of two actual final ESPN responses.
The original responses were inspected and retained privately; they are not
published because the Higgins response includes a full copyrighted recap.
Only necessary identities, event/stat facts, source pointers, clocks, hashes
and a brief game-bound participation excerpt are in the public projection.

Both identities were separately checked against the actual retained Sleeper
identity body bound by `verified-int-v1/index-v2.json`. This extends the
identity check only to Allen and Higgins. It does not claim that the original
88-outcome validator certified all other fields in that body.

- **Josh Allen, BUF–KC, event 401873082:** Sleeper 4984, ESPN 3918298.
  The final passing table explicitly reports TD `0` with `10/21` passing.
  The positive attempt count supports appearance independently of the zero.
  Source pointer: `/boxscore/players/1/statistics/0/athletes/0/stats/3`.
  Raw SHA256: `1548d8a8bf011de4f792658269d3cc48da0636985ca668dd09a688ab231c8b86`.
  Observed December 1, 2026 at 18:56:29.103785 UTC; HTTP Date 18:56:29 UTC.
  This changes that frozen Under from unresolved to hit. The native missing
  `pass_td` remains missing in its original cache.
- **Tee Higgins, CIN–NO, event 401873087:** Sleeper 6801, ESPN 4239993.
  The final event's explicit game-bound recap says he did not play. Its article
  was published November 29 at 21:17:38 UTC and revised at 22:55:47 UTC.
  Raw SHA256: `3f70910e3172b7498b1871b35ed0d9cea2d012b9daa51588ec27d63b51baf660`.
  Observed December 1 at 18:56:28.833889 UTC; HTTP Date 18:56:28 UTC.
  This supports statistical DNP with actual `null`; it does not create zero
  receiving yards, an Over loss or a bookmaker void. Current injury status
  and absence from a stat table are not participation proof.

These December observations are **grading-only evidence**. They are not
authenticated original forecast-time inputs and are not admitted to model
history by this module. Known native conflicts stay explicit and unresolved.
Wrong game, season/type/week, player, team, role or statistic cannot borrow
either adjudication. Unknown fields and unrelated players remain untouched.

## Historical provenance and original first-six

All 204 W4–12 archive selections retain row-level original membership and
grades. Their explicit `reference_model` tags are:

- 94 `sleeper-matchup-classic-presence-strict-v2`;
- 20 `classic-fg-identity-v1`;
- 2 `original_sleeper_matchup_baseline`;
- 88 with no exact model tag retained.

Missing selector IDs remain `UNKNOWN_NOT_RETAINED`. These archives are not
assigned wholesale to today's model or to an adaptive research overlay.
Original cumulative Overs remain 49–47 plus 7 unresolved; original Unders
remain 60–40 plus 1 unresolved. The appended Allen adjudication produces
61–40 with zero unresolved Unders without changing the old totals.

The original November 25 **Under** first-six snapshot is kept as its own
procedure, `NOV25_UNDER_FIRST_SIX_SNAPSHOT_V1`, rather than a final-week list:

| Ordered leg | Frozen line | Actual | Result |
| --- | --- | --- | --- |
| Michael Penix, passing attempts | U32.5 | 21 | Hit |
| Patrick Mahomes, passing attempts | U33.5 | 29 | Hit |
| Joe Burrow, passing attempts | U37.5 | 19 | Hit |
| Joe Milton, rushing yards | U32.5 | 15 | Hit |
| CeeDee Lamb, receptions | U7.5 | 7 | Hit |
| Jordan Love, passing yards | U267.5 | 198 | Hit |

The six fixed legs scored 6/6 and the statistical all-six-hit ticket scored
one hit. This is one ticket, not six independent ticket successes. It does
not authenticate venue payout or establish future success.

Snapshot SHA256:
`6e5d3d2af88ef887cefba88a37783ec0c2184a4cce3de305c8266662da07eada`;
receipt SHA256:
`84fcd6382e1b5079784eb88ea7249d55587f21fa4159ca4995d10f20f70d0a35`.
The original published commit is
`6815eaa3e3b57eacc4833f43a5710c7bc09d49a5`.
[FIRST_SIX_HOST_PROOF_V1.json](../../output/data/displayed-selection-attribution-v1/FIRST_SIX_HOST_PROOF_V1.json)
records the inspected GitHub run 45718019312 / job 139568963092 and the
23:02:27 UTC publication fence, before the earliest included November 26
01:00 UTC kickoff. It contains permitted run metadata, not complete logs.
Later ranking replacements are not substituted for these original legs.

## Reproduction and checks

Normal reproduction reopens the exact reviewed public-safe adjudication and
all required retained local inputs. It performs no network acquisition:

```sh
python tools/displayed_selection_attribution_v1.py --root .
python -m unittest discover -s tests -p test_displayed_selection_attribution_v1.py -v
```

The source-projection command additionally requires the privately retained
raw bodies and fetch receipt. It independently rechecks their exact bytes,
final event identities, fields, retained identity bridge and participation
proof before producing the same safe projection:

```sh
python tools/displayed_selection_attribution_v1.py --root . --private-source-dir PRIVATE_DIRECTORY
```

Thirteen targeted regression checks pass. They cover typed/archive membership,
zero versus absent, explicit DNP versus current OUT, native conflicts,
wrong identity/role/period/finality, model/selector unknowns, preserved original
denominators, first-six immutability and server persistence, immutable source
bindings, and unchanged old forecasts/caches/grades after report generation.
This website-side validation is not B's independent scientific reproduction.

The module writes only its new immutable derived records and pointer. If a
reviewed input or source changes, it must receive an explicit new version;
the existing source-adjudication hash cannot silently accept replacement
bytes. No changed forecast factor is evidence of improved predictive skill,
and this attribution/grading correction is not M3 activation.
