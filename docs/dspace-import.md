# Import public DSpace metadata

The collector stores raw public item snapshots under `backend/runtime/uth-dspace/records/<uuid>.json`. This importer does not make network requests, download full text, or access Qdrant.

Each snapshot contains `source_url`, an aware ISO `fetched_at` timestamp, `record` (the DSpace JSON object) and `sha256`. The hash is SHA-256 of the UTF-8 canonical JSON record using `ensure_ascii=False`, `sort_keys=True`, `separators=(',', ':')`.

From the repository root:

```powershell
# Collect the current public sitemap inventory; reuse valid local snapshots on resume.
backend/.venv/Scripts/python.exe scripts/collect_dspace.py --output backend/runtime/uth-dspace
# Stage and review without opening/creating the application database.
backend/.venv/Scripts/python.exe scripts/import_dspace.py backend/runtime/uth-dspace/records --publish
# Back up the existing SQLite database first; then apply explicitly.
backend/.venv/Scripts/python.exe scripts/import_dspace.py backend/runtime/uth-dspace/records --publish --apply
# Stop the API before opening local Qdrant from CLI.
Push-Location backend
./.venv/Scripts/python.exe -m app.cli index --namespace books
Pop-Location
```

Collection is fixed to UTH's public digital repository. It rechecks robots, uses at most two workers with globally paced starts (at least0.25 seconds apart, slower if robots requires), respects Retry-After and checkpoints canonical hashes. Per-item401/404/410 are recorded separately; authentication is never attempted. Global403/robots denial or persistent busy responses stop collection. `--limit N` is a partial smoke only. Inspect manifest.json for every target, collected/restricted/failed/remaining counts; complete means reconciled inventory, not universally readable metadata. Never run two collectors or two local-Qdrant owners concurrently. Resume preserves the first successful snapshot; use a separately reviewed refresh/reconciliation policy for changed or withdrawn upstream records.

The31/10/2026 run reconciled5,578 items:5,569 public metadata snapshots and9 restricted401 items, zero technical failures/remaining. Import accepted5,568 and quarantined one missing-title source. The main catalog contains5,569 records including its earlier OPAC seed. Repeat apply imported0/skipped5,568. The initial SQLite backup is local/private; runtime metadata, vectors, training weights and backups are ignored by Git. A fresh checkout must collect/import or restore an authorized data package.

Without `--publish`, new records remain drafts. Without `--apply`, no catalog writes occur. The report defaults to `dspace-import-report.json` alongside the records directory; `--report PATH` selects another path outside the raw records directory. A rejected snapshot produces exit1 and a filename/reason entry in the report. An explicit apply imports accepted records atomically even if other snapshots were rejected; reconcile the report before claiming complete coverage.

`normalize_snapshot(snapshot, published=False)` returns the existing `BookInput`. It requires canonical matching UTH item URLs/UUIDs, matching content hashes, an aware fetch timestamp, item type and explicit archived/discoverable/nonwithdrawn flags. It keeps source metadata missing instead of inventing an abstract, year or availability. Unknown/multiple issue years remain blank. Labelled supervisor entries (`GVHD`, `CBHD`, người hướng dẫn) are omitted from the author display; raw metadata remains untouched. Overlong bibliographic fields are rejected for review, never silently clipped. Every staged JSON file is accepted or reported rejected, including malformed files and filename/record identity mismatches.

Imports use one `BEGIN IMMEDIATE` transaction and source URL identity. An existing record is always skipped, preserving operator edits, draft status and withdrawals. No missing source is deleted.

## Incremental refresh and reconciliation

Use `scripts/reconcile_dspace.py` for reviewed incremental refreshes against the live DSpace sitemap and catalog:

```powershell
# 1. Refresh snapshots incrementally using sitemap <lastmod> and write a dry-run report (no SQLite writes).
backend/.venv/Scripts/python.exe scripts/reconcile_dspace.py --output backend/runtime/uth-dspace --refresh lastmod --publish --report backend/runtime/uth-dspace/dspace-reconcile-report.json
# 2. Review withdrawn, changed, new and rejected entries in the report.
# 3. Back up SQLite first, then apply the exact reviewed snapshot directory in one BEGIN IMMEDIATE transaction.
backend/.venv/Scripts/python.exe scripts/reconcile_dspace.py --skip-collect --output backend/runtime/uth-dspace --apply --publish --report backend/runtime/uth-dspace/dspace-reconcile-report.json
# 4. Stop the API before opening local Qdrant from CLI, then refresh the books vector index.
Push-Location backend
./.venv/Scripts/python.exe -m app.cli index --namespace books
Pop-Location
```

