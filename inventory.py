"""Collect device snapshots, import CSV into SQLite, and run IT inventory reports."""

import argparse
import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import platform
import sqlite3
import sys

import psutil

FIELDS = [
    "asset_id", "collected_at", "hostname", "os_name", "os_version",
    "architecture", "cpu_logical", "ram_gb", "disk_total_gb", "disk_free_gb",
    "disk_free_percent", "boot_time",
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    asset_id TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    hostname TEXT NOT NULL,
    os_name TEXT NOT NULL,
    os_version TEXT NOT NULL,
    architecture TEXT NOT NULL,
    cpu_logical INTEGER NOT NULL CHECK (cpu_logical > 0),
    ram_gb REAL NOT NULL CHECK (ram_gb > 0),
    disk_total_gb REAL NOT NULL CHECK (disk_total_gb > 0),
    disk_free_gb REAL NOT NULL CHECK (disk_free_gb >= 0),
    disk_free_percent REAL NOT NULL CHECK (disk_free_percent BETWEEN 0 AND 100),
    boot_time TEXT NOT NULL,
    PRIMARY KEY (asset_id, collected_at)
);
CREATE VIEW IF NOT EXISTS latest_inventory AS
SELECT s.* FROM snapshots AS s
JOIN (
    SELECT asset_id, MAX(collected_at) AS collected_at
    FROM snapshots GROUP BY asset_id
) AS newest USING (asset_id, collected_at);
"""


def utc_time(value):
    """Normalize timezone-aware ISO timestamps so text ordering is reliable."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def validate_row(row):
    if set(row) != set(FIELDS) or any(value is None for value in row.values()):
        raise ValueError("CSV columns must exactly match the inventory schema")
    clean = dict(row)
    for field in FIELDS:
        if not isinstance(clean[field], str):
            raise ValueError(f"{field} must be CSV text")
        clean[field] = clean[field].strip()
    for field in ("asset_id", "os_name", "os_version", "architecture"):
        if not clean[field] or len(clean[field]) > 200:
            raise ValueError(f"{field} must contain 1–200 characters")
    if len(clean["hostname"]) > 200:
        raise ValueError("hostname is too long")
    clean["collected_at"] = utc_time(clean["collected_at"])
    clean["boot_time"] = utc_time(clean["boot_time"])
    if clean["boot_time"] > clean["collected_at"]:
        raise ValueError("boot_time cannot be after collected_at")
    clean["cpu_logical"] = int(clean["cpu_logical"])
    if clean["cpu_logical"] <= 0:
        raise ValueError("cpu_logical must be positive")
    for field in ("ram_gb", "disk_total_gb", "disk_free_gb", "disk_free_percent"):
        clean[field] = float(clean[field])
        if not math.isfinite(clean[field]):
            raise ValueError(f"{field} must be a finite number")
    if clean["ram_gb"] <= 0 or clean["disk_total_gb"] <= 0:
        raise ValueError("RAM and disk totals must be positive")
    if not 0 <= clean["disk_free_gb"] <= clean["disk_total_gb"]:
        raise ValueError("free disk space must be between zero and total capacity")
    if not 0 <= clean["disk_free_percent"] <= 100:
        raise ValueError("disk_free_percent must be between 0 and 100")
    expected = 100 * clean["disk_free_gb"] / clean["disk_total_gb"]
    if abs(expected - clean["disk_free_percent"]) > 1:
        raise ValueError("disk percentage disagrees with free/total space")
    return clean


def read_csv(path):
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(FIELDS):
            raise ValueError("CSV header must contain each inventory column exactly once")
        for number, row in enumerate(reader, start=2):
            try:
                rows.append(validate_row(row))
            except (ValueError, TypeError, OverflowError) as error:
                raise ValueError(f"CSV row {number}: {error}") from error
    return rows


def collect_snapshot(asset_id, include_hostname=False):
    # Inspect the OS/system volume, not every mounted or network drive.
    disk = psutil.disk_usage(Path.home().anchor)
    gib = 1024 ** 3
    row = {
        "asset_id": asset_id,
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "hostname": platform.node() if include_hostname else "",
        "os_name": platform.system(),
        "os_version": platform.release(),
        "architecture": platform.machine() or "unknown",
        "cpu_logical": psutil.cpu_count(logical=True) or 1,
        "ram_gb": round(psutil.virtual_memory().total / gib, 3),
        "disk_total_gb": round(disk.total / gib, 3),
        "disk_free_gb": round(disk.free / gib, 3),
        "disk_free_percent": round(100 * disk.free / disk.total, 2),
        "boot_time": datetime.fromtimestamp(
            psutil.boot_time(), timezone.utc
        ).isoformat(timespec="seconds"),
    }
    return validate_row({key: str(value) for key, value in row.items()})


