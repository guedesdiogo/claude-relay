# Rank by the usage of every machine

**State:** approved by the owner on 2026-12-23, as recommended. No version bump: the owner asks for the release.

`claude-relay run` on an SSH host should start on the account that the page and `watch` name on the Mac.

## Problem

`next_accounts` ranks by `state["usage"]`, which only the status line of `claude-relay run` writes, on the machine where it
runs. `watch` syncs the marks (`exhausted`, `cleared`) with every host, but not the usage. So with the same rule:

- the Mac measured `home` at 82% and `lab` at 12%: the page and `watch` say `lab`, and `run` on the host, which measured
  nothing, starts on `home`;
- the host measured `home` at 97%: `run` skips it there, and the Mac still names it.

## Decisions

**1. Which usage wins: the window that resets later; in the same window, the higher percentage.** Usage only goes up until the
window resets, so in the same window the higher value is the later one. Time (`at`) only breaks a tie.

- *Why not the newest `at`:* it is when the status line ran, not when the value was measured. Claude Code runs it again with no
  new reply, for example when the permission mode changes or when the 5-hour window ends. A host that still has a version
  before this one would write this morning's 20% with the time of now, over the 60% the Mac measured since.
- *It also needs no clock and no `at`:* machines whose clocks differ agree, and so do versions before 2.9.0, which kept only the
  account's `updated`.
- *The cost:* when the usage really goes down before the reset (a bigger plan, a reset given by Anthropic), the old value stays
  until the window resets, or until `claude-relay reset NAME`.
- *Checked:* the reset time identifies a window. In recorded limit errors it is always a whole minute, the same one in every error of
  a window, and two windows are never less than an hour apart. The values the status line wrote are whole minutes too.

**2. Usage goes both ways, as the marks do.** `watch` sends the Mac's to each host, and takes the host's from the reply. A second
host gets it on the next pass, 30 seconds later.

- *Why not only from the Mac:* the host would rank by both and the Mac by its own, so they would still name different accounts.
- *What it changes:* the page, `accounts list` and `run` on the Mac also show and skip by what a host measured. Usage measured on
  another machine never stops a session that is already running; only its own status line or a mark does.

**3. `reset` holds on every machine.** It needs two things:

- *A new field, `usage_cleared`* (`{name: epoch}`), written by `reset` and sent with the usage. The later time wins, and what was
  measured up to it is dropped on both sides, as `cleared` does for the marks. `cleared` itself does not serve: `use NAME` and
  `accounts add` write it too, and they keep the usage. `use` would then erase it, and let `run` start on an account at 97%.
- *A status line that repeats writes nothing.* Today, a session left open at 97% undoes the `reset` as soon as Claude Code draws its
  status line again, with no new reply (seen on one machine, with the current version). With the usage synced, that 97% would
  return to every machine. So each `run` remembers the values it last wrote, and writes a window only when it changed.
  *The cost:* on the page, "seen 2 hours ago" is when the value was first seen, not when it was last confirmed. After a `reset`,
  an account in use shows as not measured until its percentage changes.

`accounts remove` stays as it is, for usage as for marks: a machine that still has the account can send them back. If the name
is added again for another login, `reset NAME` forgets the old usage.

**4. An older host takes part, but `reset` is typed on the Mac.** `watch` sends its own script to the host, so the exchange is always
the Mac's version. Only the commands installed there are older:

- *Its status line* before 2.9.0 writes no `at` in a window. The account's `updated` is used instead, and marked as shared, so the page
  still says "seen at least".
- *Its `run`* skips an account at the threshold wherever it was measured. Up to 2.9.0 it still follows the configured order;
  `claude-relay remote install HOST` gives it the new one.
