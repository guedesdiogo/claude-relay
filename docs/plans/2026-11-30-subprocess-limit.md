# A limit in a `claude` a session started is not Claude Desktop's (2.3.6)

Problem, seen on 2026-11-30: `claude` (`claude-relay run`) refused to start on the Mac and on
`diogo-dev`, saying all four accounts had hit their weekly limit. `usebyia`, the account Claude
Desktop was signed in to, was marked until Thu 03 Dec 17:00, but it had credit.

What the state, `watch.log` and the transcripts showed:

| Time (2026-11-29) | What happened |
| ----------------- | ------------- |
| 00:50 | `watch` marks `genesis` until Thu 03 Dec 17:00 (a real limit, in a Code-tab session). |
| 15:16–15:18 | Claude Desktop is signed in to `usebyia`; `watch` moves the sessions and restarts the helpers on `diogo-dev`. |
| 18:21:45 | Code-tab session `544e5a92` on `diogo-dev` runs `timeout 280 env -u CLAUDECODE claude -p "…"` in its Bash tool. |
| 18:21:56 | That child, transcript `09be35c6`, fails at once: "You've hit your weekly limit · resets Dec 3, 5pm", `resetsAt` 1796328000. |
| 18:22:09 | `watch` marks `usebyia` until Thu 03 Dec 17:00, the same second as the `genesis` mark. |
| 18:22:16–18:22:36 | The parent session, on `usebyia`'s token, goes on making successful turns. |

Why the child's limit is not `usebyia`'s:

- On `diogo-dev`, Claude Desktop's helper processes have `CLAUDE_CODE_OAUTH_TOKEN` in their
  environment. The processes they start do not, but they do have `CLAUDE_CODE_ENTRYPOINT=claude-desktop`
  (checked in `/proc/<pid>/environ` on 2026-11-30).
- The command puts `claude` after `env`, so the shell does not expand the `claude-relay run` alias:
  the child is plain `claude`, signed in with the host's own login. On 2026-11-29 the `desktop` move
  noted that the plain `claude` on the Mac was signed in to `genesis`.
- The child's reset is exactly `genesis`'s, and the parent kept working on `usebyia` after it.
- The child has no Code-tab card, so `session_account()` fell back to the account Claude Desktop
  was signed in to.

The child's transcript starts with
`{"type": "derived-from", "sessions": [{"type": "claude_code_session", "id": "544e5a92…", "via": "subprocess", …}]}`.
In the `derived-from` lines of the transcripts on the Mac and `diogo-dev`, `via` is `launch` 773
times (sessions Claude Desktop started) and `subprocess` 14 times, all on `diogo-dev`. Subagent
transcripts do not start with this line.

## Plan

1. `started_by_subprocess(path)` reads the transcript's first line, at most 64 KB, and is true when
   it is a `derived-from` line with `"via": "subprocess"`. The 400 KB tail that `scan_transcripts()`
   reads does not reach the first line of a large transcript (the child's was 452 KB).
2. `scan_transcripts()` reports no limit events for such a transcript and never lists it as
   `stopped`. So no mark, no `pending` entry, and a `pending` entry 2.3.5 left for one is dropped on
   the next pass. Its writes still count for `latest_write`: the parent session waits on it.
3. The scan runs on the SSH hosts from the script `watch` pipes over, so the hosts need no update.
4. README (`watch`), CHANGELOG, and version 2.3.6.

## Acceptance

- `tests/test_watch.py`: after a pass, a host transcript with a `subprocess` header, padded past
  400 KB, that ends on a limit error makes no mark and no `pending` entry, and its old `pending`
  entry is dropped. A `launch` transcript with a limit error in the same pass still marks the
  account and goes into `pending`.

## Left open

- The wrong `usebyia` mark was cleared on 2026-11-30 with `claude-relay reset usebyia`; `watch`
  carried the clear to `diogo-dev`.
- A `claude -p` that a session starts with plain `claude` (after `env`, `timeout`, or `command`)
  uses the machine's own login. If that account is at its limit, the child keeps failing; this
  change only stops `watch` from blaming Claude Desktop's account for it.