def append_snapshot(path, snapshot):
    """Only append to files that already follow our schema."""
    path = Path(path)
    has_header = path.exists() and path.stat().st_size > 0
    if has_header:
        read_csv(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if not has_header:
            writer.writeheader()
        writer.writerow(snapshot)


def import_csv(csv_path, db_path):
    # Validate the whole CSV before modifying the database.
    rows = read_csv(csv_path)
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    inserted = 0
    try:
        connection.executescript(SCHEMA)
        with connection:
            for row in rows:
                values = tuple(row[field] for field in FIELDS)
                existing = connection.execute(
                    "SELECT * FROM snapshots WHERE asset_id = ? AND collected_at = ?",
                    (row["asset_id"], row["collected_at"]),
                ).fetchone()
                if existing is not None:
                    if existing != values:
                        raise ValueError(
                            f"Conflicting snapshot: {row['asset_id']} at {row['collected_at']}"
                        )
                    continue
                connection.execute(
                    f"INSERT INTO snapshots ({', '.join(FIELDS)}) "
                    f"VALUES ({', '.join('?' for _ in FIELDS)})", values,
                )
                inserted += 1
    finally:
        connection.close()
    return inserted, len(rows) - inserted


def report(db_path, name, min_free_percent=15, stale_days=30):
    if not 0 <= min_free_percent <= 100 or stale_days < 0:
        raise ValueError("disk threshold must be 0–100; stale days must be nonnegative")
    queries = {
        "latest": (
            "SELECT asset_id, os_name, ram_gb, disk_free_percent, collected_at "
            "FROM latest_inventory ORDER BY asset_id", (),
        ),
        "summary": (
            "SELECT os_name, COUNT(*) AS devices, ROUND(AVG(ram_gb), 1) AS avg_ram_gb "
            "FROM latest_inventory GROUP BY os_name ORDER BY devices DESC, os_name", (),
        ),
        "low-disk": (
            "SELECT asset_id, disk_free_gb, disk_free_percent FROM latest_inventory "
            "WHERE disk_free_percent < ? ORDER BY disk_free_percent, asset_id",
            (min_free_percent,),
        ),
        "stale": (
            "SELECT asset_id, collected_at FROM latest_inventory "
            "WHERE julianday('now') - julianday(collected_at) > ? "
            "ORDER BY collected_at, asset_id", (stale_days,),
        ),
    }
    query, params = queries[name]
    # Read-only mode prevents a typo from creating a new empty database.
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        cursor = connection.execute(query, params)
        return [item[0] for item in cursor.description], cursor.fetchall()
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="Append this device's snapshot to CSV")
    collect.add_argument("--asset-id", required=True, help="Your chosen inventory tag")
    collect.add_argument("--csv", type=Path, default=Path("data/inventory.csv"))
    collect.add_argument("--include-hostname", action="store_true")
    load = commands.add_parser("import", help="Load validated CSV snapshots into SQLite")
    load.add_argument("--csv", type=Path, required=True)
    load.add_argument("--db", type=Path, default=Path("data/inventory.db"))
    show = commands.add_parser("report", help="Run a read-only SQL report; output is CSV")
    show.add_argument("--db", type=Path, default=Path("data/inventory.db"))
    show.add_argument("--name", choices=["latest", "summary", "low-disk", "stale"], default="latest")
    show.add_argument("--min-free-percent", type=float, default=15)
    show.add_argument("--stale-days", type=int, default=30)
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            row = collect_snapshot(args.asset_id, args.include_hostname)
            append_snapshot(args.csv, row)
            print(f"Saved snapshot for {row['asset_id']} to {args.csv}")
        elif args.command == "import":
            inserted, skipped = import_csv(args.csv, args.db)
            print(f"Imported {inserted} snapshots; skipped {skipped} identical duplicates.")
        else:
            headers, rows = report(args.db, args.name, args.min_free_percent, args.stale_days)
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)
    except (OSError, ValueError, sqlite3.Error, psutil.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
