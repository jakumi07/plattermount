# Shared development base: execution plan

Status: foundation implemented in this session, subject to the verification
reported with the change. This is the first milestone of
[ROADMAP.md](ROADMAP.md), not a request to implement later features.

## Goal and constraints

Make future work safer and easier to coordinate without replacing the working
MVP. Preserve its GTK workflows, SQLite data, optional TMDb integration,
external playback, and offline behavior. Before this foundation, `library.py`
combined parsing, scanning and persistence, while `ui.py` owned presentation
and background orchestration. SQLite is at
`user_version = 1`, and TV metadata currently uses a case-folded title key.
The existing test command is `python3 -m unittest discover -s tests`; GTK tests
require GTK 4 and a display and otherwise skip.

## Execution sequence

1. **Establish the baseline.** Run the existing suite and record which GTK
   checks run or skip. Exercise startup if GTK and a display are available.
   Capture the existing schema, public behavior, and relevant failure paths in
   focused characterization tests only where refactoring would otherwise lack
   protection. Do not change behavior to make tests pass.
2. **Make plans discoverable and maintainable.** Add concise repository agent
   guidance pointing to the roadmap and this plan, defining the source of
   truth, small-slice workflow, test expectations, and how to record and
   reconcile decisions. Avoid duplicating the roadmap in the guidance. Check
   for existing applicable agent instructions first and extend rather than
   conflict with them. Use the roadmap's milestone dependencies to coordinate
   shared files and interfaces; parallel work should agree on contracts before
   touching a shared boundary.
3. **Introduce safe database evolution.** Refactor initialization into a
   small explicit, ordered migration mechanism that recognizes existing v1
   databases and creates new databases correctly. Migrations must be atomic,
   advance `user_version` only after successful changes, reject newer
   versions, and leave existing records/settings/matches intact. Test fresh
   creation, existing v1 data, rollback on failure, and newer-version refusal.
   Do not migrate media identities or alter the schema merely for future use.
4. **Clarify boundaries incrementally.** Extract only the existing
   responsibilities needed to make future indexing, persistence, metadata and
   playback work independently testable. Preserve the current observable
   behavior and call sites where practical; introduce small typed data
   contracts only at real boundaries rather than a framework or plugin API.
   Keep background work off the GTK thread and surface errors as today or
   better. No speculative rewrite of the UI or storage model.
5. **Make verification repeatable.** Document prerequisites and commands for
   headless core tests and display-backed GTK tests, including how to identify
   skips. Add minimal automation only if it can exercise the existing suite
   reliably with the required system dependencies; do not claim a skipped GTK
   test as a pass. Keep tests isolated from real user data, network services,
   credentials, and media players.
6. **Review the resulting base.** Run the full existing suite and new focused
   tests, plus a GTK smoke check when the environment permits. Check that a
   copy of a v1 database opens without losing records and that scan, relink,
   offline browsing, metadata selection, and player launch retain their
   current behavior. Document limitations and any checks not actually run.

## Acceptance criteria

- A new contributor or agent can locate the product direction, dependencies,
  open decisions, and verification instructions from repository guidance.
- Fresh and existing v1 libraries open successfully; migration failure cannot
  leave a partially upgraded database, and newer versions fail explicitly.
- Refactored boundaries support isolated tests without GTK, a live service, or
  a real player; no existing workflow or persisted data is intentionally
  changed.
- The full test result and any unavailable display-backed verification are
  reported honestly. README instructions match the delivered code.
- The work contains no new roadmap feature, media deletion, server, background
  daemon, plugin framework, or user-facing behavior change masquerading as
  infrastructure.

## Coordination rules

The roadmap is the product direction; this file is the scope and order for
the foundation. Source code and tests describe what is actually implemented.
When they disagree, investigate and update the appropriate document as part of
the change; do not silently invent a product decision. Future feature work
should identify its milestone, prerequisites, touched interfaces, migration
and test plan before implementation. Shared schema or interface changes
should be coordinated before parallel work begins. If a decision affects
product behavior or risks data loss, seek user direction instead of guessing.

## Delivered foundation

The existing filename parsing and filesystem discovery live in `indexing.py`;
`library.py` retains scan reconciliation and persistence. Ordered,
transactional migrations are in `migrations.py`, with no schema change from
v1. [AGENTS.md](AGENTS.md) points future contributors to the plans and
documents migration and coordination constraints. The README describes core
and display-backed test prerequisites. These boundaries are deliberately
small; future features and their unresolved decisions remain in the roadmap.