Reconciliation semantics:

- **Single-owner safety**: `scripts/collect_dspace.py` acquires an exclusive non-blocking `collector.lock` per output directory so two collectors cannot run concurrently. Incomplete or `--limit` collections refuse withdrawal classification and `--apply`.
- **`<lastmod>` incremental refresh (`--refresh lastmod`, default)**: reuses valid local snapshots whose sitemap `<lastmod>` is strictly older than `fetched_at - 24h` (or matches a recorded `sitemap_lastmod`), while re-fetching new, recently modified and previously unavailable items plus confirming catalog URLs absent from the fresh sitemap. Pass `--refresh all` to force full re-fetch.
- **Dry-run default**: without `--apply`, SQLite is opened strictly read-only (`?mode=ro`, or treated as empty if absent) and zero database writes occur. Every decision is recorded in the JSON report file outside `records/` and never overwriting SQLite or its `-wal`/`-shm`/`-journal` files.
- **Explicit `--apply`**: runs in one `BEGIN IMMEDIATE` transaction with a `book.dspace_reconcile` audit entry.
  - **Withdrawn sources** (previously published DSpace records missing or rejected upstream) are marked `published = 0` (draft/withdrawn) — records and their history are never deleted, and non-DSpace (OPAC/manual) books are never touched.
  - **Changed records** (same canonical source URL, different canonical SHA-256) update bibliographic fields while preserving `published`/draft status and never overwriting operator edits (detected via `book_dspace_sync.synced_fields_sha256`, `audit` edit records, optional `--baseline-records`, and an in-transaction re-check).
  - **New records** are imported as drafts by default (or published with `--publish`). Previously withdrawn records that reappear upstream stay drafts until reviewed by an operator.

## Scheduled incremental refresh automation

Use `scripts/scheduled_dspace_refresh.py` to keep the DSpace catalog fresh automatically without manual CLI runs while preserving every safety invariant above (`collector.lock`, `--refresh lastmod`, dry-run default check, operator-edit/draft preservation, and a single `BEGIN IMMEDIATE` transaction):

```powershell
# Run once with the documented default configuration (daily off-hours template):
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --config scripts/schedule/dspace-refresh.config.example.json

# Dry-run only (collect + dry-run + guard evaluation; never backs up or writes SQLite):
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --config scripts/schedule/dspace-refresh.config.example.json --dry-run-only

# Inspect latest scheduled run health, age, and consecutive non-OK count (read-only):
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --status
```

### Pipeline and safety guards

1. **Exclusive locks**: acquires `scheduled-refresh.lock` and checks/respects `collector.lock` inside the output directory. If either lock is held, the wrapper aborts immediately (`exit 4`, `decision="aborted_lock_held"`) with zero database writes.
2. **Incremental collection (`--refresh lastmod`)**: reuses valid local snapshots and only fetches new, modified, or newly missing published catalog items. Incomplete or failed collection (`failed > 0`, `stopped = true`, `complete = false`, or upstream outage) aborts (`exit 5`) with zero database writes.
3. **Read-only dry-run & guard evaluation**: runs `plan_reconciliation()` strictly read-only (`?mode=ro`) and evaluates configurable thresholds (defaults in `scripts/schedule/dspace-refresh.config.example.json`):
   - `max_withdrawals = 10` (absolute cap)
   - `max_withdrawal_ratio = 0.02` (2% cap when published DSpace catalog `>= 100`)
   - `min_inventory_ratio = 0.85` (inventory floor relative to published DSpace catalog `>= 100`)
   - `max_rejected = 25` and `max_rejected_in_catalog = 10`
   If any guard trips, the run **holds for operator review** (`exit 3`, `decision="held_for_review"`) with zero backups and zero database writes, recording the exact diff in `dspace-reconcile-report.json` and actionable next steps in the run report. Mass withdrawals are never auto-applied.
