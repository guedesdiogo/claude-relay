# Claude Code's own login follows Claude Desktop (claude-relay 2.8.0)

## Problem

On 2026-12-12, Claude Desktop moved from the account `genesis` to the account `usebyia`. Afterwards,
Claude Code's own login (`claude /login`) was wrong on the Mac and on `diogo-dev`, an SSH host:

- On the Mac it was missing: `claude auth status` said `loggedIn: false`. Why it was gone is not
  known. `~/.claude.json` still named `usebyia`, so claude-relay gave no note.
- On `diogo-dev` it was `genesis`'s, and expired (`Login: Expired`).

A `claude` that gets no token from claude-relay uses that login. Such a `claude` is one not started
by `claude-relay run` and not from a shell that loads `claude.env`. So it failed, or named the wrong
account. The owner asked claude-relay to switch the login itself, on the Mac and on the hosts, with
the tokens it already keeps.

This reverses the "Left out: changing the login" of claude-relay 2.6.3
(`2026-12-08-login-warning.md`). How each of 2.6.3's reasons is answered is under "Why 2.6.3's
reasons no longer stop it".

## Terms

- **The Mac**: the machine where Claude Desktop and `watch` run. **A host**: an SSH machine added
  with `claude-relay remote add`, such as `diogo-dev`.
- **`watch`**: claude-relay's background loop on the Mac. It makes one pass every 30 s, and each pass
  also runs `_sync` on each host over SSH. **`desktop`**: the command that moves Claude Desktop's
  sessions after a switch. **`run`**: the command that starts `claude` with a claude-relay token.
- **`follow_desktop`**: the setting, on by default, under which `run` and `claude.env` follow Claude
  Desktop. **`claude.env`**: the file shells load to get the token.
- **Claude Desktop's account**: the account Claude Desktop is signed in to. It has an id (a uuid)
  and, once linked with `accounts link`, a claude-relay name, given by `desktop_key`. The account
  entry keeps the link in `desktop_account`. In messages, **NAME** is that name and **X** is the
  machine ("on this machine", "on HOST").
- **The token**: that account's `claude setup-token` token, which claude-relay keeps
  (`accounts add`).
