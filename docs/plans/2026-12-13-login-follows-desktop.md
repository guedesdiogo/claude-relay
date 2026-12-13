# Claude Code's own login follows Claude Desktop (2.8.0)

## Problem

On 2026-12-12, Claude Desktop moved from `genesis` to `usebyia`. Afterwards, Claude Code's own login
(`claude /login`) was wrong on both machines:

- On the Mac it was missing: `claude auth status` said `loggedIn: false`. `~/.claude.json` still
  named `usebyia`, so claude-relay gave no note.
- On `diogo-dev` it was `genesis`'s, and expired (`Login: Expired`).

A `claude` that gets no token from claude-relay uses that login. Such a `claude` is one not started
by `claude-relay run` and not from a shell that loads `claude.env`. So it failed, or named the wrong
account. The owner asked claude-relay to switch the login itself, on the Mac and on the hosts, with
the tokens it already keeps.

This reverses the "Left out: changing the login" of 2.6.3 (`2026-12-08-login-warning.md`). How each
of 2.6.3's reasons is answered is under "Why 2.6.3's reasons no longer stop it".

## Goals and non-goals

Goal: on the Mac and on each host that `watch` or `desktop` reaches, a `claude` started with no
token uses Claude Desktop's account. Success: `claude auth status`, run without
`CLAUDE_CODE_OAUTH_TOKEN`, says `loggedIn: true`, and `claude -p` answers on that account.

How: on the Mac, each `watch` pass and each `desktop` run write the token of Claude Desktop's account
into the Mac's credentials store. On each host, `_sync` does the same with the host's own copy of
that token. No token leaves its machine: the SSH payload carries only the account's name and id.

Non-goals:

- Keeping a `/login` of another account while `follow_desktop` is on.
- Revoking a replaced login.
- Windows.
- Any change to `claude.env` or `run`.

## Terms

- **Claude Desktop's account**: the account Claude Desktop is signed in to. It has an id (a uuid)
  and, once linked with `accounts link`, a claude-relay name (`desktop_key`). The account entry keeps
  the link in `desktop_account`.
- **The token**: that account's `claude setup-token` token, which claude-relay keeps
  (`accounts add`).
- **The credentials store**: where Claude Code keeps its login. On macOS it is a Keychain item; on
  other systems it is `<config dir>/.credentials.json`. It is a JSON object. Its `claudeAiOauth` key is
  the claude.ai login. Its other keys, such as `mcpOAuth` (the MCP servers' own logins), are not.
- **`.claude.json`**: Claude Code's config file (`CLAUDE_JSON` in claude-relay). Its `oauthAccount`
  key caches the signed-in account's profile.
- **Token login**: a credentials store whose `claudeAiOauth.accessToken` equals the token.
- **Live login**: a `claudeAiOauth` whose `refreshToken` is a non-empty string, that is, a
  `claude /login` that can still refresh. The expired login on `diogo-dev` had none.
- `follow_desktop`, `claude.env`, `_sync`: as today. `follow_desktop` is the setting under which
  `run` and `claude.env` follow Claude Desktop. `claude.env` is the file shells load to get the token.
  `_sync` is the script `watch` and `desktop` run on each host over SSH.

## What was checked

On real machines, with Claude Code 2.1.312:

- `diogo-dev` (Linux), in a throwaway `CLAUDE_CONFIG_DIR`. With a `.credentials.json` holding only
  `claudeAiOauth` = `{accessToken: <usebyia's token>, scopes: ["user:inference"]}`, and no
  `refreshToken` key, `claude auth status` said `loggedIn: true` and `authMethod: claude.ai`, and
  `claude -p` answered. This held with no `expiresAt`, with `expiresAt: null`, and with `expiresAt`
  300 days ahead (in epoch milliseconds).
- `diogo-dev`, the same with `genesis`'s `oauthAccount` in that folder's `.claude.json`. `claude -p`
  still answered, but `claude auth status` gave `genesis`'s email and organization. In this test,
  Claude Code did not correct `oauthAccount` (a setup-token has no `user:profile` scope to fetch it).
- The Mac, real Keychain, read only. Without `CLAUDE_CODE_OAUTH_TOKEN`, `claude auth status` said
  `loggedIn: false`. `~/.claude/.credentials.json` does not exist, and `~/.claude.json`'s
  `oauthAccount` named `usebyia`.

On the Mac, with a fake `security` first in `PATH`:

- Claude Code reads its login with `security find-generic-password -a <account> -w -s <service>`.
  With `CLAUDE_CONFIG_DIR` set to a folder, the service was `Claude Code-credentials-` followed by the
  first 8 hex digits of `sha256(<folder>)`. The account was the user name.

In Claude Code 2.1.312's code:

- The service is `Claude Code-credentials`, plus that suffix only when `CLAUDE_CONFIG_DIR` is set and
  not empty (the folder normalized to NFC). The account is `$USER`, else the user's name, and
  `claude-code-user` when it does not match `[a-zA-Z0-9._-]+`.
- It writes the item as `add-generic-password -U -a <account> -s <service> -X <hex of the JSON>`.
  The command goes through `security -i` on stdin when it fits in 4032 characters, and as
  `security` arguments otherwise.
- A `refreshToken` of `""` marks a dead login.
- When it refreshes a login, it writes the result back only if the refresh token on disk is still the
  one it refreshed with. A record without a refresh token is not overwritten by a refresh.
- It saves `.claude.json` under a lock directory, `<file>.lock`, made by its lock library
  (proper-lockfile), which counts a lock no one has touched for a while as stale. It applies its
  change to the file as it is on disk at that moment.
- Signing out removes these keys from the credentials store: `claudeAiOauth`, `organizationUuid`,
  `trustedDeviceToken`, `trustedDeviceEnrolledAfterRefusalAtMs`, `enterpriseGateway`, `designOauth`
  and `cloudSessionsOauth`. It keeps the others, such as `mcpOAuth`. These are "the sign-out keys"
  below.

Not checked: claude-relay writing the real Mac Keychain item. That is a step of the acceptance,
before the merge. Also not checked: an interactive `claude` on a token login (only `auth status` and
`-p` were). That is in the owner's acceptance.

## Decisions

By the owner, on 2026-12-13:

1. **A live login of Claude Desktop's account stays.** Why: it has every scope (claude.ai
   connectors, profile), while the token has only inference. Effect: step 2.4 keeps it.