4. **No-op fast-path**: if dry-run shows zero pending database mutations, the wrapper skips SQLite backup, skips `--apply`, and skips Qdrant re-indexing (`exit 0`, `decision="noop_up_to_date"`).
5. **Pre-apply SQLite backup & verification**: when mutations are pending, invokes `python -m app.cli backup <backup_dir>` into `<db_dir>/backups/dspace-refresh/dspace-refresh-<UTC>-<run_id>/` and verifies the backup read-only with `PRAGMA quick_check` before applying. Backup failure aborts (`exit 6`) with zero writes. After a successful apply, retains the newest `keep_backups` (default `14`) `dspace-refresh-*` folders without touching manual backups.
6. **Atomic apply & optional books vector reindex**: applies all changes in one `BEGIN IMMEDIATE` transaction (`book.dspace_reconcile` audit entry). When published books changed, `--reindex auto` (default) runs `python -m app.cli index --namespace books` and gracefully defers if local Qdrant is locked by a running API (`status="deferred_qdrant_locked"`, `exit 0`); `--reindex cli` requires exclusive Qdrant access and fails loudly (`exit 7`) if locked; `--reindex off` skips re-indexing.
7. **Structured logs & per-run reports**: writes rotating JSONL logs to `<output>/runs/scheduled-refresh.log.jsonl`, a full per-run JSON report to `<output>/runs/<UTC>-<run_id>.json`, an atomic pointer `<output>/runs/latest.json`, and a compact ledger `<output>/runs/history.jsonl`.

### Windows Task Scheduler (default cadence: daily 03:15 local, off-hours)

Copy `scripts/schedule/dspace-refresh.config.example.json` to `backend/runtime/dspace-refresh.config.json` (gitignored) to customize thresholds or paths, then register the task from the repository root:

```powershell
# Preview rendered XML first:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -RenderOnly -Time 03:15

# Register daily off-hours scheduled task (default 03:15 local, random delay up to 10m, IgnoreNew overlap policy):
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Time 03:15

# Verify registration or remove:
schtasks.exe /Query /TN UTH-Library-DSpace-Refresh /FO LIST
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Unregister
```

The task invokes `scripts/schedule/windows/run-dspace-refresh.ps1` (see `scripts/schedule/windows/dspace-refresh-task.xml`).

### Linux server alternatives (systemd timer or cron)

- **systemd timer (recommended on Linux)**: copy `scripts/schedule/linux/uth-dspace-refresh.service` and `scripts/schedule/linux/uth-dspace-refresh.timer` to `/etc/systemd/system/`, adjust paths/user (`/opt/uth-library`, `uth-library`) and `OnCalendar=*-*-* 03:15:00` if desired, then run `sudo systemctl daemon-reload && sudo systemctl enable --now uth-dspace-refresh.timer`.
- **cron**: install `scripts/schedule/linux/dspace-refresh.cron` (daily `15 3 * * *` wrapped in `flock -n`) under `/etc/cron.d/uth-dspace-refresh` after adjusting paths.

### Operator hold / recovery runbook

- **Exit 3 (`held_for_review`)**: inspect `<output>/runs/latest.json` and `<output>/dspace-reconcile-report.json`. If the upstream withdrawals or rejections are confirmed legitimate, apply that exact staged directory without re-collecting:
  ```powershell
  backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --skip-collect --config scripts/schedule/dspace-refresh.config.example.json --approve-withdrawals
  ```
  If upstream DSpace had a transient partial sitemap, leave it untouched — the next scheduled run will re-collect cleanly. Never put `--approve-withdrawals` in an unattended schedule.
- **Exit 4 (`aborted_lock_held`)**: wait for the active collector/refresh process to finish; no writes occurred.
- **Exit 5 (`aborted_collection_failed` / `aborted_collection_incomplete`)**: inspect `<output>/manifest.json` and `<output>/runs/scheduled-refresh.log.jsonl`; no writes occurred and the next daily run retries with `--refresh lastmod`.
- **Exit 6 (`aborted_backup_failed`)**: check free disk space, backup folder permissions, and SQLite health before retrying; no writes occurred.
- **Rollback**: stop the API and restore the timestamped pre-apply backup from `<db_dir>/backups/dspace-refresh/dspace-refresh-<UTC>-<run_id>/library.sqlite3` using `scripts/restore.py` as documented in [docs/operations.md](operations.md#restore-và-rollback).

The existing catalog normalizes/scans rows and performs fuzzy comparisons in Python. At several thousand records, measure real lookup latency before claiming capacity; this importer does not change ranking or search architecture.

Prepare the books index **before** a demonstration after a bulk import. The current5,569 published records produce18,441 embedding chunks; the first CPU build takes many minutes and holds local Qdrant exclusively. Do not leave this first build to a reader's semantic-search request. Unchanged later builds reuse persisted hashes/embeddings. The five local full-catalog lexical probes measured680–1,044ms each; these are single-run measurements, not a concurrent-service SLA.