- **The credentials store**: where Claude Code keeps its login. On macOS it is a Keychain item; on
  other systems it is `<config dir>/.credentials.json`. It is a JSON object. Its `claudeAiOauth` key is
  the claude.ai login. Its other keys, such as `mcpOAuth` (the MCP servers' own logins), are not.
- **`.claude.json`**: Claude Code's config file (`CLAUDE_JSON` in claude-relay). Its `oauthAccount`
  key caches the signed-in account's profile.
- **Token login**: a credentials store whose `claudeAiOauth.accessToken` equals the token.
- **Live login**: a `claudeAiOauth` whose `refreshToken` is a non-empty string. claude-relay does not
  test whether that refresh token still works. The expired login on `diogo-dev` had none.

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

## What was checked

On real machines, with Claude Code 2.1.312:

- `diogo-dev` (Linux), in a throwaway `CLAUDE_CONFIG_DIR`. With a `.credentials.json` holding only
  `claudeAiOauth` = `{accessToken: <usebyia's token>, scopes: ["user:inference"]}`, and no
  `refreshToken` key, `claude auth status` said `loggedIn: true` and `authMethod: claude.ai`, and
  `claude -p` answered. This held with no `expiresAt`, with `expiresAt: null`, and with `expiresAt`
  300 days ahead (in epoch milliseconds).
- `diogo-dev`, the same with `genesis`'s `oauthAccount` in that folder's `.claude.json`. `claude -p`
  still answered, but `claude auth status` gave `genesis`'s email and organization. In this test,
  Claude Code did not correct `oauthAccount`.
- The Mac, real Keychain, read only. Without `CLAUDE_CODE_OAUTH_TOKEN`, `claude auth status` said
  `loggedIn: false`. `~/.claude/.credentials.json` does not exist, and `~/.claude.json`'s
  `oauthAccount` named `usebyia`.
- The Mac, `ps`: Claude Desktop starts its Claude Code sessions with
  `--setting-sources=user,project,local`. Also, `ps` shows the arguments of other users' processes.

On the Mac, with a fake `security` first in `PATH`:

- Claude Code reads its login with `security find-generic-password -a <account> -w -s <service>`.
  With `CLAUDE_CONFIG_DIR` set to a folder, the service was `Claude Code-credentials-` followed by the
  first 8 hex digits of `sha256(<folder>)`. The account was the user name.

By reading Claude Code 2.1.312's code (not run):

- **The item.** The service is `Claude Code-credentials`, plus that suffix only when
  `CLAUDE_CONFIG_DIR` is set and not empty. The suffix hashes the variable's text as given,
  normalized to NFC. The account is `$USER`, else the user's name, and `claude-code-user` when that
  does not match `[a-zA-Z0-9._-]+`.
- **The write.** It writes the item as `add-generic-password -U -a <account> -s <service> -X <hex of
  the JSON>`. The command goes through `security -i` on stdin when it fits in 4032 characters, and as
  `security` arguments otherwise. `security` exits 44 when the item does not exist.
- **Dead logins.** A `refreshToken` of `""` marks a dead login.
- **Refreshes.** When it refreshes a login, it writes the result back only if the refresh token on
  disk is still the one it refreshed with. So a refresh does not overwrite a record without a refresh
  token.
- **Environment token and 401.** A `CLAUDE_CODE_OAUTH_TOKEN` in the environment is used over the
  stored login. After a 401, a session adopts the stored login's access token when that token
  differs and has not expired.
- **`.claude.json`.** It saves `.claude.json` under a lock directory, `<file>.lock`, made by its lock
  library (proper-lockfile), which counts a lock no one has touched for a while as stale. It applies
  its change to the file as it is on disk at that moment.
- **Signing out.** Signing out removes these keys from the credentials store: `claudeAiOauth`,
  `organizationUuid`, `trustedDeviceToken`, `trustedDeviceEnrolledAfterRefusalAtMs`,
  `enterpriseGateway`, `designOauth` and `cloudSessionsOauth`. It keeps the others, such as
  `mcpOAuth`. These are "the sign-out keys" below.

Not checked:

- claude-relay writing the real Mac Keychain item. That is a step of the acceptance, before the
  merge.
- An interactive `claude` on a token login (only `auth status` and `-p` were tried).
- What Claude Code does with a token login whose token was revoked (see Risk).

## Decisions

By the owner, on 2026-12-13:

1. **A live login of Claude Desktop's account stays.** Why: it also has the claude.ai connector and
   profile scopes, while the token has only inference. Effect: step 2.4 keeps it.
2. **An `oauthAccount` of another account is removed from `.claude.json`.** Why: otherwise
   `claude auth status` and `/status` keep naming the old account. That stale name is how the owner
   noticed the problem on 2026-12-07. Effect: step 2.6.
3. **Above 4032 characters, the Keychain item is written as `security` arguments, as Claude Code
   does.** Why: Claude Code already does this for the same item whenever it refreshes a login that
   large, and this way the switch always works. Effect: step 2.5. What is exposed: the whole item,
   that is the token and every MCP server's OAuth tokens in `mcpOAuth`. It shows in `ps`, to any user
   of the Mac, while that `security` process runs. This happens each time claude-relay has to write
   an item that large. With `mcpOAuth`, that may be the usual case on the Mac.

By this plan:

4. **The switch is under `follow_desktop`, not under a setting of its own.** Why: the owner asked for
   an automatic switch, and `follow_desktop` is already the one setting for "follow Claude Desktop". A
   second setting would let the login and the shells point at different accounts. Cost:
   `follow_desktop` is on by default, so the first pass after the upgrade switches each machine's
   login. Effect: the check in step 2.1, at each of the three call sites of step 3.

## Alternatives considered

- **Warn only (2.6.3).** Rejected: the owner asked for the switch. Also, the warning read only
  `oauthAccount`, so it missed the Mac case, where there was no login at all.
- **Only `claude.env` and `run`.** They do not reach a `claude` started outside those shells, such
  as one from an app, from cron, or from a script with a clean environment. They stay anyway. They
  switch a running terminal session at its next turn, and an environment token wins over the stored
  login without writing any shared file.
- **A `claude` wrapper first in `PATH`, or `launchctl setenv`.** Rejected: neither reaches cron or
  the hosts' non-interactive commands, and neither changes what `claude auth status` reports.
- **`CLAUDE_CODE_OAUTH_TOKEN` in `~/.claude/settings.json`'s `env`.** Rejected for two reasons:
  - The token would sit in a settings file that is often versioned, or synced between machines.
  - User settings also apply to Claude Desktop's own sessions on that machine (they start with
    `--setting-sources=user,…`), where the token would override Claude Desktop's.
