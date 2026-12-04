# Plattermount development roadmap

Status: proposed direction, not implemented or a promise of scope. The current
MVP and its actual behavior are described in [README.md](README.md). The
immediate foundation work is specified in [BASE_PLAN.md](BASE_PLAN.md).
Update these documents when a product decision or implementation changes the
direction; do not treat suggestions here as authorization for unrelated work.

## Product direction

Plattermount is a lightweight, offline-first Linux desktop library for movies
and TV stored on local and external drives. It indexes files, presents a
visual library, caches optional metadata and artwork, and delegates playback
to installed native players. Browsing and playback of available files must
not require a network connection, account, media server, or always-on daemon.
Keep the application useful without TMDb and avoid altering or deleting media.

The existing application uses Python 3.10+, GTK 4/PyGObject, SQLite, optional
TMDb and Secret Service, and mpv/VLC. Preserve these choices unless a future
decision explicitly changes them. Its MVP already supports folder scanning,
basic filename parsing, browsing/search/filtering, manual TMDb matching,
cached artwork, external playback, unavailable files, and folder relinking.
It does not currently track watch progress or mount drives.

## Cross-cutting requirements

- Treat media as read-only, except for the user-confirmed import in
  milestone 7 once its policy is decided. A missing drive, incomplete scan, failed network
  request, or restart must not silently erase the user's library, matches,
  or future watch state.
- Keep unavailable items visible and make recovery understandable. A folder
  existing is not proof that its external drive is mounted.
- Metadata matching must be user-controlled, reversible, and work offline with
  cached information. Store credentials in Secret Service, not SQLite, logs,
  or the repository. Respect TMDb attribution and API terms.
- Keep GTK responsive during disk and network work; show progress, errors, and
  cancellation where operations are long-running. GTK updates belong on the
  main thread.
- Preserve existing user data through versioned, tested migrations and provide
  a safe failure path for newer, corrupt, or interrupted databases.
- Prefer focused features with clear boundaries and tests over a plugin system,
  server architecture, speculative abstractions, or broad rewrites.

## Ordered milestones

Dependencies are gates, not dates. Each milestone should be delivered in
small independently reviewable changes after its prerequisites are met.

### 0. Shared foundation

Execute [BASE_PLAN.md](BASE_PLAN.md) first. Establish durable agent guidance,
small testable service boundaries, database migration discipline, and a
repeatable verification path while preserving the MVP. Do not introduce the
future features below as part of the foundation.

### 1. Reliable library and drive handling

- Improve scans with visible progress, cancellation, and per-root coordination;
  prevent stale or overlapping scans from marking valid files absent.
- Distinguish a known disconnected drive from an accessible empty folder
  where feasible. Investigate Linux mount identity and its limitations before
  choosing a mechanism; never automatically remove records on uncertainty.
- Make root removal, relinking, and recovery explicit and safe. Define what
  happens to associated records and require confirmation for destructive
  library operations; never delete the media files.
- Expand filename parsing and provide an actionable unmatched/correction
  workflow. Support common episode layouts without silently guessing identity.

Progress: per-root scan locking, scan progress, cancellation (cancelled scans
change no records), confirmation before an empty successful scan marks
previously present files unavailable, and a user-controlled unmatched-file
correction workflow are implemented. Corrections persist across rescans and
can be reset to the current filename parser result. Drive-disconnect
classification for known mountpoints and confirmed root removal with retained
records are implemented; further parser layouts remain. The parser supports
`SxxExx` names with optional separators,
`NxMM`, explicit `Season N Episode M` names, and numbered files inside a
`Show/Season N/` directory. It also recognizes numbered season directories
such as `Show/1/01 - Pilot.mkv` when nested under a named show directory.
Bracketed or parenthesized episode markers are supported for named formats
and for titleless markers resolved from a named show directory. Titleless
`SxxExx` and `NxMM` filenames use that directory for their title; without
the context the file remains unmatched.
Files containing multiple episode identifiers remain unmatched because the
library currently stores one episode per file.
Regression coverage verifies cancellation after finding files, root removal or
relinking during a scan, and a mount disappearing mid-scan do not reconcile
unseen files.

