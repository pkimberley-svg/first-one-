# IT Inventory Tool

A small Python and SQLite command-line project for tracking device specifications,
retaining snapshot history, and identifying devices that need attention.

An IT support team could use it to investigate low disk space, check memory before
an upgrade, or identify devices whose inventory records need refreshing. It is a
learning project, not an enterprise endpoint-management platform.

## Quick start: fictional demo

Requires Python 3.10 or newer. Run these commands from the project directory.
The demo reads fictional records; it does not collect your computer's information.

```bash
python -m venv .venv
```

Activate the environment:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

Then install the dependency and run:

```bash
python -m pip install -r requirements.txt
python inventory.py import --csv examples/sample_inventory.csv --db data/demo.db
python inventory.py report --db data/demo.db --name latest
python inventory.py report --db data/demo.db --name low-disk
```

Expected low-disk output:

```text
asset_id,disk_free_gb,disk_free_percent
DEMO-001,40.0,8.0
DEMO-004,100.0,10.0
```

There are five demo snapshots representing four fictional devices. DEMO-001 has
two records so that the latest-inventory view can demonstrate using its newest
disk measurement. Reimporting the same file inserts zero additional rows.

## Collect a real device

Choose an asset tag that you will keep using for the same device:

```bash
python inventory.py collect --asset-id LAPTOP-001 --csv data/inventory.csv
python inventory.py import --csv data/inventory.csv --db data/inventory.db
python inventory.py report --db data/inventory.db --name summary
python inventory.py report --db data/inventory.db --name low-disk --min-free-percent 20
python inventory.py report --db data/inventory.db --name stale --stale-days 30
```

`collect` appends one local snapshot to CSV. `import` loads CSV records into SQLite.
Repeat both commands later to retain a history. To combine multiple devices, use
a unique tag on each device and import their CSV files into the same database.
The program has no background agent or automatic file-transfer service.

Collected fields: chosen asset ID, collection time, OS name and kernel/release,
CPU architecture, logical CPU count, installed RAM, system-volume disk capacity
and free space, boot time, and optionally hostname. Sizes labeled `gb` in the
schema are binary GiB (bytes divided by 1024³).

Hostnames are omitted unless `--include-hostname` is supplied. The collector does
not gather IP/MAC addresses, serial numbers, usernames, installed apps, passwords,
or file contents. Everything stays local. Treat real inventory as internal data;
`data/` and database files are excluded from Git by default. Only fictional demo
records belong in the public repository.

## How the data flows

1. `psutil` reads RAM, CPU, disk and boot information; Python's `platform` reads OS information.
2. A CSV stores human-readable snapshots.
3. Input validation checks headers, timestamps, numerical ranges and disk consistency.
4. SQLite stores historical snapshots with a composite primary key: `(asset_id, collected_at)`.
5. The `latest_inventory` view selects the newest snapshot per device.
6. Parameterized SQL reports answer support questions using those latest records.

An identical duplicate is skipped. A different record with the same device and
timestamp causes an error and rolls back that import. Timestamps are normalized
to UTC, avoiding errors when comparing snapshots from different timezones.

## SQL examples

[sql/queries.sql](sql/queries.sql) contains six commented queries: latest inventory,
low disk space, OS counts, stale records, device history, and low-memory devices.
If the SQLite CLI is installed, run:

```bash
sqlite3 -header -column data/demo.db ".read sql/queries.sql"
```

Alternatively, open the database in DB Browser for SQLite and paste individual
queries. The Python CLI itself does not require either application.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover imports, duplicate handling, rollback, latest-snapshot reports,
stale records, invalid data, SQL-like input, CSV headers and hostname opt-in.

## Limits

- A snapshot reports conditions at collection time, not continuous monitoring.
- Only the OS/system volume is measured. Secondary drives are not inspected.
- A stale record does not prove a device is offline, and an absent device cannot
  be detected without a separate expected-assets register.
- OS version is the platform's release/kernel value, not guaranteed to be a
  friendly marketing name such as Windows 11. No patch-compliance judgment is made.
- Asset tags are manually assigned; renamed tags appear as different devices.
- CSV appending is intended for one writer at a time. Do not concurrently collect
  to a shared CSV. Import separate files instead.
- An import reads the CSV into memory. This is meant for a small inventory.
- Live collection was tested on Linux; Windows/macOS require validation on those systems.
- If opening CSVs in a spreadsheet, treat externally supplied text as untrusted.
  Raw CSV preserves values and is not a spreadsheet formula sanitizer.

## Learning and authorship

This initial implementation was built with AI assistance as a portfolio learning
project. Before discussing it in an interview, work through
[docs/walkthrough.md](docs/walkthrough.md), run it yourself, and make a change you
can explain. The repository does not claim production deployment or professional
IT experience.

## References

- [Python sqlite3 documentation](https://docs.python.org/3/library/sqlite3.html)
- [Python CSV documentation](https://docs.python.org/3/library/csv.html)
- [psutil documentation](https://psutil.readthedocs.io/)
- [SQLite SELECT documentation](https://www.sqlite.org/lang_select.html)
