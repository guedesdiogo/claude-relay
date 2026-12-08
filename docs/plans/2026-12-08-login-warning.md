# Say when Claude Code's own login is not Claude Desktop's account (2.6.3)

Problem, seen on 2026-12-07: Claude Desktop moved to a new account, `plxglobal`. `watch` moved the
sessions, and `claude.env` on the Mac and on `diogo-dev` followed. On `diogo-dev`, though, Claude
Code's own login (`claude /login`, cached as `oauthAccount` in `~/.claude.json`) was still the old
account. Nothing in claude-relay said so. The owner noticed it only because open sessions there
named the old account.

What was checked on `diogo-dev` that day:

- Claude Desktop's sessions there run with Claude Desktop's own token in their environment, not
  with the login.
- `~/.claude.json` still said the old account while those sessions ran on `plxglobal`. So sessions
  that run on a token do not rewrite it, and a warning based on it does not come and go on its own.
- A `claude` that gets no token (not started by `claude-relay run`, and not from a shell that loads
  `claude.env`) uses the login.

claude-relay does not change the login. `~/.claude/.credentials.json` holds a refresh token that
rotates, and every running `claude` on the machine shares the file. Writing it, or `~/.claude.json`,
from outside Claude Code could break those sessions. Only `claude /login` changes it. claude-relay
can say when it differs.

## Plan

1. `_sync` on a host reports its login when the payload asks (`"login": true`): the account id and
   the email from `oauthAccount`, or nothing. It reads the file only; no token passes.
2. `desktop` says, for this machine and for each host it reaches, when the login is another account
   than Claude Desktop's, and how to change it (`claude /login` there). This replaces the old note on
   this machine. The old note was only shown when shells did not follow Claude Desktop, and pointed
   at `claude-relay run`. The new one shows whether or not shells follow, because that is the
   owner's case: shells export the right token and the login is still the old account. Hosts are
   checked in `desktop`'s existing loop, so only with `follow_desktop` on. `watch` covers every
   host on every pass anyway.
3. `watch` checks the Mac and every host it reaches on each pass. It says a difference once in its
   log and as a notification. The note is keyed by machine on the pair (login account, Claude
   Desktop account), so it comes again only when one of the two changes. The key is cleared only
   when that machine's login is Claude Desktop's account. An unreadable `~/.claude.json` or an
   unreachable host leaves the key alone, so a half-written file does not cause a second
   notification. The account is named by its claude-relay name when linked, else by its email. On a
   switch pass, `desktop` inside `watch` prints the same note to the log; only `watch` notifies.
4. README, CHANGELOG, version 2.6.3.

## Acceptance

- `desktop` with this machine's login on another account says so, also when shells already use
  Claude Desktop's account (`test_shells_use_the_desktop_account` changes on purpose).
- `desktop` with a host's login on another account says so for that host.
- No note when the login is Claude Desktop's account, or when there is no login.
- `watch` says a host's difference once: the next pass is quiet, a login fixed there clears it, and
  a new difference later is said again.
- An unreadable `~/.claude.json` keeps the key.
- The existing tests still pass.

## Left out

- Changing the login. Only `claude /login` does that.
- Whether an open session shows the login's account. That was seen once, on `diogo-dev`, and was not
  tested. The note says only which account is signed in.