- *Its `reset`* does not write `usage_cleared`, so the Mac's copy comes back within a pass. Today it holds there, because
  nothing sends the usage. A `reset` typed on the Mac reaches that host. But a session left open there still repeats its old
  value, as today, and now that value returns to every machine. The README and the changelog say it: type `reset` on the Mac,
  and update the host. *Why not recognize it:* to `watch` it looks the same as `use` on a host with no usage, and a wrong
  guess would erase what the Mac measured.

## Where they can still differ

- **`active` is per machine, and it comes first in the ranking.** `watch` sets it on every machine when Claude Desktop changes account.
  After that, `use NAME`, or a `run` that moves to another account, changes it only where it happened. This PR does not sync
  it: it is a choice, not a measurement, and `use` on one machine would then move the others.
- `threshold`, the configured order and `follow_desktop` are settings of each machine, and so is having the account's token.
- Between two passes, or while a host cannot be reached, a machine ranks by what it last received.

## Implementation plan

One phase and one PR. The tests of the new behavior fail until step 5; then `python3 -m unittest discover -s tests` passes.

Modify: `bin/claude-relay`, `tests/test_watch.py`, `tests/test_next_account.py`, `README.md`, `CHANGELOG.md`.

**1. Tests first.**

In `tests/test_next_account.py`, a new class `HostTests` uses `ThreeAccounts` with a host, which only this class turns on:
`remotes` in the Mac's configuration, `fake_remote_ssh()`, and in the host's HOME the same three accounts, their tokens and a
state of its own. `week()` takes the machine and the `at`. `run` on the host writes to a log of its own. For each case, in
this order: `watch --once` on the Mac and its notification, `dashboard --json` on the Mac, `run` on the host. The three name
the same account. `work` is `active` on both machines and is the account that stops.

| Measured on the Mac | Measured on the host | Named | Today |
|---|---|---|---|
| `home` 82%, `lab` 12% | – | `lab` | the host starts on `home` |
| – | `home` 82%, `lab` 12% | `lab` | the Mac names `home` |
| `home` 30% | `home` 90% in the same week, `lab` 60% | `lab` | the Mac names `home` |
| `home` 97% | – | `lab`, never measured | the host starts on `home` |
| `home` 60%, `lab` 40% | `home` 20% in the same week, with a later `at` | `lab` | the host starts on `home` |

In `tests/test_watch.py`, beside the tests of the marks:

- `merge_usage`, on plain dicts: the later window wins with a lower percentage; the higher percentage wins with an older `at`;
  the windows are the same when the sides change places and when it runs twice; a window with no `at` takes `updated` and
  `shared`, and `shared` survives a second merge and a reply that already has it; a `used`, `resets_at`, `at`, `updated` or
  `usage_cleared` that is not a number, and a `usage`, an account or a window that is not an object, raise nothing; a state
  with no `usage_cleared` works.
- `reset` on the Mac, on the host, and on the Mac while a pass waits on ssh: after two passes neither machine has the old usage. A
  measurement made after the `reset` reaches both.
- `use` and `accounts add` keep the usage on both machines.
- The status line of one `run`: a repeated value writes nothing, also when only the 5-hour window left the input; a new
  percentage writes that window; the same percentage on another account writes. After a `reset`, a repeated value does not
  come back.
- An older host: windows with no `at` reach the Mac as "shared", and a `reset` on the Mac reaches the host.

**2. The merge.** `merge_usage(st, other)`, after `merge_marks`. Every value goes through `number()`. One that is not a
number, or that should be an object and is not, counts as absent:

1. for each name, the later `usage_cleared` wins;
2. for each name on either side and each of `WINDOWS`, the candidates are the window here and the one there. A candidate has a
   number in `used`; its time is its `at`, else the account's `updated`, else 0. When the name has a `usage_cleared`, a
   candidate whose time is not after it is left out;
3. the one with the greatest `(resets_at or 0, used, time)` stays; on a tie, the one here. It is written with its time as `at`, and
   with `shared: true` when it already had `shared` or its time came from `updated`. With time 0 it has no `at`;