2. **An `oauthAccount` of another account is removed from `.claude.json`.** Why: otherwise
   `claude auth status` and `/status` keep naming the old account. That stale name is how the owner
   noticed the problem on 2026-12-07. Effect: step 2.6.
3. **Above 4032 characters, the Keychain item is written as `security` arguments, as Claude Code
   does.** Why: Claude Code already does this for the same item whenever it refreshes a login that
   large, so claude-relay adds no new exposure, and the switch always works. Effect: step 2.5. The
   exposure: for a moment, other users of the Mac can see the item, token included, in `ps`.

By this plan:

4. **The switch is under `follow_desktop`, not under a setting of its own.** Why: the owner asked
   for an automatic switch. `follow_desktop` is already the one setting for "follow Claude Desktop".
   A second setting would let the login and the shells point at different accounts.

## Alternatives considered

- **Warn only (2.6.3).** Rejected: the owner asked for the switch. Also, the warning read only
  `oauthAccount`, so it missed the Mac case, where there was no login at all.
- **Only `claude.env` and `run`.** They stay, but they do not reach a `claude` started outside those
  shells, such as one from an app, from cron, or from a script with a clean environment.
- **`CLAUDE_CODE_OAUTH_TOKEN` in `~/.claude/settings.json`'s `env`.** Rejected, for two reasons. The
  token would sit in a settings file that people sync and share. And user settings also apply to
  Claude Desktop's own sessions on that machine (Claude Desktop starts Claude Code with
  `--setting-sources=user,…`), where it would override Claude Desktop's token.
- **`claude auth login`.** It needs a browser sign-in and has no form that runs unattended.
- **`~/.claude/.credentials.json` on the Mac.** Rejected: Claude Code reads the Keychain there. The
  file is only its fallback.
- **Leave `.claude.json` alone, and have the note read the store.** Rejected by decision 2.

## Why 2.6.3's reasons no longer stop it

- "The login's refresh token rotates." claude-relay writes no refresh token. The record it writes has
  none.
- "Every running `claude` shares the store, and a write from outside could break those sessions."
  Partly still true:
  - A session on the old login picks up the token at its next 401 or refresh (see Risk).
  - A refresh by such a session does not overwrite a record without a refresh token (as checked
    above).
  - A write by such a session can race claude-relay's. For the file, claude-relay re-reads it just
    before replacing it. For `.claude.json`, claude-relay holds Claude Code's own lock. The Keychain
    has neither, and the next pass writes again (see Risk).

`claude.env` and `run` stay. They switch a running terminal session at its next turn, and an
environment token wins over the stored login without writing any shared file.

## Implementation plan

Files:

