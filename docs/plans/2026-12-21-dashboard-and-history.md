# Dashboard, artifact access by destination, and token history

**State:** direction approved by the owner on 2026-12-21. Four slices, one PR each, stacked in this order.
No version bump: the owner asks for the release.

## Problem

With several Claude accounts, Claude Desktop and SSH hosts, four questions have no quick answer:

1. Which account runs each session, and which one would a new terminal use?
2. Which sessions need attention, and did the last move resume them?
3. Which published artifacts does the destination account still have to be given?
4. Where did the measured tokens go, and how complete is that measurement?

The owner wrote a brief for this. It was checked on 2026-12-21 against the code, against the shape and
size of real local data (no content was read out) and against Claude Code's documentation. These
measurements changed it:

| Measured | Consequence |
|---|---|
| `watch` parses every Code-tab card on every pass: 9,000 files and 0.86 GB on the Mac measured, about 6 s of CPU every 30 s. The process averaged 27% of a core. A `stat` of the same files takes 0.02 s | Slice 0 comes first: read only the cards that changed |
| `usage` in state.json is written only by the status line of `claude-relay run`. 689 of the 692 main transcripts of the last 14 days came from Claude Desktop, which has no status line | An account's weekly percentage is usually unknown. The page says so, and never guesses it from tokens |
| All 301 Claude Desktop sessions on an SSH host that were active in the last 14 days have a local copy, in `~/.claude/projects/ssh-*/`. The median copy is up to date | The history reads only the Mac. No new SSH protocol |
| In those copies the subagents are `ssh-*/agent-*.jsonl`, beside the session's own file, 18,504 of them | They count for their parent session (`sessionId` in their lines) and are never sessions |
| `watch.pending` keeps sessions for weeks | Only stops of the last 7 days ask for attention |
| `desktop_choice` reads the account's token | The observers use a version that does not |

## Goals and non-goals

**Goals:** answer the four questions from files that are already on the Mac, with the age and the
certainty of each value; keep every existing command, file and flow working.

**Release condition:** no observer makes a model request, starts `claude`, writes to a session or a card,
schedules a resume, contacts a host, or reads a token or a credentials store.

**Non-goals, with the reason:**

- A read-only `_observe` on the hosts: the local copies already hold those sessions. Sessions started in a
  terminal on a host stay unmeasured, and the report says so.
- A local web server: the static page copies ready commands, as `artifacts.html` already does. It would
  add a listening port with CSRF and Host checks for actions that are one command each.
- Reading other tools' records, such as Prumo's.
- API credits: a separate decision of the owner.
- The cost of a move compared with an uninterrupted turn: it needs a sample the history does not have yet.
- Sending the access records to the hosts: the Mac is where the accounts change.

## Proposed architecture

Everything stays in `bin/claude-relay`, since `own_script()` sends that file to the hosts. Doubling the
file costs about 15 ms per status line or hook, which was measured and is acceptable. `sqlite3` is imported
only by the history's functions: the same file runs on hosts whose Python may not have it.

- **Readers** take paths and the clock as arguments and return bounded data: `read_cards`, `transcript_index`,
  `transcript_evidence`, `live_runs`, `History`.
- **Pure functions** turn them into `dashboard_snapshot`: `account_rows`, `session_rows`, `handoff_rows`,
  `host_rows`, `artifact_rows`, `attention_rows`, `access_state`. No existing decision reads the snapshot.
- **Renderers** use only the snapshot: `--json`, `dashboard.html`, and the redacted export.

New files in claude-relay's folder, all 0600:

| File | Holds | If it is lost |
|---|---|---|
| `cards-index.json` | the fields the dashboard needs from each card, with the file's stamp | rebuilt |
| `dashboard.html` | the page | rebuilt |
| `artifact-access.json` | what the owner recorded for each destination account | **not rebuilt**: it is data |
| `history.sqlite3` | token counts by request for 14 days, and every sign-in `watch` recorded | the counts are rebuilt; sign-ins older than `watch`'s last 20 are not, so their requests become Unassigned |