#### Mount identity investigation

Roots now retain optional evidence of whether a root was a mountpoint when it
was added or relinked. Existing roots upgraded from earlier versions remain
unknown because their history cannot establish this. A path that is still a
directory is not evidence that a previously observed mount is present. If an
expected mountpoint disappears, scans report it and leave file records
unchanged rather than scanning the underlying directory.

Linux exposes the current process's mount namespace in
[`/proc/self/mountinfo`](https://man7.org/linux/man-pages/man5/proc_pid_mountinfo.5.html).
Its mount ID can be reused after unmount; its `major:minor` field is the
filesystem's `st_dev`, not a unique volume identifier. The source field is
filesystem-specific and may be `none`. [`statx`](https://man7.org/linux/man-pages/man2/statx.2.html)
can report the mount ID (Linux 5.8+) and a non-reused-while-running unique
mount ID (Linux 6.8+), but neither is a persistent identity across restarts or
remounts. Mount namespaces can also give Plattermount a different mount view
from the user's host session
([`mount_namespaces(7)`](https://man7.org/linux/man-pages/man7/mount_namespaces.7.html)).

Decision: use mountpoint presence only. When a root is added or relinked while
mounted, Plattermount records that a mount is expected there and checks
`os.path.ismount` during scans. A mount at that path is treated as present even
if it is a different volume; the app does not claim to recognize drive
identity. Legacy roots with unknown mount state are not classified as
disconnected unless relinked while mounted. A missing expected mount never
changes scan reconciliation. This does not detect a drive mounted at a
different path; use Relink for that recovery.

Root removal is also explicit: after confirmation the root is excluded from
active scanning and its file rows are marked unavailable, but indexed data and
metadata are retained. The removed root remains available to restore or
relink, and media files are never touched.

Done when disconnect/reconnect, partial and cancelled scans, mount changes,
and mistaken matches can be exercised without data loss. Requires milestone 0.

### 2. Accurate titles and metadata

- Replace title-derived TV grouping with stable media identities. Support
  distinct same-named shows, multiple files/versions, and explicit correction
  or regrouping; preserve existing file IDs and metadata during migration.
- Improve manual search, confirmation, changing and clearing a match; retain
  cached information through offline and artwork-download failures.
- Add cache lifecycle/retry behavior and richer details only where useful;
  do not overwrite user choices on rescans.

Done when duplicate titles remain separate and existing users retain their
matches through migration and rescan. Identity and ambiguous legacy matches
need an explicit migration policy before implementation. Requires milestones
0 and 1's scan invariants.

### 3. Comfortable browsing

- Improve title and episode details, sorting and filtering, artwork fallback,
  empty/error states, keyboard navigation, and accessibility.
- Keep interactions responsive for larger libraries; measure with a
  representative library before choosing pagination or caching mechanisms.
- Present file availability and alternate versions clearly, including when a
  show spans drives.

Done when a user can find and play available media, understand why an item is
unavailable, and navigate core flows without a mouse. Requires stable title
identity from milestone 2.

### 4. Watch state and playback improvements

- Add explicit watched/unwatched state and a continue-watching view, stored
  locally and independent of file availability.
- Remember the last-watched item per title: the episode or movie part where
  the user stopped, shown in the continue-watching view, with "play next
  unwatched" as the fallback when no position is known.
- Investigate resume/progress integration per player before committing to it:
  the current detached player launch does not report playback position.
  Resuming at the saved position (not just at the right episode) needs this.
  Specify supported players, observation, failures, privacy, and fallback
  behavior before implementation; manual watched state must not depend on it.
- Consider player selection per file and playback diagnostics if needed.

Done when watch state survives restarts, rescans, disconnects, and identity
migrations; any resume behavior is verified against each supported player.
Requires stable identity from milestone 2.

### 5. Packaging and operational polish

- Document supported Linux environments and system dependencies; validate
  installation, upgrades, uninstallation, and first-run experience.
- Evaluate a distribution format and desktop integration based on actual
  packaging constraints; retain offline operation and user-owned data.
- Improve diagnostics and recovery without collecting telemetry by default.

Done when a documented clean installation and upgrade preserve the user's
library and launch successfully. Can start after milestone 0; final release
validation follows the relevant feature milestones.

### 6. Recommendations

- Suggest the next unwatched episode of shows in progress and the next part
  of a movie series/collection (using cached TMDb collection data where
  available, otherwise sequel ordering from the library).
- When no next part exists in the library, suggest similar shows and movies.
  Prefer local signals (genres, cached TMDb similar/recommended lists) so
  suggestions work offline from cache; clearly mark titles not in the library
  and never fetch or acquire them.
- Keep suggestions explainable, dismissible, and computed off the GTK thread.

Done when next-episode/next-part suggestions follow watch state across
restarts and rescans, and similar-title suggestions degrade gracefully
without a network. Requires milestone 4 (watch state) and milestone 2
(stable identity and cached metadata); similar-title suggestions also depend
on the metadata cache lifecycle from milestone 2.

### 7. Download import and organization

- Let the user hand the app a downloaded file or folder (for example from a
  torrent client). The app does not download, seed, or manage torrents; it
  only processes finished files the user selects.
- Detect and unpack supported archives, identify media files and ignore
  samples/junk, parse titles/seasons/episodes, and propose the destination
  category and folder in a library root (movies, TV, season folders).
- Show a preview and require confirmation before moving, copying, or
  extracting; then register the result in the library and offer a match
  through the existing metadata workflow.
- Rely on installed system tools for extraction; report missing tools. Run
  long work off the GTK thread with progress, cancellation, and clear errors.

Done when an imported download appears in the correct place in the library,
can be opened with the configured player, and failure or cancellation leaves
the user's original files and the library intact. Requires milestones 1
(safe roots, scan invariants, parser layouts and correction workflow) and 2
(identity), since placement must reuse them.

This milestone is the first to write to media storage, which departs from the
read-only rule below; see the decisions section.

## Decisions before committing future scope

Resolved for milestone 1: mountpoint presence (not device identity) is the
supported disconnect signal for roots observed mounted at add/relink time.
Root removal retains records as unavailable and requires confirmation.

- How should ambiguous legacy TV groups and metadata matches be split or
  preserved during the identity migration?
- Is automatic playback progress/resume worth player-specific integration, and
  which players and failure semantics should it support?
- Download import: may it write to library roots? Should it copy, move, or
  leave the original (a seeding torrent must not break), which archive
  formats and extraction tools are supported, and should unpacked archives be
  cleaned up only on explicit confirmation? Any exception to read-only media
  must be explicit and limited to user-confirmed import.
- Recommendations: which sources (cached TMDb only, local genre data) are
  acceptable, and are they computed from watch history stored only locally?
- Which packaging format and accessibility/performance targets are appropriate
  for the intended distribution?

Until decided, preserve data, expose uncertainty, and avoid silently selecting
an irreversible policy. Torrent downloading or management, streaming, transcoding, media servers, account sync,
and automatic drive mounting are outside this roadmap's committed scope.

## Guidance for future implementers

Read this roadmap, [BASE_PLAN.md](BASE_PLAN.md), and the current code before
starting. Pick one bounded milestone slice, record any new decision where
future contributors can find it, and identify its dependencies and data
migration implications. Keep interfaces and tests aligned with the actual
code, not an imagined future design. If implementation reveals a conflict
with the product direction or needs a decision above, stop and resolve it
rather than silently changing the plan.