- **`claude auth login`.** It needs a browser sign-in and has no form that runs unattended.
- **`~/.claude/.credentials.json` on the Mac.** Rejected: Claude Code reads the Keychain there. The
  file is only its fallback.
- **Leave `.claude.json` alone, and have the note read the store.** Rejected by decision 2.

## Why 2.6.3's reasons no longer stop it

- "The login's refresh token rotates." The record claude-relay writes has no refresh token.
- "Every running `claude` shares the store, and a write from outside could break those sessions."
  This is partly still true:
  - A session on the old login picks up the token after its next 401 (see Risk).
  - A refresh by such a session does not overwrite a record without a refresh token.
  - A write by such a session can race claude-relay's. For the file, claude-relay re-reads it just
    before replacing it. For `.claude.json`, claude-relay holds Claude Code's own lock. The Keychain
    has neither, and the next pass writes again (see Risk).

## Implementation plan

Files:

| File | Change |
|---|---|
| `bin/claude-relay` | The store helpers, `sync_cli_login`, `switch_report`, the three call sites, a `timeout` for `token_get` and `token_missing`, `__version__` |
| `tests/test_desktop.py` | `CLAUDE_RELAY_LOGIN_STORE=file` in `FakeHome.env`; a fake `security`; the tests for `desktop` and `_sync` |
| `tests/test_watch.py` | The tests for `watch` |
| `tests/test_relay.py` | `CLAUDE_RELAY_LOGIN_STORE=file` in `Env`'s environment; the in-process tests of `sync_cli_login` |
| `README.md`, `CHANGELOG.md`, `package.json` | Docs and version 2.8.0. There is no `package-lock.json` |

Phases. Each one ends with its tests green:

1. `CLAUDE_RELAY_LOGIN_STORE=file` in both harnesses (first, before any code that could reach the
   Keychain). Then the file store, `sync_cli_login`, and the `desktop` call on this machine, with
   their tests.
2. The Keychain store, tested through `desktop` with a fake `security`.
3. `_sync`, `watch`, `switch_report` and the memory of `watch`, with their tests.
4. Docs and version.

Steps:

1. **Where Claude Code keeps its login.** These are module constants, next to `CLAUDE_JSON`, and come
   from claude-relay's own environment.
   - `CLAUDE_DIR` is `CLAUDE_CONFIG_DIR` when set and not empty, else `~/.claude`. The file store is
     `CLAUDE_DIR/.credentials.json`.
   - The Keychain service and account follow "What was checked": the suffix hashes the variable's raw
     text (NFC, UTF-8), not a normalized path. The account is `$USER`, else
     `pwd.getpwuid(os.getuid()).pw_name`, and `claude-code-user` when that does not match.
   - `login_store()` picks the Keychain on macOS when `security` is on `PATH`, else the file.
     `CLAUDE_RELAY_LOGIN_STORE` (`keychain` or `file`) overrides that choice. Like
     `CLAUDE_RELAY_TOKEN_STORE`, it is for tests and is not in the README.
   - Both test harnesses set `CLAUDE_RELAY_LOGIN_STORE=file`. Only the Keychain tests set `keychain`,
     with a fake `security` first in `PATH`. The in-process tests point the module's path constants
     at a temporary folder before calling anything.
   - `watch` under launchd gets `CLAUDE_CONFIG_DIR` from the plist (since 2.6.4). `_sync` gets it only
     if the host's shell sets it for non-interactive SSH (`~/.zshenv`). This is the same limit as for
     `CLAUDE_JSON`. The README says so, and Risk says what a wrong folder does.
   - The line near 912 that also computes the config folder (for the status line) is left as it is.