| File | Change |
|---|---|
| `bin/claude-relay` | The store helpers, `sync_cli_login`, the three call sites, the notes, `__version__` (line 50) |
| `tests/test_desktop.py` | `CLAUDE_RELAY_LOGIN_STORE=file` in `FakeHome.env`; a fake `security` helper; the tests for `desktop` and `_sync` |
| `tests/test_watch.py` | The tests for `watch` |
| `tests/test_relay.py` | `CLAUDE_RELAY_LOGIN_STORE=file` in `Env`'s environment |
| `README.md`, `CHANGELOG.md`, `package.json` | Docs and version 2.8.0. There is no `package-lock.json` |

Phases: 1, the file store and `sync_cli_login`, with tests. 2, the Keychain store, with a fake
`security`. 3, the call sites and the notes. 4, docs and version.

1. **Where Claude Code keeps its login.** These are module constants, next to `CLAUDE_JSON`, and
   come from claude-relay's own environment.
   - `CLAUDE_DIR` is `CLAUDE_CONFIG_DIR` when set and not empty, else `~/.claude`.
   - The file store is `CLAUDE_DIR/.credentials.json`.
   - The Keychain service and account are as in "What was checked", with `$USER`, else
     `pwd.getpwuid(os.getuid()).pw_name`.
   - The store is the Keychain on macOS when `security` is on `PATH`, else the file.
     `CLAUDE_RELAY_LOGIN_STORE` (`keychain` or `file`) overrides that choice. Every test harness sets
     it to `file`, so no test reaches the real Keychain. Only the Keychain tests set `keychain`, with a
     fake `security` first in `PATH`.
   - `watch` under launchd gets `CLAUDE_CONFIG_DIR` from the plist (since 2.6.4). `_sync` gets it only
     if the host's shell sets it for non-interactive SSH (`~/.zshenv`). This is the same limit as for
     `CLAUDE_JSON`, and the README says so.

2. **`sync_cli_login(cfg, name, account)`.** `name` is the claude-relay name of Claude Desktop's
   account, and `account` is its id (`None` when unknown). It returns one of the results below, or
   `None` when it does not apply. It never raises: an exception becomes `failed`, with one line on
   stderr, as `write_claude_env` does. Every `security` call has a 10-second timeout.
   1. **When it applies.** It returns `None` unless `follows_desktop(cfg)` and `find_account(cfg,
      name)` finds the account.
   2. **The token.** With `store = acc.get("store", "file")`: if `token_missing(name, store)`, the
      result is `no-token`. If `token_get(name, store)` still returns nothing (for example, a locked
      Keychain), the result is `unreadable`.
   3. **Reading the store,** under `Locked()` (claude-relay's lock, so that `watch`, `desktop` and
      `_sync` on one machine never interleave). The Keychain read is `security find-generic-password
      -a <account> -w -s <service>`. Its output is the JSON, or the JSON in hex, which is decoded. A
      missing store is an empty object: exit 44 from `security`, or no file. A store that cannot be
      read, or that is not a JSON object, gives `unreadable`, and nothing is written.
   4. **Keep or replace.**
      - A token login: nothing to write. Go to 2.6.
      - A live login: `read_cli_account()` reads `oauthAccount`. If it names `account`, the result is
        `ok`. If it names another account, the login is replaced. If `account` is `None`, or
        `oauthAccount` cannot be read or lacks the account or organization id, the login is left alone
        and the result is `unsure`.
      - Anything else is replaced: no `claudeAiOauth`, no access token, no live refresh token (an
        expired login), or another account's token login.
   5. **Replacing.** The new store is the old one without the sign-out keys, plus `claudeAiOauth` =
      `{"accessToken": <token>, "scopes": ["user:inference"]}`. It has no `expiresAt` and no
      `refreshToken`.
      - **File.** Create `CLAUDE_DIR` if missing (mode 0700). Re-read the file. If it changed since
        step 2.3, write nothing: the result is `busy`. Otherwise write a temporary file in the same
        folder, created with `os.open(..., O_CREAT | O_EXCL, 0o600)` before any byte is written, then
        `os.replace` it.
      - **Keychain.** Run `add-generic-password -U -a "<account>" -s "<service>" -X "<hex of the
        compact JSON>"` through `security -i` on stdin when the command is at most 4032 characters.
        Otherwise pass it as `security` arguments (decision 3). A non-zero exit, or "error" on
        stderr, gives `failed`.
      - **Read back.** Re-read the store. Unless it is a token login, the result is `failed`.
        Otherwise it is `written`.
   6. **`oauthAccount`.** On a token login, written now or before, and with `account` known: if
      `read_cli_account()` names another account, remove `oauthAccount` from `CLAUDE_JSON`, as
      follows.
      - Take Claude Code's lock with `os.mkdir(<CLAUDE_JSON>.lock)`. If the lock exists, leave the
        file for the next call. claude-relay never removes a lock it did not make: Claude Code's lock
        library clears a stale one.
      - In a `try/finally` that removes the lock, load the file. If it is not a JSON object, leave it.
        Drop `oauthAccount`, then write a temporary file with the original file's mode, and
        `os.replace` it.
      - This step does not change the result.
   7. **The results.**
      - `written`: the login is the token now.
      - `ok`: it already was the token, or it is a live login of Claude Desktop's account.
      - `unsure`: a live login of an account that cannot be told. It is left alone.
      - `no-token`: this machine has no token for the account.
      - `unreadable`: the token or the store could not be read.
      - `busy`: the file changed while it was being read. The next call tries again.
      - `failed`: the write failed, or the read-back did not show the token.

