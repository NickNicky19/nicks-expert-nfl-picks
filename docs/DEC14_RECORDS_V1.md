# Statistical grades and immutable issues, December 14

This successor to c7708345 leaves the numerical verified-history-v3 procedure, α=1, typed scaled-gap selector, prior INT adjudication and registered studies in place. It uses a new execution manifest. The v17 policy and its whole v3 engine remain readable on the original checkout. Policy v18 binds the reviewed implementation and adjudication bytes without widening publisher authority. No new job, frequency, service or primary product.

## Grading

The existing archive still determines each line, side and membership. The new accounting separates issued pending slots from missing results after a confirmed final. Requested slots equal issued plus unfilled. Issued slots equal wins plus losses, pushes, statistical DNPs, missing final outcomes, pending games and confirmed venue voids. No venue voids are inferred. Collection time is distinct from game completion. A changing Track Record pointer retains its previous bytes under grading-history.

The locked evidence in pull/dec14_adjudication_v1.json supplements only unknown official statistics and nonparticipation. It is grade-only. Never read it as a projection, training source, injury state or historical feature. It uses event-specific regular-season player and team identity, explicit component fields, weekly roles and corroborating participation. An explicit didNotPlay entry is required for the DNPs in that file. Native statistics retain precedence. A conflict is logged and cannot be silently adjudicated. Player fields, event, missing source, trade and negative-yardage cases have separate checks. Independent frozen-board and earlier-edition supplements remain in the report, outside the writer.

The current season Past Props table uses presence-aware results and shares the same row outcome with its summary. The archived Track Record remains separate from typed selections. No exact chart PPR results can be claimed from incomplete components.

## Publication and rollback

A staged build preserves a prior issued game even if the athlete leaves the roster. Later observations have a separate lane. A game observed live or reaching its scheduled instant cannot receive a new issue. Each compact issue points to its predecessor and retains the underlying offer and price fields when supplied. Missing quotes and original quote times stay missing. The writer binds the final board hash, executed model, typed ranking and grading digest into a second create-only manifest in output/data/issued-editions-v1. Local write times do not establish server persistence. The existing publication fence, Git push readback and receipt clocks remain required. A late race fails closed. No worker should move the deadline or retry as an earlier origin.

Review the exact head and current main before the existing controlled merge. Follow the owned run and verify the new board, immutable edition, typed pointer, source, published head and served app digest before claiming deployment. Where a conflicting earlier PR touches the same workflow, preserve its work on its own branch and resolve the combination under a fresh head. Revert this implementation commit through normal review if necessary. Restore the prior v17 code and policy together, retain all content-addressed issues and grading versions, and keep the last verified deployed version until the rollback build verifies. Never reset main or regenerate old issues.

## Reproduction

Use a full Git checkout of this review head, with its original c7708345 data, Python 3.12 and requirements.txt. Run the existing reliability workflow and the focused cases below. The private source directory uses the approved exchange's original bodies and matching .lock files. All destination paths should be fresh. Keep raw sources and the private archive review private.

```sh
python -m unittest discover -s tests -p 'test_dec14*.py'
node tests/test-dec14-renderer.cjs
python tools/dec14_outcomes.py "$SOURCES" "$OUT/admission"
python tools/dec14_outcomes.py "$SOURCES" "$OUT/dnp" --aiyuk
python tools/dec14_retained.py "$SOURCES" "$OUT/retained"
python tools/dec14_archive_review.py "$OUT/private"
python tools/dec14_prestart.py "$OUT/private/PRIVATE_EDITION_REVIEW.json.gz" "$REPORT/miller.json" "$OUT/earlier"
python tools/dec14_frozen.py "$OUT/frozen" --admission pull/dec14_adjudication_v1.json
python tools/dec14_frozen_delta.py "$OUT/frozen" "$OUT/dnp/aiyuk.json" "$OUT/delta"
python tools/dec14_w13_late.py "$OUT/w13"
```

The manifest in the owner report identifies revisions and original file hashes. The historical market exporter reads existing Git objects with a finite head and supports incremental successors. Do not present a legacy closing-only edition as a witnessed pregame offer. The new dated work makes no model refits and does not reopen a missed registration.

### December 18 integration with the Week 15 recovery

The combined review uses main 42ec4e04dc96ed9aec63ee480c4f1bb3b079c148 and the original records head 6572a421ae96d20f07b236173ea3ef7046a59efe. V20 binds the v18 records engine plus the exact v19 weekly cache verifier. Both predecessor manifests remain bound to their own trees. Use a merge commit so the historical source bindings stay reachable. The sole daily writer, original release model, matchup strength, selection criteria and registered publishers are unchanged. Price observations depend on the source. They can be missing and are never used as model inputs here.

The newer rollback target is the v19 release with Week 15 cache verification intact. Revert only the PR merge through review using the live main parent. Keep all generated issues, history, grades, captures and original v18 and v19 evidence. Revalidate v19 against the full restored checkout and inspect the next run, server readback, live week, ranking and grade before declaring rollback complete. Do not replay old issues. This supersedes the earlier v17 rollback target.
