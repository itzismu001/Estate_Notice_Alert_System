# Property Search Performance Optimization

## Optimization Strategy

- Normalize search criteria once.
- Retrieve only required entity columns.
- Filter candidate notice IDs before loading full records.
- Preserve final Python matching and evidence validation.
- Preserve ALL and ANY matching semantics.
- Restrict search results to approved notices.
- No database schema changes.

## Benchmark Environment

- Database: PostgreSQL
- Isolated database: estate_notice_integration_test
- Dataset sizes: 1,000, 5,000 and 10,000 notices
- Maximum synthetic entities: 30,000
- Five measured executions per scenario after warm-up
- All temporary records rolled back

## Results at 10,000 Notices

| Scenario | Before (ms) | After (ms) |
|---|---:|---:|
| Site exact | 661.83 | 92.75 |
| Survey exact | 716.28 | 124.46 |
| Location contains | 499.12 | 82.62 |
| Multiple criteria | 906.21 | 166.34 |
| No match | 687.13 | 90.51 |

## Database Queries

- Matching searches: 51 reduced to 3
- No-match searches: 51 reduced to 1

## Data Integrity

- All 15 benchmark scenarios passed.
- Original notice count: 37
- Original entity count: 108
- Database rollback passed.

## Remaining Limitations

- Candidate entity values are still scanned in Python.
- Survey exact median exceeds the 100 ms target.
- Broad searches may load large candidate sets.
- Database-level pagination is pending.
- Persistent normalized keys and indexes are pending.
- Synthetic benchmarks do not establish production capacity.
- Concurrent search and entity updates require further testing.
