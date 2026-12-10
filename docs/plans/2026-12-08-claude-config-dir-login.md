# Read Claude Code's login from `CLAUDE_CONFIG_DIR` (2.6.4)

Problem, found in the review of 2.6.3 (PR #27): `read_cli_account()` reads Claude Code's login
(`oauthAccount`) from `~/.claude.json` only. Claude Code keeps its config in another folder when
`CLAUDE_CONFIG_DIR` is set. Since 2.6.3, `desktop`, `_sync` on hosts and every `watch` pass use that
reader to say when a machine's `claude /login` is not Claude Desktop's account. On a machine that
sets `CLAUDE_CONFIG_DIR`, that note is stale (it reads a file Claude Code no longer uses) or missing.
`desktop` without Claude Desktop's config also takes the account from the same file.

## How Claude Code finds the file

Checked on 2026-12-08 against Claude Code 2.1.312, the version installed on the Mac.

- Its code (read from the installed binary) builds the path as
  `join(process.env.CLAUDE_CONFIG_DIR || homedir(), ".claude" + suffix + ".json")`. The suffix is
  empty for the production OAuth server.
- Run with `HOME` and `CLAUDE_CONFIG_DIR` set to two empty folders, `claude mcp add --scope user`
  wrote `$CLAUDE_CONFIG_DIR/.claude.json` and nothing under `HOME`.
- An empty `CLAUDE_CONFIG_DIR` counts as unset (`||`), so the file is `~/.claude.json` again.
- With the variable set, Claude Code does not read `~/.claude.json`. claude-relay does not fall
  back to it either: that fallback would bring back the stale note.

## Plan

1. `CLAUDE_JSON` becomes `$CLAUDE_CONFIG_DIR/.claude.json` when the variable is set and not empty,
   else `~/.claude.json`. Every reader of the login uses it: `read_cli_account`, `cli_login`,
   `_sync` on a host (in its own process, with its own environment), and the "Detected from" line
   and the error message of `desktop`.
2. `service install` copies `CLAUDE_CONFIG_DIR` into the launchd plist's `EnvironmentVariables`
   when it is set. launchd gives `watch` only that environment. Without this step, the Mac's
   `watch` would keep reading `~/.claude.json`.
3. README (the troubleshooting entry for the login note), CHANGELOG, version 2.6.4.

## Acceptance

- With `CLAUDE_CONFIG_DIR` set, `desktop` gives the login note when `$CLAUDE_CONFIG_DIR/.claude.json`
  names another account than Claude Desktop's, even if `~/.claude.json` names Claude Desktop's.
- It gives no note in the reverse case.
- Without Claude Desktop's config, `desktop` takes the account from `$CLAUDE_CONFIG_DIR/.claude.json`.
- `service install` with `CLAUDE_CONFIG_DIR` set puts it in the plist; without it, the plist does
  not have it.
- The existing tests still pass.

## Left out

- The legacy `.config.json`. Claude Code 2.1.312 still reads `<config folder>/.config.json` when
  that file is not empty (also checked by running it). That gap is there with or without
  `CLAUDE_CONFIG_DIR`, so it is not part of this fix.
- The OAuth suffix (`.claude-custom-oauth.json` with `CLAUDE_CODE_CUSTOM_OAUTH_URL`, and the
  staging and local variants). Those are not the production login.
- SSH hosts. `_sync` runs as `python3 -` in a non-interactive SSH command, so it sees
  `CLAUDE_CONFIG_DIR` only if the host's shell sets it there (for zsh, `~/.zshenv`). The README
  says so; claude-relay does not change the host's shell files.
- `~/.claude/projects`. The transcripts folder also ignores `CLAUDE_CONFIG_DIR`. That is a separate
  follow-up.
- A plist installed before 2.6.4. It keeps working without the variable until `service install`
  runs again; the CHANGELOG says so.