`cards-index.json` is `{"version": 1, "cards": {<path under the cards folder>: [[mtime_ns, ctime_ns, size],
<card>]}}`. Another version, or a file that cannot be read, is an empty cache. The version goes up when the
kept fields change (slice B adds `subagentsTruncatedFor` and makes it 2): `sessionId`, `cliSessionId`, `title`, `lastActivityAt`, `latestUserFrameAt`, `isArchived`,
`isStarred`, `model`, `effort`, `originCwd`, `cwd`, `sshHost` (from `sshConfig`, never the key's path) and the
links in `publishedArtifacts`.

### Two ids

A card's `sessionId` (`local_…`) is the session, in every account and view. Its `cliSessionId` names the
transcript, and is what `runs/`, resume.json, `watch.pending` and transcript lines hold; it can change during
the life of a session. A row's `id` is the first, and the join to the others goes through the card. A
`claude-relay run` process has no card: its row's `id` is `run_<cliSessionId>`.

### Which transcripts, and which host

| Files under `~/.claude/projects` | What they are |
|---|---|
| `*/<id>.jsonl` | a session; in an `ssh-*` folder, Claude Desktop's copy of a session on a host |
| `*/<id>/subagents/*.jsonl` | subagents of a local session |
| `ssh-*/agent-*.jsonl` | subagents of the session whose copy is in that folder |

The folder's name does not say which host. The host is `sshHost` of the card with that `cliSessionId`; `local`
outside `ssh-*`; null for a copy without a card. A copy is behind its card when its newest line, not its
mtime, is 10 minutes (`COPY_LAG`) or more older than the card's `lastActivityAt`.

### The snapshot

Times are UTC, ISO 8601; the page shows them in local time. Unknown is null, never 0.

| Key | Content | Slice |
|---|---|---|
| `schema_version`, `relay_version`, `generated_at`, `export` | 1; the version; the time; whether it is a redacted copy | A |
| `sources[]` | `name`, `path`, `status` (`ok`, `missing`, `unreadable`), `observed_at` (the file's mtime) | A |
| `accounts[]` | in config's order, then the unlinked accounts that hold a session: `name`, `configured`, `linked`, `is_desktop`, `is_shell`, `is_next_run`, `status`, `reason`, `until`, `windows`, `email`, `sessions` (count by state), `last_active_at` | A |
| `accounts[].windows` | `five_hour` and `seven_day`: `state` (`measured`, `reset`, `never`), `used`, `resets_at`, `observed_at`, `precision` | A |
| `sessions[]` | `id`, `short`, `origin` (`desktop`, `terminal`), `title`, `project` (the folder's name), `host`, `account`, `account_confidence` (`observed`, `inferred`, `unassigned`), `state`, `state_reason`, `last_activity_at`, `evidence_at`, `model`, `effort`, `starred`, `artifacts` (count) | A |
| `sessions_omitted` | `archived`, `older`, `over_cap` | A |
| `handoffs[]` | newest stop first: `session`, `from`, `to`, `stopped_at`, `listed_at`, `reply_at`, `state`, `stale` | A |
| `hosts[]` | `name`, `configured`, `last_contact_at`, `reachable`, `sessions` | A |
| `artifacts[]` | newest first: `url`, `title`, `owner`, `updated_at`, `shared_at`, `sessions`, `open`; in C also `access` (`{account name: state}`) | A, C |
| `artifact_counts` | `total`, `pending` (never marked shared); in C also `by_destination` | A, C |
| `attention[]` | `kind` and what it is about, the most blocking first | A |
| `usage`, `usage_coverage` | null until B, and while there is no history; then the reports below for 1, 7 and 14 days, and `refreshed_at` with the number of transcripts | B |
| `warnings[]` | `code` and `detail`: `source_unreadable`, `watch_stale`, `index_not_saved`; in C `access_unreadable`; in B `history_unavailable` | A, C, B |

**Accounts**
- `is_desktop` is `desktop` in state.json, a name or the id of an account that had none at `watch`'s last pass. It is
  null, not true, when `desktop_at` is older than `DESKTOP_FRESH`.
- A new terminal has two answers. `is_shell`: plain `claude` follows Claude Desktop's account through
  `claude.env`, spent or not, unless `follow_desktop` is off. `is_next_run`: the account `claude-relay run` starts
  on, by the choice it makes. Neither looks for the account's token, and the page says so.
- `status` is `blocked` when `account_block` says so (a mark in force, or a window at or over the threshold),
  `available` when at least one window is measured, else `unknown`.
- `answered_at` is set when only a mark blocks the account and it answered a session anyway: the newest reply of a
  session `observed` on it, more than 10 minutes after the mark and after the last limit error of its sessions.
  A mark for a rejected token never gets it: Claude Desktop answers with its own login.
  The page then says "Marked blocked". The status stays `blocked`, because `run` and `watch` go by the mark, and
  the reply may come from extra usage or from a model with a limit of its own.
- A window whose reset has passed is `reset`, with no percentage. The status line now records `at` for each
  window (`precision: "window"`). Without it the account's `updated` is used (`"shared"`), which is an upper bound:
  it also moves when only the other window was reported.

**Sessions**
- One row per `sessionId`. The newest copy, by `card_version`, gives the fields. When several copies tie and one is
  archived, the session is archived, as in `sync_card`. A copy whose session was deleted in that account
  (`deleted_*`) is ignored.
- A row is a session that is not archived and has `lastActivityAt` in the last 14 days, or that stopped or was
  listed for a resume in the last 7. At most 300: those with a stop first, then the most recent.
- Account: one account holds the newest copy → `observed`. Several do, and the one signed in at `lastActivityAt` is
  among them → that one, `inferred`. Otherwise null, `unassigned`. This is a function of its own:
  `session_account`, which `watch` uses to move accounts, does not change.
- A live `claude-relay run` process gives its session's account, `observed`; without a card it gets a row of its
  own. A run file whose process is gone is ignored.

The state is the first line that applies:

| Evidence | `state` | `state_reason` |
|---|---|---|
| no transcript here, or one with no dated line | `unknown` | `no_transcript` |
| the copy is behind its card | `unknown` | `copy_behind` |
| the last reply is a usage-limit error, and resume.json listed the session after it | `resuming` | `listed` |
| the last reply is a usage-limit error | `blocked` | `limit` |
| `in_turn`, counting its subagents' activity | `running` | `turn` |
| its last turn line ends a turn | `paused` | `ended` |
| anything else: a turn that went silent | `unknown` | `silent` |

**Handoffs.** One per session, by `cliSessionId`, from `watch.pending` and the last resume.json; the same stop
seen on the host and in its local copy is one. A stopped subagent has no session of its own, and its parent
reports its own stop, so it is left out. The state is the first line that applies:

| Evidence | `state` |
|---|---|
| an assistant line that is not an error nor Claude Code's own (`<synthetic>`), later than resume.json's `created` (or than the stop, when it is not listed) | `resumed` |
| in resume.json, created after the stop: this proves only the intent | `scheduled` |
| otherwise | `waiting` |

`stale` is a stop, or a list, older than 7 days.

**Attention:** `watch_stale`; `account_blocked` for Claude Desktop's account, without `answered_at`; `host_unreachable` (no contact in
`DESKTOP_FRESH`); `stopped` (waiting and still blocked); `not_resumed` (scheduled more than 10 minutes ago).
Nothing stale.

### The command and the page

| Command | Does |
|---|---|
| `dashboard` | writes `dashboard.html` and prints its path |
| `dashboard --open` | also opens it, with `open` or `xdg-open` |
| `dashboard --json` | prints the snapshot; writes no page |
| `dashboard --export PATH` | writes a redacted page to PATH. PATH may exist only when its head has the export's `generator` mark |

- **Overview:** what needs attention, with the command for each; the accounts, with their windows and the age of
  each value; the hosts; the sources that failed.
- **Sessions:** search, filters by account, host and state, pins, and 50 rows at a time.
- **Artifacts:** in A, the index with its owner and shared mark. In C, by destination.
- The page only copies commands: `claude-relay watch --once`, `claude-relay service status`,
  `claude-relay desktop --list`, `claude-relay artifacts access …`. It says which command can use tokens.
- The snapshot goes in as JSON with `<`, `>` and `&` escaped, and the script builds the page with `textContent`. A
  content security policy allows only that style and that script, by hash. Pins and filters stay in
  `localStorage`.
- **The export** is built from an allow-list of fields. Account labels stay, since the page is useless without
  them. Projects, hosts and artifacts become `Project 1`, `Host 1`, `Artifact 1`. Titles, links, emails, paths and
  commands are out, and so are session ids, except for the 8-character prefix.

### Artifact access

```json
{"version": 1, "destinations": {"<Claude Desktop account id>": {"https://claude.ai/…": {
  "state": "confirmed", "at": 1797800000.0, "updatedAt": 1797700000000, "owner": "<account id>",
  "history": [["sent", 1797790000.0], ["confirmed", 1797800000.0]]}}}}
```

`at` is an epoch in seconds. `updatedAt` (ms) and `owner` are the artifact's when it was recorded. `history` keeps
the last 20 changes. The key is the account's id, so renaming an account keeps its records and a reused name does
not inherit any. For the same reason, `scan_artifacts` adds `account`, the owner's id, and `sessionId` to each item.
An older item has only the name: its id is the one that name is linked to now.

The state shown is the first line that applies:

| Owner, record and mark | State |
|---|---|
| the destination owns it | `owner` |
| recorded `confirmed`, and neither `updatedAt` nor `owner` changed since | `confirmed` |
| recorded `confirmed` | `recheck` |
| recorded `sent`, also when it was updated since | `sent` |
| recorded `pending` | `pending` |
| no record, and marked by `artifacts shared`, which never said for whom | `legacy` |
| anything else | `pending` |

- `artifacts access LINK... --to ACCOUNT --state sent|confirmed|pending` writes every link or none. It refuses an
  unknown link, a link the destination owns, an unknown account, and one without a Claude Desktop link (with the
  command that links it). `pending` stays recorded, so it wins over a `legacy` mark.
- `artifacts pending --to ACCOUNT [--closed]` prints the links whose state is `pending`, `recheck` or `legacy`,
  grouped by owner, then how many are `sent`. It lists the artifacts of sessions that are not archived and were
  active in the last 14 days; `--closed` adds all the others. It says that artifacts from before `watch`'s history
  are not in the index.
- Both exit 1 with nothing written on an error, and are refused where Claude Desktop's cards folder does not exist:
  the records live on the Mac.
- A file that exists and cannot be read, or has another `version`, stops both commands and is left as it is. The
  dashboard shows a warning and no access state.
- `artifacts`, `artifacts shared` and `artifacts email` keep working as they do.

### Token history

```sql
PRAGMA user_version = 1;
CREATE TABLE meta (key TEXT PRIMARY KEY, value REAL);  -- refreshed_at
CREATE TABLE signins (at REAL PRIMARY KEY, account TEXT NOT NULL);
CREATE TABLE files (path TEXT PRIMARY KEY, inode INTEGER, size INTEGER, mtime INTEGER, offset INTEGER, tail TEXT,
                    without_id INTEGER);
CREATE TABLE requests (
  id TEXT PRIMARY KEY, at REAL NOT NULL, session TEXT NOT NULL, subagent INTEGER NOT NULL, desktop INTEGER NOT NULL,
  host TEXT, project TEXT, model TEXT, input INTEGER, output INTEGER, cache_read INTEGER, cache_write INTEGER,
  activity INTEGER NOT NULL, conflict INTEGER NOT NULL);
CREATE INDEX requests_at ON requests (at);
```

`claude-relay observe refresh` reads the transcripts whose mtime is in the last 14 days, and is the only thing that
does. The dashboard and `observe report` read the database as it is and show its age.

- **Cursor.** `offset` is the end of the last complete line read. `tail` is the SHA-256 of the 256 bytes before it.
  A file with the same inode, size and mtime is skipped. When the inode, the size or the tail does not fit, it is
  read from the start, which changes nothing that was already counted.
  Each file's rows and cursor are one transaction, so an interrupted or a second refresh is harmless.
- **Which lines.** `type: assistant`, with `usage` and a real model (`<synthetic>` is Claude Code's own error
  text). The key is `requestId`, else `message.id`; a line with neither is skipped and counted.
- **Repeats.** Claude Code repeats a request's usage on each block. `model`, `input`, `cache_read` and `cache_write`
  are compared. All equal: one request, with the largest `output`, the earliest time and the union of the
  activities. Any different: `conflict`, out of the totals and counted apart. In more than one session (a fork
  copies its parent's lines), it counts for the session whose id sorts first, whatever the reading order.
- **Activity** is a bit mask from the names of the tools it called. A request counts once, in the first category
  that applies: `test` (Bash or PowerShell whose command runs a test, lint, type-check or build tool), `edit`
  (Edit, Write, NotebookEdit), `agent` (Agent, Task, Workflow), `shell` (Bash or PowerShell), `web` (WebFetch,
  WebSearch), `mcp` (`mcp__*`), `read` (Read, Grep, Glob), `other` (any other tool), `reply` (no tool). The command
  itself is not kept, nor any prompt, reply, path or argument.
- **Account.** Given when the report is read, from `signins`, which each refresh copies from `watch`'s history. Always
  an inference. Unassigned: before the first sign-in; in the 30 minutes (`MOVE_WAIT_CAP`) after a switch, when a
  session may still hold the old token; outside Claude Desktop (`entrypoint` is not `claude-desktop`, or
  `started_by_subprocess`). A switch while `watch` was stopped is recorded late, so requests in that gap go to the
  previous account; the report says it.
- **Pruning.** A refresh ends by deleting the requests older than 14 days, the cursors of files that are gone or
  older than that, and the sign-ins before the one in force 14 days ago.

`observe report [--days N] [--json]`, with N from 1 to 14 and 7 by default:

```json
{"schema_version": 1, "days": 7, "from": "…Z", "to": "…Z", "refreshed_at": "…Z",
 "totals": {"requests": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0},
 "by": {"account": [{"key": "work", "requests": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0}],
        "project": [], "model": [], "host": [], "activity": [], "origin": []},
 "coverage": {"files": 0, "conflicts": 0, "unassigned": 0, "without_id": 0, "partial_sessions": 0,
              "notes": ["…"]}}
```

`origin` is session or subagent. `partial_sessions` are the ones whose card says Claude Desktop did not copy all of
their subagents (`subagentsTruncatedFor`). A null key is Unassigned, or an unknown host. The report never turns
tokens into a share of a subscription. Without a database it says to run `observe refresh`. Without `sqlite3`, or
with a database that cannot be opened, `observe` exits 1 with the reason, and the dashboard works without usage.

## Alternatives considered

- **A disk cache for `watch`.** `watch` is one long process, so memory is enough, and one slow first pass per
  start is fine. The dashboard runs once per call, so it keeps its own on disk.
- **Sampling the cards by date.** Archived cards also hold artifacts, so all are needed.
- **A `watch` that writes the dashboard and the history.** It would put new work in the process that switches
  accounts. Transcripts stay on disk for longer than 14 days, so nothing is lost by collecting on demand.
- **An existing usage tool.** None gives a request to one of several accounts, and this project has no
  dependencies.
- **A matrix of every artifact by every account.** Hundreds of checks, when a destination needs a few dozen.

## Risks and rollback

- **A changed card that `watch` does not notice.** The stamp is mtime, ctime and size; ctime moves on every
  write, rename and copy, and no tool can set it back.
- **Claude Desktop changes a card or transcript format.** The value becomes unknown and a warning says so.
- **An access record is lost.** Written atomically under the lock, never by `watch`, and never by a version that
  does not know it.
- **Rollback:** install the previous version. It ignores the new files and the additive `at`, `account` and `sessionId`
  fields. Keep `artifact-access.json`; the other three can be deleted.

## Acceptance criteria

- [ ] `watch` parses a card only when it changed, and its results are the same.
- [ ] `claude-relay dashboard` answers questions 1 and 2 in one page (slice A), 3 (slice C) and 4 (slice B), with an
  empty HOME too.
- [ ] A session that was moved shows as resumed only after a later reply.
- [ ] The page works offline at 320 to 1440 px, by keyboard, with no sideways scroll.
- [ ] The export has no email, link, title, path, host name or command.
- [ ] With one owner and three destinations, changing one leaves the other two as they were.
- [ ] Reading the same transcripts twice gives the same totals.
- [ ] 100 dashboard refreshes start no `claude`, `ssh` or `security`, and change no operational file.
- [ ] Every test that existed before still passes.

## Implementation plan

Each slice is test first, with the whole suite green at its end.

### Slice 0: `watch` reads only the cards that changed

- `CARD_FIELDS` and `read_cards(root, cache)`: `[(path, card)]`, each card with only those fields. `cache` maps a
  path to `[stamp, card]`, and paths that are gone leave it. A card that cannot be read is not cached.
- `card_versions` and `scan_artifacts` use it, with one cache for the process.
- Tests in `tests/test_watch.py`: an unchanged card is parsed once; a changed one again, also with the same size
  and mtime; a removed one leaves; an unreadable one is tried again.

### Slice A: the dashboard

- Modify `bin/claude-relay`: `internal_statusline` records `at` per window; `desktop_choice` splits into
  `desktop_candidate`, with every check but the token, and the token check; `read_cards` takes what to keep of a card;
  the readers, the snapshot, the page and `dashboard`.
- Modify `README.md` and `CHANGELOG.md`. Create `tests/test_dashboard.py`, on `WatchHome`, with fakes that only log.
- Tests: an empty home; each account status, a window that reset, a shared time; Claude Desktop's account with
  `watch` stopped; the two answers for a terminal; no token asked for; each unreadable file; a moved session, a
  tie, a tie with an archived copy, a tie from before the history; archived, old and deleted sessions; every state
  in the table; a copy behind its card; a live and a dead run; 50 sessions with copies and subagents; malformed
  cards; every handoff state, a second limit after the resume, a stale stop, a stopped subagent; 100 refreshes; a
  title with `</script>`; the policy's hash; the export's allow-list and its refusal to replace another file; an
  unchanged card not parsed by a second process.
- Closes the acceptance criteria on questions 1 and 2, the resumed session, the page, the export and the 100
  refreshes.

### Slice C: artifact access by destination

- Modify `bin/claude-relay`: `artifacts` takes `access` and `pending`, with `--to`, `--state` and `--closed`;
  `scan_artifacts` adds `account` and `sessionId`; `access_state`; the page's Artifacts view picks a destination
  first, groups by owner, and copies one command for the selected rows.
- Modify `README.md` and `CHANGELOG.md`. Create `tests/test_access.py`.
- Tests: every line of the state table; one owner and three destinations; a renamed account and a reused name; an
  older item without an id; each refusal, with nothing written; a corrupt file and another version left as they
  were; the open and the closed lists; `shared` and `email` as before; the page's command.
- Closes the criteria on question 3 and on the three destinations.

### Slice B: token history

- Modify `bin/claude-relay`: `History`, `observe refresh`, `observe report`, and the page's Usage view (24 h, 7 d,
  14 d).
- Modify `README.md` and `CHANGELOG.md`. Create `tests/test_history.py`.
- Tests: repeated blocks; a second refresh; a half-written last line, then complete; an appended, a truncated and a
  replaced file; a conflict; a fork; a subagent in both layouts; a synthetic line and one without ids; each
  Unassigned case; more than 20 sign-ins; the host of a copy with and without a card; each activity; pruning; no
  text of the transcript in the database; `--days` out of range; no database, a broken one and no `sqlite3`.
- Closes the criteria on question 4 and on reading twice.

## Planned verification

- The whole suite after each slice: `python3 -m unittest discover -s tests -v`.
- `ast.parse(source, feature_version=(3, 8))`, and the suite with the system's Python 3.9.
- Fakes for `claude`, `ssh`, `security`, `osascript` and `open` that log their calls: the log stays empty over
  100 refreshes.
- Times and memory on a synthetic home with 9,000 cards and 200 open sessions. Limits: a refresh with nothing
  changed under 2 s and 200 MB; the first one under 30 s.
- Screenshots at 320, 390, 768 and 1440 px, with synthetic data only.