4. `updated` is not merged: it keeps this machine's value. An account left with no window is removed.

It writes new dicts and never changes one in place, because `watch_pass` copies only the first level. `usage_window` gives the
precision "shared" to a window with `shared`, as it does to one with no `at`.

`merge_state(st, other)` calls `merge_marks` and `merge_usage`. It replaces the four calls to `merge_marks`: one in
`internal_sync`, and three in `watch_pass` (the reply of each host, `after`, which is the state behind the notification, and
the last write).

**3. What is sent.** `usage` and `usage_cleared` join `exhausted` and `cleared` in the payload of each host, in `merged` (so
the second call, on a new mark, has them too) and in the reply of `internal_sync`. It is about 200 bytes for each account.
`load_state` gives `usage_cleared` an empty default.

**4. `reset`.** `cmd_reset` also writes the time in `usage_cleared[name]`.

**5. The status line.** The file of the `run` (`runs/<id>.json`) gets `limits`: for each window, the account, the percentage
and the reset time it last wrote. `internal_statusline` leaves out a window equal to that, and does not write the state when
none is left. With no run (`CLAUDE_RELAY_RUN` is empty) it writes every window, as today. The threshold is still checked on
every call.

**6. Documentation.**

- `README.md`: in "The next account", where `run` can still differ; step 2 of `watch`; "SSH servers", which says that `watch`
  syncs only the exhausted accounts; "What it can and cannot know"; the row of `reset`; "How it works", on how the usage is
  merged; "No usage shown for an account"; "An account is skipped although it has usage left". The last one, and the
  changelog, say: "On a host with 2.10.0 or older, `reset` does not hold: type it on the Mac, and update the host with
  `claude-relay remote install HOST`. Until then, a session left open there can bring the old usage back to every machine."
  The version is the last one published when the PR opens.
- `CHANGELOG.md`, under "Unreleased": the line "An SSH host ranks by the usage measured there, and only after `claude-relay
  remote install HOST` updates it" becomes "An SSH host ranks by the usage measured on every machine that `watch` reaches, and
  only after `claude-relay remote install HOST` updates it", with a line on `reset` and older hosts. If 2.10.0 was published
  by then, its section keeps the old line and "Unreleased" gets a new entry.

## Acceptance criteria

- [ ] In each case of the table, `run` on the host starts on the account that `watch` and the page name on the Mac.
- [ ] After a `reset` on the Mac or on an updated host, and after two passes, no machine has the usage measured before it,
  also when a session started since the update, on an updated machine, draws its status line again.
- [ ] `use` and `accounts add` keep the usage.
- [ ] By hand, with the programs of 2.8.0 and 2.9.0 installed on the fake host: after a pass, `run` and `accounts list` work
  there, and a `reset` on the Mac reaches it. The PR shows what was seen.
- [ ] `dashboard --json` has the same fields.

## Risks and rollback

- **An account can be skipped on a machine that never used it,** because another one measured it at the threshold. This is intended;
  `accounts list` shows why, and `reset NAME` lifts it, except on an older host (decision 4).
- **A `reset` can still be undone** by a session left open on an older host, until that host is updated or the session ends;
  and once by a session that was already open when its machine was updated, because its `run` has no `limits` yet.
- **A limit hit right after a `reset`, at the same percentage as before it,** marks the account for `cooldown_minutes` and not
  until the window resets: `handle_failure` reads the reset time from the usage, which the `reset` erased.
- **`reset` compares the clocks of two machines,** as the marks already do. A host whose clock is minutes ahead can keep a
  value measured just before the `reset`, and one that is behind can lose one measured just after it.
- **Not in this PR:** `handle_failure` marks an account until the reset of a window at 99% or more, also when that reset is
  already past. It is so today; a follow-up.
- **Rollback:** install the previous version, on the hosts too. It ignores the new fields. The usage received stays until each window
  resets, or until `reset` on each machine.
