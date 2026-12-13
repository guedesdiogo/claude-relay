# Claude Code's own login follows Claude Desktop (2.8.0)

Problem, seen on 2026-12-12 after Claude Desktop moved from `genesis` to `usebyia`:

- On the Mac, Claude Code had no login at all (`claude auth status`: `loggedIn: false`), while
  `~/.claude.json` still said `usebyia`, so claude-relay gave no note.
- On `diogo-dev`, the login was `genesis`'s and had expired (`Login: Expired`, no refresh token).

A `claude` that gets no token from claude-relay (not started by `claude-relay run`, not from a shell
that loads `claude.env`) uses that login, so it failed or named the wrong account. The owner asked
that claude-relay switch the login itself, on the Mac and on the hosts, with the tokens it already
keeps.

This reverses 2.6.3's "Left out: changing the login" (`2026-12-08-login-warning.md`). That decision
rested on the login's refresh token, which rotates and is shared by every `claude` on the machine.
What claude-relay writes is a `claude setup-token` token, which has no refresh token, so claude-relay
never writes or rotates one. What still holds from that decision is listed under Risk.

## What was checked

Against Claude Code 2.1.312, on 2026-12-12 and 2026-12-13.

- On `diogo-dev`, in a throwaway `CLAUDE_CONFIG_DIR`: a `.credentials.json` holding only
  `claudeAiOauth` = `{accessToken: <usebyia's setup-token>, expiresAt: <in 300 days>, scopes:
  ["user:inference"]}`, with no `refreshToken` key. `claude auth status` said `loggedIn: true`,
  `authMethod: claude.ai`, and `claude -p` answered.
- The same, with `genesis`'s `oauthAccount` in that folder's `.claude.json`: `claude -p` still
  answered, but `claude auth status` gave `genesis`'s email and organization. Claude Code does not
  correct `oauthAccount` on its own: a setup-token has no `user:profile` scope to fetch it with.
- In Claude Code's code, a `refreshToken` of `""` marks a dead login. claude-relay leaves the key out.
- On macOS the login is the Keychain item with service `Claude Code-credentials`, plus
  `-<first 8 hex digits of sha256(CLAUDE_CONFIG_DIR, NFC)>` when `CLAUDE_CONFIG_DIR` is set and not
  empty, and account `$USER` (`claude-code-user` when that is not `[a-zA-Z0-9._-]+`). The password
  is the JSON. Claude Code writes it hex-encoded (`-X`) through `security -i` when the command fits
  in 4032 characters, else as `security` arguments. The name and the account were checked with a
  fake `security` first in `PATH`.
- A running `claude` that refreshes its login writes the new one back only if the refresh token on
  disk is still the one it refreshed with. A record with no refresh token is never overwritten by
  that refresh.
- Claude Code saves `~/.claude.json` under a lock directory, `<file>.lock`, and applies its change to
  the file as it is on disk at that moment.
- Signing out removes `claudeAiOauth`, `organizationUuid`, `trustedDeviceToken`,
  `trustedDeviceEnrolledAfterRefusalAtMs`, `enterpriseGateway`, `designOauth` and
  `cloudSessionsOauth` from the store, and keeps the rest (`mcpOAuth`).

## Decisions

By the owner, on 2026-12-13:

- A live `claude /login` of Claude Desktop's account stays. It has every scope (claude.ai
  connectors, profile); the token has only inference.
- An `oauthAccount` of another account is removed from `.claude.json`.

## Implementation plan

