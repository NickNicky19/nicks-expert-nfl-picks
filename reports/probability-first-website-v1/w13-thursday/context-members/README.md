# Thursday W13 context artifact readback

The Website reopened all 35 members of original GitHub artifact 15789285147 and verified its ZIP digest, member CRCs, four derived-payload bindings and 30 NWS body digests. A second read of the retained original in the authorized private Lab exchange returned identical bytes and reproduced the aggregate report. The exchange receipt records a Website readback. A recipient-specific Lab readback remains unverified. [Hosted artifact](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/47234760647/artifacts/15789285147) · [Immutable board](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/8534e47038645f9deb832c01528f2f48de4c3546/output/data/week.json) · [Game-level results](MEMBER_READBACK_V1.json)

The board was on GitHub by 00:17:44 UTC on December 4. The context worker observed its sources at 00:17:55–00:17:57 UTC, and GitHub recorded artifact creation at 00:17:58 UTC (conservative upper bound 00:17:59 UTC). This was a post-forecast capture and predated the Thursday 00:45 input cutoff. The original opportunity record remains LATE_ORIGIN_CONTEXT_ONLY relative to Wednesday, with zero numerical or companion forecasts and no companion ranking. [Original hosted receipt](../CONTEXT_AND_PAGE_RECEIPT.json) · [Original forecast receipt](../NATIVE_READBACK_V1.json)

## Coverage

| Away at home | Event | NWS at 00:45 UTC | Hourly periods in four-hour window | Board restrictions | With provider report date |
|---|---|---|---:|---:|---:|
| SF at NYG | 401873095 | Fresh | 4 | 18 | 10 |
| KC at LAR | 401873096 | Fresh | 5 | 16 | 4 |
| CIN at CLE | 401873097 | No unique venue coordinate | — | 10 | 7 |
| DET at ATL | 401873098 | Fresh | 4 | 7 | 3 |
| GB at NO | 401873099 | No unique venue coordinate | — | 15 | 7 |
| JAX at CHI | 401873100 | Fresh | 4 | 11 | 7 |
| LAC at TB | 401873101 | Fresh | 4 | 9 | 9 |
| WAS at TEN | 401873102 | Stale | 4 | 13 | 7 |
| MIA at DEN | 401873103 | Fresh | 5 | 8 | 6 |
| PHI at ARI | 401873104 | Fresh | 5 | 18 | 7 |
| BUF at NE | 401873105 | Fresh | 5 | 10 | 8 |
| CAR at MIN | 401873106 | Fresh | 5 | 9 | 5 |
| HOU at PIT | 401873107 | No unique venue coordinate | — | 14 | 8 |
| DAL at SEA | 401873108 | No unique venue coordinate | — | 14 | 6 |

Ten of 14 games had complete four-hour weather windows at capture. Each contained full coverage for grid gusts, precipitation probability and precipitation amount. At 00:45 UTC, nine still satisfied the writer's six-hour revision-age limit. WAS–TEN's hourly and grid revisions were 22,158 seconds old, 558 seconds over that limit. KC–LAR's revisions were 14,897 seconds old. Per-game observation, revision and valid-window coverage are recorded in the JSON. These are forecasts at the geographic point. Event-specific roof decisions and actual field exposure were unknown for all 14. [Capture implementation](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/c218236cc3a5ddeeb449828f11ea382caa35db1e/tools/context_shadow/capture.py)

All 14 event IDs, teams, venue names and kickoffs match the issued board. The source-derived venue fields report four indoor flags and 14 non-neutral sites. The original ESPN scoreboard and secondary coordinate CSV have hashes, pointers and observation times in this ZIP, but no raw members. Independent venue-ID, neutral-site and coordinate provenance checks from those original source bytes thus remain unavailable here. Ten venue coordinates agree with the returned NWS point coordinates and point-to-grid identities. The existing structural checks passed. Legacy numerical parity on the precise current model-input closure remains unevaluated. [Hosted structural receipt](../CONTEXT_AND_PAGE_RECEIPT.json)

All 172 restriction pointers match the complete corresponding board cohort and its fields. The position counts are 75 WR, 44 RB, 39 TE, 12 QB and two kickers. Of these, 94 have a provider report date and 78 have only the board observation. The 51 QB relationship rows bind 300 teammate, 16 teammate-quarterback and 12 own-player mentions. These repeat some restrictions across targets. Counts of verified changes in workload, full offensive-line or opposing-defender availability cannot be inferred from the board. [Companion implementation](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/c218236cc3a5ddeeb449828f11ea382caa35db1e/tools/context_shadow/companions.py)

## Reproduction and costs

From this directory, supply the original hosted or restricted-exchange ZIP and the exact board bytes. This command prints the expected report. The verifier makes no network requests.

```sh
python verify_context.py /path/to/original.zip /path/to/week.json | diff - MEMBER_READBACK_V1.json
```

The original worker observed 4,276,386 source bytes, including 4,018,695 retained NWS bytes. The worker's recorded capture cost was 0.306946 CPU and 2.660844 elapsed seconds. This review fetched one 192,103-byte GitHub archive, made one authorized private copy and independently reopened the 192,103-byte copy. The 5,344,334-byte immutable board was shared by the Website execution owner. No new weather, injury or football sources were collected.

Final verifier runs consumed 0.269 and 0.281 CPU seconds (0.269 and 0.281 elapsed), peak resident memory below 52 MiB, and produced identical output from both ZIPs. Five negative checks rejected an altered archive, altered board, post-capture NWS generation, changed grid identity and changed hourly field. An initial local checker stopped on differently formatted, numerically identical NWS point coordinates, including trailing zeros in the request. The final checker verifies the Weather.gov URL authority, exact numeric coordinates, raw geometry and grid. No source bytes changed. The initial failed run consumed 0.217 CPU seconds, and the intermediate successful run consumed 0.241 CPU seconds. Local inspection, connector overhead and the full mutation-test process were not metered end to end.

| Binding | SHA-256 |
|---|---|
| Original ZIP and private byte-for-byte readback | `58d22ae47ad045cbc4cc8ab4cff4a99020977b263a4b3a6eb3df867c66c2abf8` |
| Issued board | `9345e6c997a02cd4d190288b5b9eddfe69d0019fa3a8c3b643cceeacf62fef1c` |
| Member-level result | `0c772d32d1da0647524d4720b2289b675b3ebdc542ad8a80c704e7b6da8bbc2f` |
| Readback code | `325f39b9177de23e8070059cd730b210a9f1e832db836ea548913623f95c88df` |
