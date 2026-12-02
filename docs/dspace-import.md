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

The existing catalog normalizes/scans rows and performs fuzzy comparisons in Python. At several thousand records, measure real lookup latency before claiming capacity; this importer does not change ranking or search architecture.

Prepare the books index **before** a demonstration after a bulk import. The current5,569 published records produce18,441 embedding chunks; the first CPU build takes many minutes and holds local Qdrant exclusively. Do not leave this first build to a reader's semantic-search request. Unchanged later builds reuse persisted hashes/embeddings. The five local full-catalog lexical probes measured680–1,044ms each; these are single-run measurements, not a concurrent-service SLA.
