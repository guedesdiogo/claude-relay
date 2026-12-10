# `watch` moves the sessions when every turn has ended (2.7.0)

Problem: after a Claude Desktop account switch, `watch` moves the sessions only once no Desktop
session on the Mac or on a host has written for `QUIET_SECONDS` (60 s). With several sessions working
in parallel, that silence does not come. On 2026-12-09, `watch.log` said "waiting until no session has
written for 60 s" from 13:39 to 13:45, and the owner moved the sessions with a hand-written script.
`~/.config/claude-relay/` holds 11 such `move-*` scripts since 2026-10-28. Each waits for chosen
sessions to end their turn and then runs `watch_pass` with `QUIET_SECONDS = 0`.

## What holds the wait (measured 2026-12-10)

The transcripts in `~/.claude/projects` were replayed against `watch.log`: for each pass that logged
"waiting", the newest Claude Desktop entry before it. diogo-dev has not answered SSH since 2026-12-09,
so its sessions were read from Claude Desktop's local copies (`ssh-*/`) only.

- All 13 waits since 2026-11-15 were held by real turns: 1 to 5 sessions writing user, assistant,
  tool-result and `api-request` lines. One 2026-11-18 pass was held by a host session's synced
  copy, also a real turn.
- No wait was held by Claude Desktop rewriting the `ssh-*/agent-*.jsonl` copies. 2.3.7 already
  counts a file only as far as its newest entry is recent. The docstrings of `move-2026-12-05.py`
  and `move-2026-12-09.py` repeat that older cause; they are copies of `move-2026-12-02.py`.
- On 2026-12-09, five local sessions wrote at every pass. The newest write was 0 to 13 s old,
  except at the last pass (56 s).
- The silence rule is also unsafe. The longest gap on 2026-12-09, 57.2 s (13:44:25 to 13:45:23),
  was inside a running turn: session `a2c64761` waited 84 s on an advisor call and wrote nothing.
  A long Bash command, a subagent or a permission prompt leave the same silence. Three more seconds
  and the 60 s rule would have quit Claude Desktop in the middle of that reply.

## How a turn ends in a transcript

Claude Code 2.1.3xx, read from the same transcripts:

- A turn writes `api-request` lines and `assistant` lines with `stop_reason: tool_use` while it
  runs. Long tool calls write nothing until they return.
- It ends with an `assistant` line whose `stop_reason` is `end_turn` (or another final reason), or
  an API error (`isApiErrorMessage`, as a usage limit). Then Stop hooks run and Claude Code writes
  `system` / `stop_hook_summary`. In 9,779 of those lines `preventedContinuation` is always false.
- A turn the user stops ends with a user line `[Request interrupted by user…]`.
- After the end, `user` lines can arrive without starting a turn, such as a system reminder that the
  working directory changed. A turn that starts writes `api-request` first.
- 649 times an `assistant` line followed `stop_hook_summary` without a new prompt, 0.7 to 21.1 s
  later (median 1.6 s).
- A subagent writes `<session>/subagents/agent-*.jsonl`. `watch` does not read those files, and the
  session's own transcript stays silent while the subagent runs.

## Plan

1. `scan_transcripts` gets `turns=False`. With `turns=True` it also returns `busy`: the Claude
   Desktop sessions still in a turn. It reads them from every transcript with recent activity, not
   only the ones changed since the last pass, because a silent turn drops out of that list. A
   session counts as busy when:
   - its last turn line is `api-request` or an `assistant` line with no final `stop_reason`, and
     its last activity is under `TURN_IDLE` (15 min) old. That is longer than Bash's 10-minute
     limit. A session silent for longer counts as stopped, for instance a session killed in the
     middle of a turn; or
   - it wrote less than `TURN_SETTLE` (30 s) ago, so a reply that goes on after `stop_hook_summary`
     is not cut.

   Activity is the newest entry, as far as the file's mtime is as recent (as in 2.3.7). It also
   counts the newest write of the session's subagents. Left out: a subagent's own transcript, an
   `agent-*.jsonl` copy, and a `claude` started by a session as a subprocess (its parent's turn
   covers it).
2. `watch_pass` asks for `busy` on the Mac and on each host (payload `turns: true`) only while a move
   is due. Hosts run the piped script, so they need no update, as in 2.3.7. `QUIET_SECONDS` and
   `latest_write` go.
3. The move waits while any session is busy. Each waiting pass logs how many sessions, on which
   machine, and their ids. The first one notifies: "Sessions move when every session has ended its
   turn".
4. The cap: `MOVE_WAIT_CAP` (30 min) after `watch` saw the switch, it moves anyway. Claude Desktop
   asks before quitting while sessions run, so the quit waits `QUIT_WAIT` (15 min) for that answer,
   instead of 30 s. The notification says to answer Quit. If nobody answers, the quit fails as
   before: retry in 5 min, give up after 3 tries. The cap is 30 min because the replay moved on its
   own within 16.5 min in every one of the 13 waits; the hand-written scripts waited up to 30 min.
5. Tests in `tests/test_watch.py`. `reply_entry` gets the real `stop_reason: end_turn`.
6. README (step 4 of `watch`), CHANGELOG, version 2.7.0.

## Acceptance

- A session whose last line is `tool_use` and that has not written for 90 s holds the move. The 60 s
  rule moved.
- Sessions whose turn ended more than 30 s ago do not hold the move, even when one wrote less than
  60 s ago.
- A turn that ended less than 30 s ago holds the move.
- A user line after `stop_hook_summary` does not make the session busy.
- A session stopped on a usage limit does not hold the move.
- A busy session silent for more than 15 min does not hold the move.
- A subagent that wrote recently keeps its parent session busy.
- A session in a turn on a host holds the move.
- After 30 min, the move goes ahead with sessions still busy, logs and notifies it, and waits 15 min
  for Claude Desktop to quit.
- The existing tests still pass.

Replay of the 13 waits with the new rule: it moves on its own in every one, between 0 and 16.5 min
after the switch. In 12 of them, no session went on with a reply within 2 min of that point. The
13th, 2026-12-09, lands at 13:52, after the forced move had already quit the app at 13:48, so the
transcripts after that point do not show what the rule would have done. The 8 moves the 60 s rule
made on its own since 2026-11-15 all came when no session was in a turn.

## Left out

- A session waiting on a permission prompt or an `AskUserQuestion` card is busy. It holds the move
  for up to 15 min of silence, or until the cap.
- A turn that starts after the 30 s settle can still be stopped by the quit. Claude Desktop's own
  dialog asks first.
- Background tasks and background subagents whose session has ended its turn. The 60 s rule did not
  see them either, because their output is not in `*/*.jsonl`.
- `quit_desktop`'s 30 s timeout for a move below the cap.
- The cost of a pass while a move is due: it reads every transcript changed in the last 15 min.
- The `move-*` scripts and their logs in `~/.config/claude-relay/` stay as evidence.
