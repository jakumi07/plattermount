# Plattermount contributor guidance

Read [ROADMAP.md](ROADMAP.md), [BASE_PLAN.md](BASE_PLAN.md), and the relevant
code and tests before beginning work. The roadmap describes proposed product
direction; the code and tests show what exists. Implement a bounded slice,
respect milestone dependencies, and coordinate shared interfaces and schema
changes before parallel work. Update the roadmap or base plan when decisions
or implementation change them; ask the user about unresolved product choices
or changes that risk user data.

Keep the library offline-first and media files read-only. Preserve existing
records on unavailable drives and incomplete scans. Never store TMDb
credentials in the database, logs, or repository. Keep slow work off the GTK
thread and GTK updates on it; surface errors rather than silently discarding
them.

`indexing.py` discovers and parses files; `library.py` owns persistence and
scan reconciliation; integrations live in `metadata.py` and `playback.py`.
For schema changes append a migration in `migrations.py`; do not change
previous migrations. Migrations run in one transaction under a write lock.
Use individual SQL statements, not `executescript`, explicit commits, or other
operations that break the transaction. Test upgrades from existing versions,
rollback, data preservation, and rejection of newer databases.

Run `python3 -m unittest discover -s tests`. Tests use temporary data and mock
network, credentials, and player processes. GTK tests require PyGObject, GTK 4,
and a display; they skip otherwise. Report skipped checks honestly, and run a
display-backed test when changing GTK behavior. See the README for setup.
