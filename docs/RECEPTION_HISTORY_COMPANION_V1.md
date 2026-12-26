# Reception history correction and matched shadow forecasts

Website owner · December 26, 2026 · research only

The existing verified-history-v3 engine supplements interceptions. This change prepares a separate reception feature view and measures its effect without replacing v3, its original grades, the weekly reference or its scaled-gap picks. It does not change the player model, adjust matchup strength, consume private price rows, schedule a run or call a new source.

## Source contract

The original `output/data/verified-int-v1/index-v2.json` supplies immutable file identities. Its passing adjudication is insufficient to admit a reception. The new extractor reopens 63 final regular-season game bodies and the direct identity source, validates events, teams, periods, field keys and column labels, nonnegative counts, positive matching targets, receiving totals and team passing completions. Admission requires a unique direct player ID, eligible matching event-bound reported position, compatible native appearance with valid positive offensive snap share, compatible known counters and availability by cutoff. Keep unknown historical role authentication and source publication clocks explicit. December 26 is the earliest verified reopening for this extraction. Use the matching archived native snapshot as an availability upper bound where no native observation clock exists. Preserve original bytes, verify known values, withhold conflicts, and supplement only unsupported absence on a derived copy. Omitted receivers never imply zero catches.

The source corpus contains 995 explicit receiving records including 114 zeros. Of these, 747 records including 86 zeros lack a unique direct ID in the retained bridge. The two W16 replay inputs admit 26 missing zeros (11 WR, 11 TE, 4 RB) and corroborate 216 existing positives. Four records lack supporting membership and two lack a native row. These games came from a prior selected interception evidence collection. This is partial history with incomplete identity coverage. The separate error-correction learner has its own population, training and timing. Its labels never enter this feature view.

## Controlled replay

Use this branch's code with the input tree at the original data revision. Never read today's refreshed caches as the native bytes of an earlier origin. Run from the repository root, with declared dependencies installed. The data checkout must contain the original weekly reference, cache files and linked history inputs.

```sh
git worktree add --detach ../w16-history-data 0d2cde11ce01150d0c9e0d656d17d23266517e0f
PYTHONPATH=tools/context_shadow python - <<'PY'
from pathlib import Path
import reception_history as r
root = Path("../w16-history-data").resolve()
packet, board, _ = r.bound(root,16)
rows, source = r.rec.load_retained_rec_observations()
alt, report = r.compare(root,board,rows,source,r.hist.utc_now())
print(report["admission"], report["effects"])
at = packet["comparison_packet_issued_at"]
for b in (board,alt):
    lists,_ = r.rank(b, packet["website_source_sha"],at,at,None)
    print({s:[r.weekly.selector.identity(x) for x in v] for s,v in lists.items()})
PY
python -m unittest discover -s tests -p 'test_reception*.py' -v
```

The date used to reconstruct selection eligibility above is the original date. The corrected inputs were checked later. No corrected forecast was issued then. The December 23 board changed 231 of 462 existing points (184 provider, 47 fallback), 332 factors, 19 target histories, one fallback base and 92 of 157 offered points. On the December 26 board at 1502fb52958ec0ff1d4c588f40168545b9c9bf13, 3,148 native known out of 5,271 played rows become 3,174 known including the supplement. 2,097 remain unknown. Among 339 fresh existing reception points, 170 changed (132 provider, 38 fallback), 241 factors, 13 target histories, one fallback base and 88 of 141 offered points. For both views two Overs became passes and one pass became an Under. Top 12 membership and both first-six prefixes were unchanged, holding the incumbent's already-started slots fixed for the December 26 diagnostic only. One newly possible fallback was outside the saved comparison in each view. Do not pool snapshots or infer improved accuracy.

## Release, readback and rollback

If landed, the existing after-deployment context step runs a bounded child after REC-UNDER on fresh W17 and W18 weekly references. It produces a separate, hash-named REC-HISTORY JSON within the existing context artifact. No changes to the deployed board, original receipt, workflow triggers or release policy. The child stages outside the upload tree, verifies bytes, and publishes only the derived shadow packet. A missing context capture, insufficient time, unsupported parent, failed verification or started slate prevents a new packet. No replacement from later boards. The existing memory, time and artifact policies apply. Remove the optional invocation to roll back and retain any original packets.

Inspect the actual workflow run and re-open the member from the existing artifact. Verify the filename digest, run, attempt, data commit, source, reference and receipt clocks before assigning status. Require artifact persistence before every kickoff for pregame use. Its time is separate from its parent and from the private 20:00 UTC market protocol. A local result cannot establish server persistence. Evaluate only matched statistical outcomes under the existing grader, reporting missingness and DNP. Compare each arm's original selections and first six without replacement. Any production adoption must retain the v3 control and use a separate reviewed output identity, source and consumer checks, and an explicit release decision.
