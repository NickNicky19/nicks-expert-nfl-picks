# Two Week 6 combined-yardage grades

Website historical statistical grade v3 resolves both previously withheld W6 combined-yardage cases. Across the same 8,664 player/game/category opportunities the new partition is **7,159 numerical, 20 statistical DNP and 1,485 unknown**. Website v2 recorded 7,157, 20 and 1,487. V3 matches the Lab outcome value and statistical DNP flag on every key. Registered grades, v1 and v2 remain available.

| Athlete | Original rushing / receiving yards | Verified rushing / receiving yards | Offensive snaps | New combined yards |
|---|---|---|---:|---:|
| Audric Estimé, BAL at CLE | 19 / missing | 19 / 0 | 19 | 19 |
| Najee Harris, NO at NYG | 2 / missing | 2 / 0 | 11 | 2 |

The primary workbook withheld carries and rushing yards when appearance was unresolved. The secondary workbook supplied 9 carries for 19 yards and 4 carries for 2 yards. Both workbooks left receiving yards and combined yards blank. Each row points to the same archived W6 Git blob. The final event’s original player row, ESPN final rushing line and later nflverse weekly row agree on both players’ carries and rushing yards. Website v2 had already admitted zero receiving yards on each precise player-game using the literal receiving-yard field and independently summed GSIS play credits. This check reopened that v2 proof and the later weekly rows. PFR offensive snaps and exact team/opponent identities corroborate appearance. Raw weekly box and GSIS credits share upstream lineage. The ESPN rushing lines do not establish the receiving component. [Lab adjudication](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/a67104ed9e2255f53c11bbab75c05901b0cd090b/reports/outcome-repairs.md)

The primary workbook matches the archived SHA-256. For the secondary workbook the saved native Sheet revision and last-modified time match the Lab source vintage, and the exact case rows, weekly revision and actuals were reopened. The newly serialized Excel export has a different file hash from the Lab’s original export. The scoped extraction initially stopped on an invalid end-of-season team requirement. Estimé played for CLE in this game and later appeared on the NO roster. W6 membership was checked using the original game and matching historical player rows. The annual roster serves as an identifier bridge. [Workbook registry](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/a67104ed9e2255f53c11bbab75c05901b0cd090b/reports/workbook-sources.json)

Both W6 lines are Website internal thresholds. The revision adds two numerical grades, zero external-offer settlements and zero production features. It changes no historical list membership. The frozen W9–12 list and first-six records continue to use their own week/selection keys. The venue settlement is unknown in both cases.

| Literal provider, combined yards | Known / available | No adjustment MAE / RMSE / bias | Half MAE / RMSE / bias | Full MAE / RMSE / bias |
|---|---:|---|---|---|
| W6 | 193 / 218 | 19.962 / 27.522 / −1.323 | 19.930 / 27.474 / −1.381 | 19.968 / 27.579 / −1.434 |
| W6–12 | 1,245 / 1,474 | 22.251 / 31.804 / −3.115 | 22.340 / 31.965 / −3.222 | 22.502 / 32.288 / −3.329 |

Bias is prediction minus actual. All three affected periods in the machine receipt were calculated by adding the two observations to the retained v2 totals and checked against the earlier Lab sensitivity. This corrects historical grading. Subsequent predictive performance requires subsequent forecasts and outcomes. [Grade receipt and before/after metrics](W6_GRADE_V3.json)

The private v3 overlay retains the original 8,664 records, their original fields, the old source manifest and a two-record component supplement. To check the recipient’s delivered files, run the following from this directory. It reapplies the case-bound delta to v2 in memory, validates identities, source assertions, appearance and field arithmetic, and compares the entire serialized result with the v3 delivery. Raw-workbook and external-source acquisition are separate from this local byte-level check. The private exchange retains the precise rows and readback bindings. [Verifier](verify_v3.py)

```sh
python verify_v3.py /path/to/website-grade-overlay-v2-00d41426.zip /path/to/website-grade-overlay-v3-db8bba9c.zip
```

The sender independently reopened the 116,455-byte Drive file and reproduced SHA-256 `db8bba9c692cdd6a4879651e25d1f739812069ab5fd15e661ce79c82dff841dc`. That receipt records sender readback only. The requested B review of v1/v2 and any recipient verification of the v3 supplement have separate scopes.
