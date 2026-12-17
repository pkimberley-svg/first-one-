-- Run after importing the sample CSV. All sample devices are fictional.
-- 1. Latest device inventory (history must not double-count devices).
SELECT asset_id, os_name, os_version, ram_gb, disk_free_percent, collected_at
FROM latest_inventory ORDER BY asset_id;

-- 2. Devices below 15% free space: useful for proactive support tickets.
SELECT asset_id, disk_free_gb, disk_free_percent
FROM latest_inventory WHERE disk_free_percent < 15
ORDER BY disk_free_percent;

-- 3. Counts and average memory by operating system for planning.
SELECT os_name, COUNT(*) AS devices, ROUND(AVG(ram_gb), 1) AS avg_ram_gb
FROM latest_inventory GROUP BY os_name ORDER BY devices DESC;

-- 4. Devices that have not submitted a snapshot in 30 days.
-- Stale means no recent data; it does not prove a device is offline.
SELECT asset_id, collected_at
FROM latest_inventory
WHERE julianday('now') - julianday(collected_at) > 30;

-- 5. A device's history: investigate why its disk-space warning changed.
SELECT collected_at, disk_free_gb, disk_free_percent
FROM snapshots WHERE asset_id = 'DEMO-001' ORDER BY collected_at;

-- 6. Endpoints that may benefit from a RAM upgrade.
SELECT asset_id, os_name, ram_gb
FROM latest_inventory WHERE ram_gb < 16 ORDER BY ram_gb;
