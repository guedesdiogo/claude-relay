# Notice when Claude Desktop opens during a move (2.3.5)

Problem, seen on 2026-11-29: `watch` moved the sessions to a new account and registered the resume
task, but the task did not run until the owner restarted Claude Desktop 17 minutes later. The app's
scheduled-task list was empty in the meantime, including the 4 recurring tasks the move had copied.

What the logs showed (`watch.log` and Claude Desktop's `main.log`):

| Time | What happened |
| ---- | ------------- |
| 15:18:04 | `watch` starts the move and asks Claude Desktop to quit. |
| 15:18:05 | The app quits. |
| 15:18:07 | `desktop` backs up the card folder, then copies 1351 cards and 4 scheduled tasks. |
| 15:18:22 | The app starts again. claude-relay did not open it; the log does not say what did. |
| 15:18:24 | The app's scheduler loads the account's tasks. |
| 15:18:2x–44 | `desktop` restarts the helpers on `diogo-dev` over SSH and lists foreign artifacts. |
| 15:18:45 | `watch` writes `resume.json` and the resume task, then `open -a Claude`, which only brings the running app forward. |
| 15:35:05 | After the owner's restart, the resume task fires. |

In the 6 earlier moves in `watch.log`, the app started in the same second as "Sessions moved", so
this was the first time it came back before claude-relay reopened it. Nothing in `desktop` or
`watch` looks at the app again after the quit, so neither noticed.

## Plan

1. At the end of `cmd_desktop`, after every write (cards, archive index, scheduled tasks, remote
   helpers) and before "Done" and `--reopen`, check `desktop_running()` again. Only when the run
   wrote something (`--dry-run` off) and had confirmed at the start that the app was closed: with
   `--quit`, or through the plain running check (neither `--ignore-running` nor `--dest-root`).
2. If the app is running again: print that Claude Desktop opened while the sessions were being
   copied, so it may not show all of them or their scheduled tasks; say to quit it with Cmd+Q and run
   again; return 1 without reopening. If `pgrep` fails at that point, fail closed in the same way,
   as the first check does.
3. `watch` already treats a non-zero `desktop` as a failed move: it brings the app forward, waits
   `RESTORE_RETRY` (5 min) and tries again, at most `RESTORE_ATTEMPTS` (3) times. The retry waits
   until no session has written for a minute, quits the app, copies again (cards and tasks already
   there are skipped or refreshed) and writes the resume list and task while the app is closed. No
   change in `watch`.
4. README (watch step 4 and the failure note), CHANGELOG, and version 2.3.5.

## Alternatives left out

- **Quit the app again at once.** It may have been opened by the owner, who could be typing in a new
  session. The retry path waits for a minute without writes first.
- **Only warn, and leave the restart to the owner.** That is what happened on 2026-11-29: until a
  restart, the resume task and the copied scheduled tasks do not run.
- **A second check in `watch`, after it writes the resume task.** The gap between the end of
  `desktop` and that write is only local file writes, milliseconds against the 40 s SSH step.

## Acceptance

- `tests/test_watch.py`: the app opens while the helpers restart on the host.
  - First pass: the "opened" message, "trying again in 5 min", no resume task in the new account,
    `restored` still the old account, `retry_at` set.
  - Next pass, with the wait skipped: the app is quit again, the resume task is in the new account,
    `restored` is the new account, and the output says "1 session(s) stopped on the limit. List:".
- `tests/test_desktop.py`: `desktop --quit --reopen` with the app opening during the run returns 1,
  prints the message and does not run `open -a` again; the cards are still copied.
- The full suite passes.

## Left open

- After this failure, `watch` quits the app again about 5 minutes later, once no session has written
  for a minute. It says so in `watch.log`, but sends no notification.
- The few milliseconds between the end of `desktop` and the resume task write stay unchecked.
- What opened the app at 15:18:22 is not known.
