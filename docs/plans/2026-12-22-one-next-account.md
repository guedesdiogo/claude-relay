# One "next account" everywhere

**State:** approved by the owner on 2026-12-22, option 1 as recommended. No version bump: the owner asks for the release.
It starts from the new dashboard (PR 46).

**The next account** is the one to go to when the one in use stops. The dashboard names it in its first sentence, `watch`
names it in its notification, and `claude-relay run` moves to it.

## Problem

Each of the three has a rule of its own, so they can name different accounts in the same situation:

| | Order | Which accounts | At the threshold, with no limit hit | Token refused |
|---|---|---|---|---|
| `run` (`choose_account`) | The configured one, going round from `active` | All configured | Skipped | Skipped |
| `watch` (`next_desktop_account`) | The configured one, from the top | Linked ones, then card folders with no name | **Named** | Skipped |
| Page (`ranked()`, `answer()`) | Least used week, then not measured, then token refused | All configured | Skipped | Last resort |

Two of them follow the configured order and still differ, so keeping that order also means changing code.

## Options

| Option | What changes | For someone who relies on the configured order |
|---|---|---|
| **1. The page's ranking everywhere (recommended)** | `run` and `watch` go to the least used week | The order only breaks ties. "Work first, home as a spare" stops holding once `work` stops: the spare is usually the least used, so it goes first. `claude-relay use NAME` still chooses (decision 1). With no week measured, the order decides, as now |
| 2. The configured order everywhere | The page and its lanes change. `run` starts from the top instead of going round. `watch` respects the threshold | Nothing is lost. But all three can send you to an account at 90% with a fresh one below it, and no command changes the order: you remove the accounts and add them again |
| 3. A setting, `usage` (default) or `order` | Option 1, plus a second rule to test and explain in the page, the README and both languages | They set it once. It can be added later in one function, without breaking option 1 |

Option 1, because the README says only that the first account added is used first, never that the order is a priority, and
because each wrong choice costs one more restart of the session. Option 3 waits for someone who asks for it.

## Decisions

1. **`active` comes first.** It is the account `run` last moved to, or the one `claude-relay use NAME` chose; when Claude
   Desktop changes account, `watch` points it there. When it is free and is not the one that stopped, all three name it. So
   `use` keeps working, and the name does not change between the notification and the next look at the page because a few
   percent moved. *The cost:* it may not be the least used. *The alternative:* only the ranking, while Claude Desktop's
   account is known. Then `use` does nothing while that account is blocked.
2. **A week that has reset since it was measured counts as 0%.** Today the page puts it with the ones not measured, after an
   account at 94%. That was only a name on a page; now `run` would go to the 94% one and move again minutes later. *The
   cost:* it is wrong for an account used since then only in Claude Desktop, which does not report its usage. An account never
   measured still comes after the measured ones, and the lanes still say "not measured" for both.
3. **A refused token stops only `run`.** For the page and `watch` such an account can be used, and comes last: Claude
   Desktop has a login of its own. `run` never picks it. The mark must not hide the usage: at the threshold it is not named.
4. **Accounts with no name.** A card folder that no account is linked to is the last resort of `watch` today, and becomes
   the page's too, both as "unlinked 01234567". When Claude Desktop itself is on an account with no name, the page and
   `watch` leave out the configured accounts that are not linked: one of them may be the one that just stopped. Otherwise
   `watch` names those too, as the page does.

The order, then: `active`; the least used week; not measured; token refused (page and `watch`); no name (page and `watch`).
Ties follow the configured order. An account that is blocked, or at the threshold, is never named.

## Where they can still differ

- **A token that is not on this machine:** `run` says so and goes to the one after it. The page reads no token, so it cannot know.
- **`follow_desktop false`:** `run` can be on another account than Claude Desktop, so what stops is not the same account.
- **An SSH host:** `watch` takes the marks there, not the usage, so `run` on a host ranks by what that host measured. Sending the
  usage too would also change which accounts each machine skips: a separate PR.

## Implementation plan

Files: modify `bin/claude-relay`, `README.md`, `CHANGELOG.md` and the two tests named in step 1; create
`tests/test_next_account.py`.

**1. Tests first.** `tests/test_next_account.py` has one home for the three commands, on `WatchHome`, with tokens in files and
`fake_claude.py`. `notify` is silent in tests and on Linux, so `watch --once` runs through a driver of a few lines that loads the
program and replaces `notify` with one that prints. For each case, in the same home and in this order:

- `watch --once` finds the limit of `work`, the account Claude Desktop is on, in a transcript, and its notification names the account;
- `dashboard --json` has `next_rank` 1 on that account;
- `run` starts `fake_claude.py` with that account.

Accounts in the configured order: `work`, `home`, `lab`. `work` is the one that stops, and `active` unless the case says so.

| Case | `home` | `lab` | Named |
|---|---|---|---|
| Usage against the order | 82% | 12% | `lab` |
| A tie | 30% | 30% | `home` |
| Nothing measured | – | – | `home` |
| Measured against not measured | – | 60% | `lab` |
| The week has reset | 94% | 97%, reset yesterday | `lab` |
| At the threshold, no mark | 5-hour window at 96% | 60% | `lab` |
| `active` is `lab` | 20% | 45% | `lab` |
| `active` is `lab`, blocked | 20% | limit hit | `home` |
| Only a refused token left | limit hit | token refused | `lab`; `run` exits with 2 |
| A refused token, one free | 90% | token refused | `home` |
| A refused token at the threshold | limit hit | token refused, 97% | none |
| Every one blocked | limit hit | limit hit | none; `run` exits with 2 |
| Only a folder with no name left | limit hit | limit hit | "unlinked …"; `run` exits with 2 |
| Neither `work` nor `home` is linked, so Claude Desktop is on an account with no name | 10% | 50% | `lab`; `run` is not compared |

Also: `next_rank` of every account in one case, with and without Claude Desktop's account, and in the export. Existing
tests: `test_desktop_next_terminal_and_status` and `test_an_account_linked_after_the_last_pass_is_the_current_one` stay green.

**2. The rule.** `next_accounts(cfg, state, exclude=(), desktop=None, folders=(), now=None)` returns keys of the state, the best
first: a name, or the whole id of an account with no name. Callers show them with `account_label`.

- Without `desktop` it answers for `run`: the configured accounts that `account_block` lets through.
- `desktop` is the key of the account Claude Desktop is on. It is left out, and decisions 3 and 4 apply. `folders` are the ids
  of the card folders. The ones with no name and no live mark come after everything else, by id.
- The sort key is `(token refused, not active, week unknown, week used)`, and the sort is stable. The week comes from
  `usage_window`: `measured` is its value, `reset` is 0, `never` is unknown.

**3. Who asks it.**

- `choose_account`: `prefer` when it is free and not in `exclude`, else the first of `next_accounts`. `cmd_run` does not change: it
  still prefers the account it is on, then Claude Desktop's.
- `watch_pass`: the first one, for the state read again right then, with the marks of this pass and, when the pass changes
  `active`, the new one. `next_desktop_account` is removed.
- `account_rows`: a new field, `next_rank`. 1 is the next account; null is one that is blocked, the one in use, or one that is
  left out. With no account of Claude Desktop's known it is the order of `run`, where a refused token is null. With `watch`
  stopped it counts from the last account seen. When the first one is a folder with no row, it gets a row like the other
  accounts with no name. `redacted()` lists the field too.

**4. The page's JavaScript.** `ranked()`: the one in use, then by `next_rank`, then the rest as today (free, configured, token refused,
return time). `answer()`: `next` is the row whose `next_rank` is 1, also for the sentence without Claude Desktop, and rows with
no name stay when they have a rank. It no longer compares weeks: the choice is made only in Python, where tests can check that
the three agree.

**5. Words.** `README.md`: the introduction, "used first", the table of what happens near the limit, step 3 of `watch`, `use` in
the commands, and the dashboard's Timeline. `CHANGELOG.md`, under "Unreleased", as a change of behavior, with what it means for
someone who relied on the order.

## Acceptance criteria

- [ ] In each case of the table the three name the same account, or none, except where the table says what `run` does instead.
- [ ] `run` starts on Claude Desktop's account while that account is free, and keeps the account it started on until that one
  stops or Claude Desktop changes account.
- [ ] `--json` has the same fields plus `next_rank`. `is_next_run` follows the new order; no other value changes, and there is at
  most one more account, the one of decision 4.
- [ ] In a browser, by hand, with the homes of the first, ninth and last cases: the page and its export name the account of the
  table, in both languages, with no script error. No test runs the page's JavaScript, so the PR shows what was seen.

## Risks and rollback

- **`run` goes to another account than before.** This is intended. The changelog says it, and how to choose with `use`.
- **An SSH host keeps the old order in `run`** until `claude-relay remote install HOST`. The notification and the page are the Mac's.
- **Rollback:** install the previous version, on the hosts too. No file format changes.