1. `sync_cli_login(cfg, name)`, with `name` the claude-relay name of Claude Desktop's account. It
   runs only with `follow_desktop` on, with `name` linked to a Claude Desktop account
   (`desktop_account`), and when this machine has `name`'s token.
   1. It reads Claude Code's store: the Keychain on macOS, `<config dir>/.credentials.json`
      elsewhere (`<config dir>` is `CLAUDE_CONFIG_DIR` when set and not empty, else `~/.claude`). A
      store it cannot read (a `security` error other than 44, which is "not found"; a file that is
      not JSON) is left alone.
   2. It keeps the login when the login is already the token, with more than 30 days left to
      `expiresAt`. It also keeps a live `/login` of that account: a refresh token that is not
      empty, a `refreshTokenExpiresAt` that is absent or in the future, no `loginEnded`, and
      `oauthAccount.accountUuid` equal to `desktop_account`.
   3. Otherwise it writes the store without the sign-out keys above, plus `claudeAiOauth` =
      `{accessToken: token, expiresAt: now + 365 days, scopes: ["user:inference"]}`. The file is
      written to a temporary file and moved into place (`os.replace`), mode 0600. The Keychain item
      is written as Claude Code writes it.
   4. When the login is the token (written now or before), it removes `oauthAccount` from
      `.claude.json` if it names another account. It holds Claude Code's lock (`mkdir` of
      `<file>.lock`) while it reads and replaces the file, keeps the file's mode, and when the lock
      is held it tries again on the next call. A `.claude.json` that is not JSON is left alone.
   5. It returns what it did: `written`, `kept`, or why it did nothing.
2. It is called where `claude.env` is written: `desktop` (this machine), `_sync` on each host when
   the payload names Claude Desktop's account, and every `watch` pass (the Mac). A pass that finds
   the login already right reads the store and writes nothing.
3. `desktop` says, for this machine and each host, when it changed the login: "Claude Code's own
   login on X now uses NAME". `_sync` reports the result to the Mac.
4. The login note stays for what claude-relay cannot fix. Its fix now reads: add `NAME`'s token there
   (`claude-relay accounts add NAME`), or run `claude /login` there and sign in to `NAME`.
5. With `follow_desktop` off, claude-relay leaves the login alone.
6. README (Terminal step 4, the `watch` section and table, the troubleshooting entry), CHANGELOG,
   version 2.8.0.

## Acceptance

Tests, against the file store (as on Linux) unless the item says Keychain:

- `desktop` with Claude Desktop's account linked and its token here: `.credentials.json` holds that
  token in `claudeAiOauth`, with `scopes: ["user:inference"]` and no `refreshToken`. `mcpOAuth` is
  kept, the sign-out keys are gone, and the mode is 0600.
- A live `/login` of Claude Desktop's account is kept. An expired login, and a live login of another
  account, are replaced.
- An `oauthAccount` of another account is removed. One of Claude Desktop's account is kept. The
  other keys in `.claude.json` are kept.
- With no token here, or with `follow_desktop` off, the store is not touched. With no token, the
  note says to add it.
- A store that cannot be read is not written.
- With `.claude.json.lock` held, `.claude.json` is not written.
- Keychain, with a fake `security`: the read is `find-generic-password -a $USER -w -s "Claude
  Code-credentials"`. The write goes to `security -i` as `add-generic-password -U -a $USER -s ... -X
  <hex of the JSON>`, with the token on stdin and not in the arguments. With `CLAUDE_CONFIG_DIR`, the
  service name carries the suffix.
- `_sync` with Claude Desktop's account writes the host's store. A `watch` pass writes the Mac's.
- The existing tests still pass.

On the owner's machines, before the merge: the branch's `_sync` runs on the Mac and on `diogo-dev`
with `usebyia`. After it, `claude auth status` (without `CLAUDE_CODE_OAUTH_TOKEN`) says
`loggedIn: true` on both, and `claude -p` answers.

## Risk

- A session running on the old login picks up the new token at its next 401 or refresh. The rest of
  that conversation runs on Claude Desktop's account, and its earlier thinking is not reused (the
  same effect as continuing a session in another account).
- While `follow_desktop` is on, a `claude /login` of another account done by hand is replaced at the
  next `watch` pass.
- A login backed by the token has only inference. The plain `claude` gets no claude.ai connectors
  and no profile, the same as shells that load `claude.env` today.
- A `claude` that read the store before claude-relay wrote it, and writes it back after, undoes the
  change. The next pass writes it again.

## Left out

- Revoking the refresh token of a replaced login. Signing out revokes it; claude-relay does not call
  the API.
- `CLAUDE_SECURESTORAGE_CONFIG_DIR`, the OAuth variants (`OAUTH_FILE_SUFFIX`), and Windows.
- Claude Code's plaintext fallback on macOS, `~/.claude/.credentials.json`, which it uses only when
  it cannot write the Keychain.
- Restoring an earlier `/login` when `follow_desktop` is turned off.
