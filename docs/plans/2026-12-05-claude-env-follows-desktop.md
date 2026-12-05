# Every `claude` started from a shell follows Claude Desktop (2.4.0)

Problem, seen on 2026-12-05: some sessions showed "Claude can't use thinking from another
organization". The owner asked that Claude Desktop, the terminal on the Mac and the terminal on
`diogo-dev` always use the same account, and that the account Claude Desktop uses be the terminal's.

What the machines showed (Claude Desktop signed in to `usebyia`):

| Where | Account in use | How |
| ----- | -------------- | --- |
| Claude Desktop sessions on the Mac | `usebyia` | The app passes its token to `claude` directly (Claude → disclaimer → claude, no shell). |
| Claude Desktop sessions on `diogo-dev` | `usebyia` | All 31 helper processes had a `CLAUDE_CODE_OAUTH_TOKEN` different from the host's fixed token. |
| `claude` typed in a terminal (Mac, `diogo-dev`) | Desktop's, if the machine has its token | `alias claude='claude-relay run'`; the Mac had no token for `usebyia`. |
| `claude -p` from a session's Bash tool, `env claude`, scripts on `diogo-dev` | A fixed token from 2026-10-12, none of the four stored ones | `~/.zshenv` sourced `~/.claude-token` in every zsh. |
| The same on the Mac | No login | `claude auth status`: `loggedIn: false`. |

Thinking is tied to the organization that wrote it. The API drops the blocks from another
organization and the request still succeeds. The preserved-thinking docs say reasoning is lost for
good only if the client removes it, so claude-relay must not edit transcripts.

## Plan

1. `claude.env` in claude-relay's folder, written for the account Claude Desktop uses. It exports
   `CLAUDE_RELAY_DESKTOP` and reads that account's token from the machine's own store as the shell
   starts: `security find-generic-password` for the Keychain, `cat` for `tokens/`. No token is copied
   into it or between machines. When Claude Desktop's account is not linked, it unsets the token
   and names the `accounts link` command.
2. It is written by `desktop` on the Mac, by every `watch` pass on the Mac, and on each host by
   `_sync`, from the `desktop` name `watch` already sends. `desktop` now also calls `_sync` on each
   host with that name. Hosts get the script from the Mac, so they need no update.
3. `terminal_status()` runs `$SHELL -c`, the way ssh and the Bash tool start a shell. It runs
   without this process's token and compares the exported token with the stored one, printing
   neither. `desktop` reports the Mac and each host: ok, no token there, `claude.env` not loaded,
   or a later line setting another token. The old note about the `claude` login stays for the
   cases where the shells do not follow.
4. Off with `follow_desktop false`, and nothing at all for users without claude-relay accounts.
5. README (Terminal step 4, Thinking, Settings, Troubleshooting), CHANGELOG, version 2.4.0.

## Acceptance

- `tests/test_desktop.py`:
  - `desktop` writes a `0600` `claude.env` without the token; a shell that loads it exports the
    linked account's token; the output says the shell uses that account.
  - The three notes: not loaded, overridden by a later line, no token.
  - Unlinked account: the shell gets no token.
  - Dry run writes nothing.
  - No `claude.env` and no note without accounts.
- `tests/test_watch.py`:
  - `desktop` writes the host's `claude.env` and reports the host, no token first, then ok, and
    the token never appears in the output or in what ssh received.
  - Each `watch` pass points the Mac's and the host's `claude.env` at the new account after a
    switch.

## Left open

- Shells already open keep the token they started with; new shells and `claude-relay run` follow.
- Bash reads `~/.bashrc` only in interactive shells (and over ssh). A `bash -c` started otherwise
  does not load `claude.env`, and `desktop` says so.
- A switch to another account still drops the session's earlier thinking; that is the API's rule,
  and the README says so.