3. **The call sites.** Each one switches the login first, and then reads the login for the note.
   - **`watch_pass`.** Before the login block (about line 2422), when `account` is set:
     `results_login["local"] = sync_cli_login(cfg, desktop_key(cfg, account), account)`. The host
     payload (about line 2395) gains `"desktop_account": account`, next to `"desktop"`.
   - **`internal_sync`.** Right after `write_claude_env`, when `p.get("desktop")`: `out["cli_login"] =
     sync_cli_login(cfg, p["desktop"], p.get("desktop_account"))`. It runs before `out["login"] =
     cli_login()`. The host needs the account entry and its token, not its own link.
   - **`cmd_desktop`.** Inside `if follows_desktop(cfg) and not args.dry_run:`, after
     `write_claude_env`: the local result. The host payload gains `"desktop_account": acct`, and the
     host's result is `reply.get("cli_login")`. `--dry-run` switches nothing.

   On the Mac, each `watch` pass makes one Keychain read (a `security` call). It writes only when the
   login is not right, and it never logs the token.

4. **What claude-relay says.** For each machine, by result:
   - `written`: `desktop` says, in green, "Claude Code's own login on X now uses NAME." `watch` logs
     every write and notifies once per (machine, NAME).
   - `no-token`: "Claude Code's own login on X is not NAME's: this machine has no token for NAME.
     Run `claude-relay accounts add NAME` there."
   - `unreadable` and `failed`: "Could not switch Claude Code's own login on X to NAME (could not
     read/write its credentials). Run `claude /login` there and sign in to NAME."
   - `busy`: `desktop` says that `watch` switches it on its next pass. `watch` says nothing.
   - `ok` and `unsure`: nothing.
   - `None` (`follow_desktop` off, or Claude Desktop's account not linked): the 2.6.3 note, read from
     `oauthAccount`, unchanged.

   `watch` keeps its once-per-machine memory (`w["login"]`), keyed by the pair `[result, NAME]`. A
   problem result is said again only when that pair changes. A `written` key stays until a problem
   result or another NAME replaces it, so repeated writes notify once. In the 2.6.3 path, the key
   stays `[login account, Desktop account]`, and that note's text does not change. `login_note`'s
   docstring, which says claude-relay never changes the login, is updated.

5. **Docs and version.**
   - README:
     - "4. Every `claude` on the account Claude Desktop uses": the sentence on the login.
     - "Automatic switching: watch": the paragraph that ends "claude-relay does not change the
       login", and the "What you still do" table.
     - "Settings": the `follow_desktop` row.
     - "Security": a bullet on writing the token into Claude Code's credentials store, and on
       decision 3.
     - "Troubleshooting": the login entry is rewritten for the new notes. It also says that a
       replaced `/login` is not restored, and that `follow_desktop false` keeps a `/login` of another
       account.
   - CHANGELOG 2.8.0, with an upgrade note: the first pass replaces each machine's login, unless it is
     a live login of Claude Desktop's account.
   - Version 2.8.0 in `package.json` and `__version__`.

## Acceptance

Tests, with the file store unless an item names the Keychain:

- `desktop`, with Claude Desktop's account linked and its token here:
  - `.credentials.json` holds `claudeAiOauth` = `{accessToken: <token>, scopes: ["user:inference"]}`,
    with no `refreshToken` and no `expiresAt`;
  - `mcpOAuth` is kept, the sign-out keys are gone, and the mode is 0600;
  - the output says the login now uses the account;
  - with no `.credentials.json` before, it is created.
- A live login of Claude Desktop's account is kept (`ok`).
- These are replaced: an expired login (`refreshToken` empty or missing), a live login whose
  `oauthAccount` names another account, and another account's token login.
- A live login with no `.claude.json`, with one that is not JSON, or with one without
  `oauthAccount`, is kept (`unsure`).
- On a token login, an `oauthAccount` of another account is removed. One of Claude Desktop's account
  is kept. The other keys in `.claude.json`, and its mode, are kept. With `.claude.json.lock`
  present, `.claude.json` is not written, and the lock is still there afterwards.
- With no token here, the store is not touched, and the note says to run `accounts add`.
- With `follow_desktop` off, the store is not touched, and the 2.6.3 note is given as before.
- A `.credentials.json` that is not JSON is not written (`unreadable`).
- A second run writes nothing: the store's mtime does not change.
- `desktop --dry-run` does not touch the store.
- Keychain, with a fake `security` that keeps the item in a file and logs its arguments:
  - the read is `find-generic-password -a <user> -w -s "Claude Code-credentials"`;
  - the write is `add-generic-password -U` with that account and service, on stdin through `-i`,
    and the token is not in any logged argument;
  - an item whose command exceeds 4032 characters is written as arguments;
  - exit 44 is an empty store, which gets written;
  - any other exit gives `unreadable` and no write;
  - with `CLAUDE_CONFIG_DIR` set, the service carries the suffix.
- `_sync`, with `desktop` and `desktop_account` in the payload, writes the host's store and replies
  `cli_login: written`. The token is in neither the SSH log nor the output.
- `watch`, with this machine's login on another account:
  - a pass writes it, logs it and notifies once, and gives no "login is X" note;
  - the next pass is quiet;
  - a host with no token gets the `accounts add` note once.
- The existing tests still pass, except those that assert the 2.6.3 note while `follow_desktop` is on
  and the token is present. Those change on purpose.

On the owner's machines, before the merge:

- The branch's `_sync`, with `usebyia`, runs on the Mac and on `diogo-dev`. Afterwards, without
  `CLAUDE_CODE_OAUTH_TOKEN`, `claude auth status` says `loggedIn: true` on both, and `claude -p`
  answers.
- The owner opens an interactive `claude` there, without the environment token, as part of the
  owner's Acceptance.

## Risk

- **A running session switches accounts.** A session running on the old login picks up the token at
  its next 401 or refresh. The rest of that conversation runs on Claude Desktop's account and
  organization: its next prompts, with the conversation so far, go to that organization, and its
  earlier thinking is not reused. This is the same effect as continuing a session in another account.
- **Hand-made logins are undone.** While `follow_desktop` is on, a `claude /login` of another
  account, or a `claude /logout`, is undone at the next `watch` pass.
- **No validation.** claude-relay does not check the token against the API. A revoked token replaces
  a working login with a dead one. The fix is `claude-relay accounts add NAME` with a new token,
  which the next pass writes.
- **Inference only.** A token login has only inference: the plain `claude` gets no claude.ai
  connectors and no profile. In both cases Claude Code holds the token with no `subscriptionType`, as
  in shells that load `claude.env`. An interactive `claude` on it was not tried (see Acceptance).
- **Racing writes.** A `claude` that read the Keychain item before claude-relay wrote it, and writes
  it after, undoes the switch. The next pass writes it again: `watch` logs each write and notifies
  once. The file has the re-read check (step 2.5) for the opposite order.
- **Hosts lag.** On a host, the switch happens only when `watch` (on the Mac) or `desktop` reaches
  it.
- **Claude Code can change.** Everything here rests on Claude Code 2.1.312. A store that is not a
  JSON object is left alone (`unreadable`), and the read-back catches a write that Claude Code would
  not see.

## Undo

- `claude-relay config follow_desktop false` stops it. This also stops `run` and `claude.env` from
  following Claude Desktop, because they share the setting.
- Then run `claude /login` on each machine.
- Or go back to 2.7.1.
- A replaced `/login` is not restored.

## Left out

- **Revoking.** Signing out revokes a login's refresh token. claude-relay does not call the API.
- **Other Claude Code variants:** `CLAUDE_SECURESTORAGE_CONFIG_DIR`, the staging and custom OAuth
  variants (`OAUTH_FILE_SUFFIX`), and Windows.
- **The plaintext fallback on macOS.** Claude Code uses `~/.claude/.credentials.json` there only when
  it cannot write the Keychain. That file does not exist on the owner's Mac.
- **Restoring an earlier `/login`** when `follow_desktop` is turned off.
- **Sharing code with claude-relay's own Keychain helpers** (`token_set`, `token_get`). The new
  calls have timeouts, and those helpers do not change in this work.
