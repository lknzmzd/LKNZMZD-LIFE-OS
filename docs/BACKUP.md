# Backup and recovery

Backups contain private task and finance data and the password hash. Store them in an access-controlled, encrypted location outside Git. Sessions are intentionally excluded. The test runs a real PostgreSQL custom-format dump and restores it into a fresh isolated database.

## Create backup

From the repository folder while the database is running:

```sh
docker compose exec -T db pg_dump -U lifeos -d lifeos --format=custom --exclude-table-data=sessions -f /tmp/lifeos.dump
docker compose cp db:/tmp/lifeos.dump ./lifeos.dump
docker compose exec -T db rm /tmp/lifeos.dump
```

Move the dump into encrypted storage, verify its checksum, and keep dated copies. Never commit it.

## Test recovery without overwriting live data

Choose an unused database name, for example lifeos_recovery. Stop the application if recovering to a replacement instance (not needed for the isolated drill).

```sh
docker compose cp ./lifeos.dump db:/tmp/lifeos.dump
docker compose exec -T db createdb -U lifeos lifeos_recovery
docker compose exec -T db pg_restore -U lifeos -d lifeos_recovery --exit-on-error /tmp/lifeos.dump
docker compose exec -T db psql -U lifeos -d lifeos_recovery -c "SELECT count(*) FROM tasks;"
docker compose exec -T db psql -U lifeos -d lifeos_recovery -c "SELECT count(*) FROM sessions;"
docker compose exec -T db rm /tmp/lifeos.dump
```

The sessions count must be zero. Check the finance tables (finance_transactions, finance_budgets, finance_bills, finance_goals) as well as tasks. Verify recovered records from a separate loopback-only application instance against lifeos_recovery before switching. Never overwrite the original database during a drill. Recovery of an older backup also restores the older password hash: reset the owner password and revoke sessions before using a recovered instance. A full production cutover and encrypted automated backups remain future work.

