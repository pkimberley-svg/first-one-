# Understand the project before putting it on a resume

## First session: get a result

Run the fictional demo in the README. Check the CSV: why does DEMO-001 appear
twice there, but only once in the latest-inventory report? Its 16% free-space
record is older than its 8% record. Reports should use the newest measurement.

Change the low-disk threshold to 9%. Only DEMO-001 should appear. This is a
support policy you choose, not a universal definition of a disk problem.

## Second session: follow one record

Read `collect_snapshot`, then `append_snapshot`. Find where bytes become GiB and
why the hostname is blank by default. Collect a snapshot on your own device and
inspect the local CSV without committing it.

Read `read_csv` and `validate_row`. What happens if a memory value is missing,
a percentage is 150, or a timestamp has no timezone?

## Third session: understand the database

Read `SCHEMA`. A device can have many historical snapshots, but cannot have two
different snapshots with the same asset ID and timestamp. That pair is the
primary key. `latest_inventory` is a query-backed view, not a duplicate table.

Read `import_csv`. Values are passed to SQL using `?` placeholders. This keeps
data separate from executable SQL. A transaction means a failed import does not
leave some new records behind. Try the same import twice and inspect the counts.

## Fourth session: make it your own

Choose one extension and implement it yourself:

1. Add a `low-memory` CLI report for devices with less than 16 GiB RAM.
2. Add an expected-assets CSV, then find devices that have never reported.
3. Compare the two newest snapshots and report disk-space changes.

Write down the problem, your approach, one bug you encountered, and how you
verified the result. Commit the change with a clear message.

## Questions to practice aloud

- Why keep CSV and SQLite instead of choosing only one?
- What does a primary key prevent?
- Why must reports use the newest record for each device?
- Why is SQL parameterization useful?
- What does a stale record tell you, and what does it not tell you?
- Which parts did you build or modify yourself, and where did AI help?

After running and understanding it, an accurate project description is:

> Developed and customized an AI-assisted Python/SQLite inventory tool that exports
> device snapshots to CSV and reports low disk space and stale inventory records.

Do not claim it managed a real company fleet unless you actually deployed it.