2. **`sync_cli_login(cfg, name, account)`** returns a pair, `(result, detail)`, or `None`. `name` is
   the claude-relay name of Claude Desktop's account, and `account` is its id (`None` when unknown).
   `detail` is a short reason for `failed`, and never holds output from `security` (which could echo
   the item). The function never raises: an exception becomes `failed`, and its detail is the
   exception's type. Every `security` call it makes, directly or through `token_get` and
   `token_missing`, has a 10-second timeout.
   1. **When it applies.** It returns `None` when `follows_desktop(cfg)` is false. It also returns
      `None` when `name` equals `account`, which happens when Claude Desktop's account is not linked on
      the Mac. A machine with no claude-relay accounts has `follows_desktop` false.
   2. **The token.** If `find_account(cfg, name)` finds nothing, the result is `no-token`. Otherwise,
      with `store = acc.get("store", "file")`:
      - if `token_missing(name, store, timeout=10)` is true, the result is `no-token`;
      - if `token_get(name, store, timeout=10)` returns nothing, the result is `failed` ("could not read
        the token").
      `token_get` and `token_missing` gain an optional `timeout`, `None` by default, so their other
      callers do not change. On a timeout, `token_missing` says "not missing" (as for a locked
      Keychain) and `token_get` returns `None`.
   3. **Reading the store.** A single `with Locked():` covers steps 2.3 to 2.5, the read-back
      included. Nothing inside it calls `update_state`, `update_run`, `save_artifacts` or another
      `Locked()`: the lock is not reentrant. While it is held, other claude-relay processes on the
      machine wait up to about 20 s to update their state.
      - Keychain: `security find-generic-password -a <account> -w -s <service>`. Exit 44 means an empty
        store. Any other exit, or a timeout, gives `failed`. The output, stripped, is JSON when it
        starts with `{`. When it is an even number of hex digits, it is decoded first. Anything else
        gives `failed`.
      - File: if there is no file, the store is empty. A file that cannot be read gives `failed`.
      - A store that is not a JSON object gives `failed`, and nothing is written.
   4. **Keep or replace.**
      - A token login: nothing to write. Go to 2.6 with result `ok`.
      - A live login: read the account from `.claude.json`. The file must load as a JSON object; the
        text fallback of `read_cli_account` is not used. If `oauthAccount.accountUuid` equals
        `account`, the result is `ok`. If it is another account, the login is replaced. If `account` is
        `None`, or the file is missing or not an object, or it has no `oauthAccount.accountUuid`, the
        login is left alone and the result is `ok`.
      - Anything else is replaced: no `claudeAiOauth`, no access token, no live refresh token (an
        expired login), or another account's token login.
   5. **Replacing.** The new store is the old one without the sign-out keys, plus `claudeAiOauth` =
      `{"accessToken": <token>, "scopes": ["user:inference"]}`. It has no `expiresAt` and no
      `refreshToken`.
      - **File.** Create `CLAUDE_DIR` if it is missing (mode 0700). Re-read the file and compare its
        whole content with what step 2.3 read. If it changed, redo steps 2.3 to 2.5 once; if it
        changed again, the result is `failed` ("the file kept changing"). Write it with `replace_file`
        (below), mode 0600.
      - **Keychain.** The command is `add-generic-password -U -a "<account>" -s "<service>" -X "<hex
        of the compact JSON>"`. When the command, with its final newline, is at most 4032 characters,
        it goes to `security -i` on stdin. Otherwise its parts go as `security` arguments (decision
        3). A non-zero exit, a timeout, or "error" in stderr (in any case) gives `failed`, with the
        exit code as the detail.
      - **Read back.** Re-read the store. Unless it is a token login, the result is `failed`.
        Otherwise it is `written`. This only confirms the write: it reads the same item or file, so it
        cannot see a wrong folder or user (see Risk).
      - **`replace_file(path, text, mode)`** is one small helper for both files. It writes a temporary
        file, `.<name>.<pid>.tmp`, in the same folder, created with `os.open(..., O_WRONLY | O_CREAT
        | O_EXCL, mode)` before any byte is written. It removes the temporary file if anything fails,
        and otherwise moves it into place with `os.replace`.
   6. **`oauthAccount`,** after the lock is released, when the result is `written` or a token login
      gave `ok`, and `account` is known. If `.claude.json`, loaded as a JSON object, has an
      `oauthAccount.accountUuid` that is not `account`:
      - Take Claude Code's lock with `os.mkdir(<CLAUDE_JSON>.lock)`. If the lock exists, leave the file
        for the next call. claude-relay never removes a lock it did not make.
      - In a `try/finally` that removes the lock, load the file again. If it is still an object, drop
        `oauthAccount` and write it with `replace_file`, keeping the file's mode.
      - This step does not change the result.
   7. **The results.**
      - `written`: the login is the token now.
      - `ok`: nothing to do. The login already was the token, or it is a live login of Claude
        Desktop's account, or a live login whose account cannot be told, which is left alone.
      - `no-token`: this machine has no token for Claude Desktop's account, or no such account.
      - `failed`: the token or the store could not be read, the write failed, or the read-back did not
        show the token.

3. **The call sites.** Each one switches the login first, and only then reads the login for a note.
   - **`watch_pass`.** Before the login block (the one that starts with `if account:` and fills
     `w["login"]`), when `account` is set:
     `switched = {"local": sync_cli_login(cfg, desktop_key(cfg, account), account)}`. The host payload
     gains `"desktop_account": account`, next to `"desktop"`. Each reached host's result is
     `results[host].get("login_switch")`.
   - **`internal_sync`.** Right after `write_claude_env`, when `p.get("desktop")`: `out["login_switch"]
     = sync_cli_login(cfg, p["desktop"], p.get("desktop_account"))`. It runs before `out["login"] =
     cli_login()`. The host needs the account entry and its token, not its own link.
   - **`cmd_desktop`.** Inside `if follows_desktop(cfg) and not args.dry_run:`, right after
     `write_claude_env`: the local result. The host payload gains `"desktop_account": acct`, and the
     host's result is `reply.get("login_switch")`.
     - The local note, today outside that block, follows the result. With a result, it is the report
       of step 4. With `None` and no `--dry-run`, it is the 2.6.3 note, as today.
     - `--dry-run` switches nothing and gives no login note.
     - With `--account`, the login switches to that account, as `claude.env` does. The next `watch`
       pass switches it to the real one.
     - The `desktop` run inside a `watch` move switches the login too. The pass's own call then gives
       `ok`.

   On the Mac, each `watch` pass makes one Keychain read (a `security` call). It writes only when the
   login is not a token login or a kept live login, and it never logs the token.

4. **What claude-relay says.** `switch_report(cfg, where, pair, name)` gives each text, so that
   `desktop` and `watch` say the same thing:

   | Result | Text | `desktop` | `watch` |
   |---|---|---|---|
   | `written` | "Claude Code's own login on X now uses NAME." | green | log on every write; notify once per `["written", NAME]` |
   | `no-token` | "Claude Code's own login on X is not NAME's: this machine has no token for NAME. Run `claude-relay accounts add NAME` there." | yellow | log and notify once per `["no-token", NAME]` |
   | `failed` | "Could not switch Claude Code's own login on X to NAME (DETAIL). Run `claude /login` there and sign in to NAME." | yellow | log and notify once per `["failed", NAME]` |
   | `ok` | nothing | nothing | nothing |
   | `None` | the 2.6.3 note, from `oauthAccount`, unchanged | as today | as today |

   The memory of `watch`, `w["login"][host]` (`host` is `"local"` for the Mac), after each pass:

   | Result | Memory |
   |---|---|
   | `written` | becomes `["written", NAME]` |
   | `ok` | a `["written", NAME]` entry stays; any other entry is dropped |
   | `no-token`, `failed` | becomes `[result, NAME]` |
   | `None` | the 2.6.3 rule, with the entry `[login account, Desktop account]` |
   | host not reached | unchanged |

   A notification goes out only when the entry changes. So a `written` that repeats every pass is
   logged each time but notified once. An entry left by 2.7.x is replaced by the first result.
   `login_note`'s docstring, which says claude-relay never changes the login, is updated.

5. **Docs and version.**
   - README:
     - "4. Every `claude` on the account Claude Desktop uses": the sentences on the machine's own
       login (near lines 157 and 173).
     - "Automatic switching: watch": the paragraph that ends "claude-relay does not change the
       login", and the "What you still do" table.
     - "SSH servers": the host's login now follows too.
     - "Settings": the `follow_desktop` row.
     - "Security": a bullet on writing the token into Claude Code's credentials store, and decision
       3's exposure, as stated there.
     - "Troubleshooting": the entry "The plain `claude` command uses the wrong account", and the
       login-note entry rewritten for the new texts. It also says that a replaced `/login` is not
       restored, and that `follow_desktop false` keeps a `/login` of another account.
   - CHANGELOG 2.8.0, with an upgrade note: `follow_desktop` is on by default, so the first pass
     replaces each machine's login, unless it is a live login of Claude Desktop's account. It also
     states decision 3's exposure.
   - Version 2.8.0 in `package.json` and `__version__`.

## Acceptance

The fake `security` (in `tests/test_desktop.py`) keeps the item in a file and logs each call's
arguments, one line per call:

- `find-generic-password … -w` prints the file's content as it is, or exits 44 when there is no file.
- `-i` reads stdin, parses the `add-generic-password … -X <hex>` line, and stores the decoded JSON.
  An `add-generic-password` given as arguments does the same.
- A file next to it, holding an exit code, makes every call exit with that code.

In `tests/test_desktop.py`, through `desktop`, with the file store unless an item names the Keychain:

- With Claude Desktop's account linked and its token here:
  - `.credentials.json` holds `claudeAiOauth` = `{accessToken: <token>, scopes: ["user:inference"]}`,
    with no `refreshToken` and no `expiresAt`;
  - `mcpOAuth` is kept, the sign-out keys are gone, and the mode is 0600;
  - the output says the login now uses the account;
  - with no `.credentials.json` before, it is created.
- A live login of Claude Desktop's account is kept.
- These are replaced: an expired login (`refreshToken` empty, or missing), a live login whose
  `oauthAccount` names another account, and another account's token login.
- A live login is kept when `.claude.json` is missing, is not JSON (even with an `oauthAccount` in its
  text), or has no `oauthAccount`.
- On a token login, an `oauthAccount` of another account is removed. One of Claude Desktop's account
  is kept. The other keys in `.claude.json`, and its mode, are kept. With `.claude.json.lock`
  present, `.claude.json` is not written, and the lock is still there afterwards.
- With no token here, the store is not touched and the `accounts add` text is shown.
- With `follow_desktop` off, the store is not touched and the 2.6.3 note is given as before. The same
  holds when Claude Desktop's account is not linked.
- A `.credentials.json` that is not JSON, or whose folder cannot be written, gives the `failed` text
  and is left as it was.
- A second run writes nothing: the store's mtime does not change.
- `desktop --dry-run` does not touch the store and gives no login note.
- With `CLAUDE_CONFIG_DIR` set (with and without a trailing slash), the file store is in that folder.
- Keychain, with the fake `security`:
  - the read is `find-generic-password -a <user> -w -s "Claude Code-credentials"`, and the write is
    `add-generic-password -U` with that account and service, on stdin through `-i`; the token is in no
    logged argument;
  - an item whose command exceeds 4032 characters is written as arguments;
  - exit 44 is an empty store, which gets written; exit 36 gives `failed` and no write;
  - an item printed in hex is decoded;
  - with `CLAUDE_CONFIG_DIR` set, the service carries the suffix of its raw text;
  - with `USER` unset, the account is the user's name; with a `USER` outside `[a-zA-Z0-9._-]+`, it
    is `claude-code-user`.

In `tests/test_relay.py`, in process (the module's paths pointed at a temporary folder):

- A file that changes between the read and the write is read again; if it changes twice, the result
  is `failed`.
- A timeout of `security` gives `failed` (for the token: `token_missing` is false and `token_get`
  returns `None`).
- With `account` `None`, a live login is left alone (`ok`).

In `tests/test_desktop.py`, `_sync` run as the hosts run it:

- With `desktop` and `desktop_account` in the payload, it writes the host's store and replies
  `login_switch: ["written", …]`. The token is in neither the SSH log nor the output.
- Without `desktop_account`, a live login is left alone.
- On a host with other accounts but not NAME, the reply is `no-token`. On a host with
  `follow_desktop` off, or with no accounts, the reply is `None`.

In `tests/test_watch.py`:

- With this machine's login on another account, a pass writes it, logs it and notifies once, gives no
  2.6.3 note, and leaves `w["login"]["local"]` = `["written", NAME]`. The next pass is quiet.
- A host with no token gets the `accounts add` text once. After a token is added there, the next pass
  writes, and the entry becomes `["written", NAME]`.
- An entry from 2.7.x is replaced by the first result.

Existing tests: they still pass, except those that expect the 2.6.3 note while `follow_desktop` is on
and the token is present. Those change on purpose. They are, if they rely on that:
`test_desktop_account_wins_over_cli_login`, `test_login_note_reads_claude_config_dir` and
`test_shells_use_the_desktop_account` in `tests/test_desktop.py`, and
`test_desktop_says_when_a_hosts_login_is_another_account` and
`test_watch_says_once_that_a_hosts_login_is_another_account` in `tests/test_watch.py`.

On the owner's machines, before the merge:

- The branch's `_sync`, with `usebyia` and its id, runs on the Mac and on `diogo-dev`. Afterwards,
  without `CLAUDE_CODE_OAUTH_TOKEN`, `claude auth status` says `loggedIn: true` on both, and
  `claude -p` answers. On `diogo-dev` this runs over plain SSH (`ssh diogo-dev 'env -u
  CLAUDE_CODE_OAUTH_TOKEN ~/.local/bin/claude auth status'`), so it reads the folder Claude Code
  really uses there.
- The owner opens an interactive `claude` there, without the environment token. This step is the
  owner's Acceptance.

## Risk

- **A running session switches accounts.** A session running on the old login picks up the token
  after its next 401. The rest of that conversation runs on Claude Desktop's account and
  organization: its next prompts, with the conversation so far, go to that organization, and its
  earlier thinking is not reused. This is the same effect as continuing a session in another account.
- **Hand-made logins are undone.** While `follow_desktop` is on, a `claude /login` of another
  account, or a `claude /logout`, is undone at the next `watch` pass.
- **No validation.** claude-relay does not check the token against the API. A revoked token replaces
  a working login with a dead one. If Claude Code then clears it, the next pass writes it again: the
  log shows every write, but the notification is sent once. The fix is `claude-relay accounts add
  NAME` with a new token, which the next pass writes.
- **What "live" misses.** A live login whose refresh token was revoked, but whose `oauthAccount`
  names Claude Desktop's account, is kept as `ok`. So is a live login of another account whose
  `oauthAccount` is stale and names Claude Desktop's account. Both are accepted limits; the way out is
  `claude /login` there.
- **Wrong folder or user.** If claude-relay's environment does not have the `CLAUDE_CONFIG_DIR` or
  `USER` that Claude Code sees, claude-relay writes another item or file. The result is `written`,
  but the login Claude Code uses does not change. The owner's acceptance over plain SSH catches it on
  `diogo-dev`.
- **Inference only.** A token login has only the inference scope: a `claude` started without a token
  gets no claude.ai connectors and no profile. `claude auth status` shows no `subscriptionType` (the
  plan) for it. An interactive `claude` on it was not tried (see Acceptance).
- **Racing writes.** A `claude` that read the Keychain item before claude-relay wrote it, and writes
  it after, undoes the switch. The next pass writes it again. For the file, step 2.5's re-read covers
  the opposite order.
- **A stale `.claude.json.lock`.** If a crashed process leaves it and no Claude Code runs to clear it,
  `oauthAccount` keeps the old name. Accepted.
- **Hosts lag.** On a host, the switch happens only when `watch` (on the Mac) or `desktop` reaches
  it.
- **Claude Code can change.** The store's format and the `security` calls are those of Claude Code
  2.1.312. A store that is not a JSON object is left alone (`failed`).

## Undo

- `claude-relay config follow_desktop false` stops the switching. It also stops `run` and
  `claude.env` from following Claude Desktop, because they share the setting.
- Then run `claude /login` on each machine.
- Or go back to 2.7.1.
- A replaced `/login` is not restored.

## Left out

- **Revoking.** Signing out revokes a login's refresh token. claude-relay does not call the API.
- **Other Claude Code variants:** `CLAUDE_SECURESTORAGE_CONFIG_DIR`, the staging and custom OAuth
  variants (`OAUTH_FILE_SUFFIX`), and Windows.
- **The plaintext fallback on macOS.** Claude Code uses `~/.claude/.credentials.json` there only when
  it cannot write the Keychain. That file does not exist on the owner's Mac, and claude-relay does not
  touch it.
- **Restoring an earlier `/login`** when `follow_desktop` is turned off.
- **One runner for every `security` call.** claude-relay's own Keychain helpers only gain an
  optional timeout. `token_set` keeps its own call.
