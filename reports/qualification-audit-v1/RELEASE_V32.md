# Projection rankings • corrective release

This supersedes the earlier local release notes for integration scope. Parent production commit 40a41db6e204aa79e51a64d9bf9bc6bd43130006. The first two commits retain the audited changes through c88f960f43c4e020844b8a60582621ddbd5a2835.

Props opens the original rankings by default. Filters retain exact membership, rank and order. RS1 is a browser-only experimental lens. Qualification has an empty trust set. No recommendation or dated issue arises from this release. The Record tab adds the fixed 2026 W4–16 statistical summary independently verified on the original archive. The earlier rolling record and originals are preserved separately. No extension of v8 to live grading or model inputs. Replay at this code revision with the pinned 40a41db6 data and 47 exact input hashes using tools/replay_archive_grading_v8.py. See SCREEN_V1.md and RELEASE_REVIEW_V2.md.

The inventory moves from V29 to V32 through V30 and V31. The only workflow change is the matching inventory path and hash. No production writer, schedule, issue, evidence store or strength adjustment changes. Use the existing hourly workflow on main. Preserve all scheduled market, shadow and original work. No fresh issue can be inferred from a display refresh.

Local tests include the eight Python suites in README.md, all tests/*.cjs including test-rs1.cjs, tests/ui-audit36-browser.py and independent offline browser checks on the pinned four widths. Hosted checks remain required. Before landing recheck main and the latest review state. After landing verify served HTML, application digest, health, typed ranking pointer and exact visible slots at mobile and desktop widths.

If rollback is required, revert only these corrective source and test changes through normal review, including matching prior cache pin and policy digest. Preserve all intervening data, grades, issued boards, registrations and local saved-pick records. If the writer advanced its contract, rebind the approved current policy to the reverted display first. Verify the resulting source inventory and served data before closing the incident. Never reset production or issue a replacement forecast.
