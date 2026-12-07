# Shells that are already open follow Claude Desktop too (2.6.0)

Problem, seen on 2026-12-07: Claude Desktop was signed in to a new account, `plxglobal`. `watch`
moved the sessions and rewrote `claude.env` on the Mac and on `diogo-dev`, first as "not linked".
The owner then linked the account and added its token on both machines. The owner asked for every
open terminal to switch to the new account, and for claude-relay to do that by itself from now on.

What the machines showed after the switch:

| What | Follows the switch? | Why |
| ---- | ------------------- | --- |
| Claude Desktop sessions (Mac and `diogo-dev`) | Yes | The app passes its own token. `watch` restarts the helpers on the hosts. |
| `claude` typed in any shell (`alias claude='claude-relay run'`) | Yes | `run` sets the token for its child. A running `run` session moves at the end of its turn. |
| A shell opened after `claude.env` changed | Yes | It loads `claude.env` as it starts (2.4.0). |
| `command claude`, `claude -p`, scripts in a shell that was **already open** | No | The shell keeps the `CLAUDE_CODE_OAUTH_TOKEN` it exported when it started. |

`diogo-dev` had no open terminal at that moment: nothing on a pty. The Mac had three Terminal tabs.
They opened between 18:06 and 18:08. The tokens went in after 18:06, so those shells exported none.

Nothing outside a shell can make it run a command. Writing to its pty only draws on the screen, and
current kernels turn off input injection (TIOCSTI). The shell has to notice the change itself.

## Plan

1. `claude.env` installs a check that runs before each prompt, but only in an interactive zsh
   (`add-zsh-hook precmd`) or bash (`PROMPT_COMMAND`). The check reads the file's first line with
   the `read` builtin and compares it with the first line the shell loaded last time. When the line
   differs, the shell loads the file again. The check starts no process; the token lookup runs only
   on a change. It keeps `$?`, so prompts that show the last exit code are not affected.
2. The first line changes whenever what a shell should get changes:
   - Claude Desktop's account (its name, or its id when it is not linked);
   - whether this machine has that account's token.

   So a switch, an `accounts link` and an `accounts add` reach open shells. They do it within one
   `watch` pass (30 s), at the shell's next prompt.
3. Plain `sh` syntax, so `sh`, `dash`, `bash` and `zsh` all read the file. Loading it twice adds the
   check once. Non-interactive shells (`$SHELL -c`, the Bash tool) do not install it. No dotfile
   changes.
4. README (Terminal step 4, step 6 of "How it works"), CHANGELOG, version 2.6.0.

## Acceptance

- An interactive bash, and zsh where it is installed, that loaded `claude.env` for `work` exports
  `home`'s token at its next prompt after Claude Desktop moves to `home` and `claude.env` is
  rewritten. `CLAUDE_RELAY_DESKTOP` is `home`.
- Loading `claude.env` twice leaves one check in `PROMPT_COMMAND` / `precmd_functions`.
- A shell that loaded `claude.env` before the account had a token on this machine gets the token
  after `accounts add` and the next rewrite.
- `bash -c` that loads `claude.env` installs no check.
- The check keeps `$?`.
- The existing tests still pass.

## Left out

- Shells opened before this version never got the check. They follow once they are opened again.
- A token replaced under the same name does not change the first line, so open shells keep the old
  one until they are opened again. Neither does a change of the account's store (file to Keychain).
- Only the store saying the token is absent (the Keychain's errSecItemNotFound, or no file) counts
  as missing. A locked Keychain does not flip the first line.
- A token exported by hand in an open shell is replaced at the next reload.
- With `follow_desktop false`, `claude.env` is removed and open shells keep their token. New shells
  do not get one.
- A `claude` process that is already running keeps its token. A `claude-relay run` session moves at
  the end of its turn, as before.
