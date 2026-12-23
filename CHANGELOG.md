# Changelog

## 2.11.0 — 2026-12-23

- **Changed: `run` on an SSH host starts on the account that the Mac names.** `watch` now shares the usage each machine
  measured, both ways, as it does with the limits. An SSH host ranks by the usage measured on every machine that `watch`
  reaches, and only after `claude-relay remote install HOST` updates it.
  - An account at the threshold on one machine is skipped on all of them, and the page and `accounts list` on the Mac also
    show what a host measured.
  - Of two values for the same window, the higher one stays until the window resets.
  - `claude-relay reset NAME` forgets the usage on every machine. On a host with 2.10.0 or older, `reset` does not hold: type
    it on the Mac, and update the host with `claude-relay remote install HOST`. Until then, a session left open there can
    bring the old usage back to every machine.
- Fixed: a session left open no longer undoes a `reset` when Claude Code draws its status line again with the same usage.
  A value is recorded when it changes, so the age the page shows is since it was first seen.

## 2.10.0 — 2026-12-23

- New: the dashboard, and the copy `--export` writes, are also in Brazilian Portuguese. The page opens in the
  browser's language and has a selector that changes it at once and is remembered. `claude-relay config language
  en|pt-BR|auto` sets the one it opens in. Relative times are now written out ("3 hours ago").
- New: the dashboard was redesigned around the questions you ask it. Each view opens with a sentence that answers one:
  which account to use now and where to go if it stops, how many sessions wait for you, how many artifacts an
  account still needs, and how many tokens you used and whether that is more than before.
  - **Timeline** shows a lane for each account, 7 days back and 7 ahead: when it was signed in to Claude Desktop, which
    sessions stopped, until when it is blocked and when its week resets. Below it are what waits for you with its next
    step, what comes next, and what happened.
  - **Sessions** shows the days of the last activity, and a day is a filter. The rows are grouped into pinned, waiting for you,
    running now and by day.
  - **Artifacts** shows what each destination has and still needs, in batches by the account that has to share them.
  - **Usage** shows 14 days, split by account, project, model, activity, origin or host, all at one scale, and says what
    stood out.
- **Changed: `run`, the notification of `watch` and the dashboard name the same next account.** It is the active account while
  it is free (`claude-relay use NAME`, or the one `run` last moved to), then the one with the least used week, then the ones
  never measured. `run` and `watch` used to follow the order in which you added the accounts, which now only breaks a tie.
  - If you kept an account last as a spare, it may now be used first, because its week is the least used. To choose the next
    account yourself, run `claude-relay use NAME`.
  - A week that has reset since it was measured counts as 0%.
  - `watch` no longer names an account at the threshold. It can name one whose token was rejected, after the others:
    that stops only `claude-relay run`.
  - An account of Claude Desktop that is not linked to a name is still the last one `watch` names, now as "unlinked" and the
    start of its id. The dashboard names it too.
  - An SSH host ranks by the usage measured there, and only after `claude-relay remote install HOST` updates it.
- `dashboard --json` has three new fields: `sign_ins`, the accounts signed in to Claude Desktop and when; `usage_days`, the
  tokens of each of the last 14 blocks of 24 hours; and `next_rank` in each account, 1 for the next one and null for one
  that is left out. `is_next_run` follows the new order. The other fields did not change.

## 2.9.0 — 2026-12-22

- New: `claude-relay dashboard` writes a page with the accounts, the sessions and the artifacts, from files
  already on this machine. It says which account each session is on, what a new terminal would use, and
  whether the sessions that stopped on a limit went on. Unknown values are shown as unknown.
  `--json` prints the same data and `--export PATH` writes a copy without titles, links, emails or paths.
  It starts no `claude`, contacts no host and reads no token.
- New: `claude-relay artifacts access LINK... --to NAME --state sent|confirmed|pending` records which account
  was given each artifact, and `artifacts pending --to NAME` lists what an account still needs. The
  dashboard's Artifacts view picks the destination first and copies one command for the selected ones.
  `artifacts shared` still works, and shows there as "marked shared, not with whom".
- New: `claude-relay observe refresh` counts the tokens of each request in the transcripts of the last 14 days,
  and `observe report` and the dashboard's Usage view group them by account, project, model, host and activity.
  It reads only this machine and keeps no text. They are tokens, not a share of a subscription.
  A damaged transcript does not stop it: the rest is counted, and it says how many were damaged.
- The status line records when each usage window was seen, not only the account.
- `watch` parses a Code-tab card only when the file changed. It used to parse all of them on every pass
  to find the published artifacts. With thousands of sessions that kept a good part of a CPU core busy
  all the time.
- `desktop` keeps the 5 newest backups of the card folder and deletes the older ones, also when `watch`
  starts it. Until now it kept every one, and with thousands of sessions they filled the disk.
  `claude-relay config desktop_backups N` changes the number, and `0` keeps them all.
- On an APFS volume, those backups are now clones, which take almost no space until cards change.
- A backup that fails midway, for example on a full disk, no longer leaves part of a folder that looks
  like a good backup, and it deletes no older one.

**Upgrading:** the first `desktop` run or `watch` move after the upgrade deletes all but the 5 newest
`claude-code-sessions_backup_<date>_<time>` folders. To keep them all, run
`claude-relay config desktop_backups 0` right after the upgrade; to keep one, rename its folder.

## 2.8.0 — 2026-12-13

- Claude Code's own login (`claude /login`) now follows Claude Desktop. A `claude` that gets no
  token from claude-relay uses that login: one from an app, cron or a script with a clean
  environment. Until now claude-relay only said when that login was another account (2.6.3), and it
  said nothing when there was no login at all.
  - `desktop` and every `watch` pass write the token of the account Claude Desktop uses where Claude
    Code keeps its login. On macOS this is the Keychain item `Claude Code-credentials`; elsewhere,
    `~/.claude/.credentials.json`. With `CLAUDE_CONFIG_DIR` set, it is the item or file of that
    folder.
  - On each host, `watch` and `desktop` have `_sync` write the host's own token for that account.
    No token leaves its machine: the hosts get only the account's name and id.
  - Only the login's entry changes. The logins of MCP servers (`mcpOAuth`) stay.
  - A live `claude /login` of that same account stays as it is. It has more scopes than the token,
    which can only make model requests.
  - When `~/.claude.json` still names another account (`oauthAccount`), claude-relay removes that
    entry under Claude Code's own lock, so `claude auth status` and `/status` stop naming it.
  - Each switch is logged and said in green: "Claude Code's own login on this machine now uses
    NAME." When a machine has no token for that account, or the switch fails, claude-relay says why
    and what to run.
  - All this is under `follow_desktop`. With it off, claude-relay leaves the login alone and gives the
    2.6.3 note as before.
- On macOS, claude-relay writes that Keychain item the way Claude Code does. While the command fits
  in 4032 characters, it goes through standard input. When it is longer, it goes as `security`
  arguments. The item also holds the MCP servers' logins, so with several of them it is often
  longer. Then the whole item (that token and those logins) shows in the process list to any user of
  the Mac while that `security` command runs. Claude Code does the same each time it refreshes a
  login that long.

**Upgrading:** `follow_desktop` is on by default, so the first `watch` pass after the upgrade
replaces each machine's Claude Code login with the token of the account Claude Desktop uses. Only a
live login of that account stays. A replaced `claude /login` is not restored. To keep your own
login, run `claude-relay config follow_desktop false` first; this also stops `run` and `claude.env`
from following Claude Desktop. The hosts need no update: `watch` and `desktop` send them this
script.

## 2.7.1 — 2026-12-11

- `artifacts.html`: the copy button next to each pending artifact now copies its link alone, ready to
  paste where it is shared. The command that marks it shared is still shown next to it, and a click
  on it selects the whole command.
- `artifacts.html`: the "Share with" card has an "All" button that copies the other accounts'
  emails at once, comma-separated, to share with every account in one go. It shows when there are
  two emails or more.

## 2.7.0 — 2026-12-10

- After an account switch, `watch` now moves the sessions once every Claude Desktop session on the
  Mac and on the hosts has ended its turn. Until now it waited until no session had written for
  60 s. With several sessions working, that silence did not come, and the sessions were not moved.
  The silence could also come in the middle of a turn: a long tool call, a subagent or a permission
  prompt writes nothing meanwhile.
  - A session is in its turn until the transcript says the turn ended: the final reply, the
    `stop_hook_summary` line Claude Code writes after the Stop hooks, an API error such as a usage
    limit, or "[Request interrupted by user]". A session that wrote in the last 30 s counts as in
    its turn too, because a reply can go on after the Stop hooks.
  - A subagent's writes count as its session's. A turn that has written nothing for 15 min counts as
    ended, for instance a session that stopped in the middle of one.
  - Each waiting pass logs how many sessions are in a turn, on which machine, and the first 8
    characters of their ids.
  - 30 min after the switch, `watch` moves the sessions anyway. Claude Desktop asks before it quits
    while sessions run, so `watch` then waits up to 15 min for you to answer Quit, and says so in a
    notification.
  - `watch` sends this script to the hosts on each pass, so the hosts need no update.

## 2.6.4 — 2026-12-08

- With `CLAUDE_CONFIG_DIR` set, claude-relay now reads Claude Code's own login (`claude /login`)
  from `$CLAUDE_CONFIG_DIR/.claude.json`, where Claude Code keeps it then. Until now it always read
  `~/.claude.json`, so the note from 2.6.3 about that login could be stale or missing, and
  `desktop` without Claude Desktop's config could not find the account.
- `service install` now passes `CLAUDE_CONFIG_DIR` on to `watch` when it is set. launchd gives
  `watch` only the variables in its plist. If you set `CLAUDE_CONFIG_DIR` after installing the
  service, run `claude-relay service install` again.

## 2.6.3 — 2026-12-08

- claude-relay now says when Claude Code's own login (`claude /login`) on the Mac or on a host is
  another account than Claude Desktop's. `desktop` says it for each machine it reaches. `watch`
  says it once per machine, in its log and as a notification, and again only when the login or
  Claude Desktop's account changes. A `claude` started without a token from claude-relay uses that
  login. claude-relay reads the login and does not change it: run `claude /login` there.
- `desktop` now gives this note on the Mac also when its shells already use Claude Desktop's
  account. Until now it was shown only when they did not.

## 2.6.2 — 2026-12-07

- A cleaner `artifacts.html`: account tabs with pending counts, the other accounts' emails as copy
  chips, Pending/All/Shared filters and a search box, status pills, a copy button for each command,
  light and dark themes. It opens on the first account with pending artifacts.
- `artifacts email` refuses a value that is not an email address.
- `service install` no longer fails with "Bootstrap failed: 5: Input/output error" when `watch` was
  already installed: `launchctl bootout` returns before launchd removes the old agent, so the
  bootstrap is now tried again for up to 10 seconds.

## 2.6.1 — 2026-12-07

- The first choice (`*` in `accounts list`) now also follows Claude Desktop when you link its
  account after the switch. Until now `watch` moved it only on the pass that saw the switch. When
  the account was not linked yet, `*` stayed on the old account on the Mac and on every host.
  `claude-relay use NAME` still picks another first choice until the next switch.

## 2.6.0 — 2026-12-07

- Shells that are already open now follow Claude Desktop too. Until now only new shells loaded
  `claude.env`, so a terminal opened before a switch kept its old token for `command claude`,
  `claude -p` and scripts.
  - In an interactive zsh or bash, `claude.env` adds a check that runs before each prompt. The check
    reads the file's first line and loads the file again when that line changes. It starts no
    process and keeps `$?`. Loading the file twice adds it once, and non-interactive shells skip it.
  - The first line now also says whether this machine has the account's token. So a switch, an
    `accounts link`, and an `accounts add` all reach open shells, at most one `watch` pass later.
  - Shells opened before 2.6.0 never got the check: open them once more.

## 2.5.0 — 2026-12-05

- Artifacts index. Each `watch` pass lists the artifacts published from Code-tab sessions by the
  account that owns them, in `~/.config/claude-relay/artifacts.json` and
  `~/.config/claude-relay/artifacts.html`: one tab per account, pending or shared, the other
  accounts' emails with copy buttons and an "open all pending" button. New artifacts are added;
  ones gone from their session, or whose session was deleted, are removed.
- New `claude-relay artifacts`: prints the page's path and the pending artifacts.
  `artifacts shared <link>` or `artifacts shared --all <account>` marks them shared (claude.ai has
  no API to read sharing); `artifacts email <account> <address>` sets the emails the page shows.
- `watch` sends the list, marks and emails to each `remote` host, which writes the same page; marks
  made on a host come back to the Mac on the next pass, in their own ssh call, so a long list never
  stops the limit marks. `artifacts shared` on a host needs 2.5.0 there (`remote install`).

## 2.4.0 — 2026-12-05

- Every `claude` started from a shell can now use the account Claude Desktop uses, on the Mac and
  on the SSH hosts. Until now only `claude-relay run` followed Claude Desktop. A `claude` that skipped
  the alias kept the machine's own login, often another account. That includes `claude -p` from a
  Code-tab session's Bash tool, which does not get Claude Desktop's token. A session resumed that
  way also lost its thinking ("Claude can't use thinking from another organization").
  - `claude-relay desktop` and every `watch` pass write `~/.config/claude-relay/claude.env` for the
    account Claude Desktop is signed in to, on the Mac and on each `remote` host. The file holds no
    token: it reads that account's token from the machine's own store as each shell starts.
  - Load it from `~/.zshenv` (zsh) or `~/.bashrc` (bash):
    `[ -r ~/.config/claude-relay/claude.env ] && . ~/.config/claude-relay/claude.env`.
  - `desktop` now says, for the Mac and for each host, whether a new shell uses Claude Desktop's
    account. When it does not, it says why: no token for the account there, `claude.env` not
    loaded, or a later line setting another token. The old note about the `claude` login now
    appears only when the shells there do not follow Claude Desktop.
  - Off with `follow_desktop false`, and the next `watch` pass removes `claude.env`. Nothing changes
    for users with no claude-relay accounts.
  - Every program started from a shell that loads `claude.env` gets the token, not only `claude`
    (README, Security).
  - `watch` sends this script to the hosts, so they write `claude.env` without an update. The
    Mac needs 2.4.0.
- `desktop` no longer hands its standard input to the `ssh` that restarts the helpers on the hosts,
  and it points `claude.env` only on the hosts that answered, so a host that is down costs one
  timeout instead of two.
- README: why a session continued in another account cannot use its earlier thinking.

## 2.3.7 — 2026-12-02

- `watch` now moves the sessions after an account switch even while Claude Desktop re-syncs old
  transcripts. Claude Desktop rewrites its local copies of an SSH host's transcripts as it syncs
  them, often a hundred subagent transcripts a minute whose newest entry is days old. `watch` took
  each rewrite as a session writing, so it kept "waiting until no session has written for 60 s" and
  never moved the sessions.
  - A transcript now counts as written only when both its file and its newest entry are recent.
  - A session that is really writing still holds the move, as before.
  - `watch` sends this script to the SSH hosts on each pass, so the hosts need no update.

## 2.3.6 — 2026-11-30

- `watch` no longer marks Claude Desktop's account when a `claude` that a Code-tab session started
  itself hits a limit, such as `claude -p` run from the session's Bash tool. That `claude` inherits
  the `claude-desktop` entrypoint but not Claude Desktop's token: it signs in with that machine's own
  login, often another account. Until now its limit marked the account Claude Desktop used, so
  `claude-relay run` refused an account that had credit until the other account's reset.
  - Such a transcript starts with a `derived-from` line whose `via` is `subprocess`. `watch` reads
    that line, so the SSH hosts need no update.
  - A wrong mark made before 2.3.6 stays until `claude-relay reset NAME`.

## 2.3.5 — 2026-11-30

- `claude-relay desktop` now checks, after copying, that Claude Desktop stayed closed. If something
  opened the app while the sessions were being copied, the app may have loaded part of the session
  list and none of the copied scheduled tasks. `desktop` then says so, does not reopen it, and exits
  with an error. Quit the app with Cmd+Q and run it again. If `pgrep` fails at that point, it fails
  the same way.
- For `watch`, that counts as a failed move, so it tries again 5 minutes later. Once no session has
  written for a minute, it quits the app, finishes the copy and writes the resume task while the app
  is closed. Until now `watch` wrote the resume task into an app that was already running. The app
  never saw it, so the sessions stopped on the limit stayed stopped until the next restart.

## 2.3.4 — 2026-11-26

- `claude-relay desktop` (and so `watch`) now fills in the settings an account's copy of a recurring
  scheduled task lacks: its permission mode and its worktree setting, taken from the most recently
  used account that has them. Until now a task the account already had was never touched. So an old
  copy saved before you set Auto in the app kept running in the default mode in that account, and
  each run waited for an approval nobody was there to give.
  - Only missing settings are filled. A value the copy has is never replaced, and the schedule,
    turning the task on or off, its folder and its prompt stay as they are in each account.
  - `desktop` prints "Filled missing fields in N scheduled task(s)", or "Would fill" with
    `--dry-run`.

## 2.3.3 — 2026-11-19

- `watch`'s resume task now actually resumes the sessions. Until now it sent no message in any run:
  a scheduled run that nobody opened cannot reach another session with `SendMessage`, and
  `send_message` waited for an approval that nobody was there to give. The task is now saved in Auto
  permission mode, as Claude Desktop saves a task created in it, and sends with `send_message`. If
  Auto mode is not available to the account, the run still cannot send.
- A session that stopped on the limit stays on the list until its transcript no longer ends on the
  limit. Until now it left the list at the move, so if you switched Claude Desktop again before the
  resume task ran, the next list left it out and it stayed stopped. If it stops again on the account
  it was moved to, it now counts as that account's.
- Only the account the resume list is for keeps the resume task: a move removes it from the other
  accounts. A task that had not run would otherwise fire at a later sign-in to that account and
  message the sessions of a list written for another one.

## 2.3.2 — 2026-11-16

- `claude-relay desktop` (and `watch` when it moves the sessions, in `watch.log`) now lists the
  artifacts in this account's open sessions that another account published. An artifact lives on
  claude.ai, in the account that published it. Signed in to another account, the session cannot open
  or update it: it drops the link, and publishing again makes a new page. claude-relay cannot move
  or share artifacts. The list gives each artifact's account, the session and the link: share the
  artifact with this account on claude.ai, or continue the session in that account.
  - An artifact belongs to the account Claude Desktop was signed in to when it was last published
    (`updatedAt` in the card's `publishedArtifacts`), taken from `watch`'s record of switches.
    Artifacts from before that record are left out. `--dry-run` shows the list without copying.
- The README lists artifacts under "What stays per account".

## 2.3.1 — 2026-10-30

- A usage limit hit just after you switch Claude Desktop to another account is now charged to the
  account the session was running on. A session that was running at the switch, such as one woken
  by a background task on an SSH host, keeps the old account's token until it restarts. Until now
  `watch` marked the new account as exhausted, with the old account's reset time. So
  `claude-relay run` skipped an account that was still free, and the notification told you to sign
  Claude Desktop in to yet another account.
  - Each limit error now belongs to the account that holds the session's newest card
    (`lastActivityAt`, then `latestUserFrameAt`). Only the account the session went on in updates
    its card. A subagent's transcript is named after the agent, so its error is matched by the
    `sessionId` on its lines. With no card, or the same activity in two accounts, the error belongs
    to the account Claude Desktop was signed in to at that moment, as before.
  - A session stopped on the old account's limit now waits for the move under that account. After
    the move it goes into `resume.json` and is resumed. Until now it was filed under the new account
    and left out.
- To lift a wrong mark from before this version, run `claude-relay reset NAME`.

## 2.3.0 — 2026-10-23

- `claude-relay desktop` (and `watch` when it moves the sessions) now brings the sessions this
  account already had up to date. Before, it only copied their last-activity time and title.
  - **A session continued in another account takes that account's card whole:** summary, branch,
    pull requests, error state, turns. Before, the rest of the card stayed as it was when you left.
    Cards that earlier versions updated only in part are fixed as well. They share
    `lastActivityAt` with the other copy, so `latestUserFrameAt` decides which copy is newer.
  - **A session archived in another account is archived here** when neither copy has newer
    activity. Archiving changes no timestamp, so before the archive never carried over, and
    archived sessions came back on every switch.
  - **A card is matched by its `sessionId`** as well as its `cliSessionId`. When Claude Desktop
    had moved a session to a new transcript, the switch added a second card for it next to the old
    one. Now it replaces the old card.
  - The summary line says how many cards each rule changed: `updated N from a newer copy;
    archived N archived in another account`.
  - The account's `archived-sessions.idx`, the sorted list of archived cards that Claude Desktop
    keeps next to them, is updated with the cards written: archived ones are added, and cards that a
    newer copy left open are removed. A missing or unreadable index is left alone.
- A session deleted in this account is no longer copied back from another account. Claude Desktop
  leaves `deleted_<sessionId uuid>` and `deleted_<cliSessionId>` behind. The card copy and the
  transcript scan now skip both ids.
- A copy with newer activity always wins, so a session you continued after archiving it stays
  open. A session you unarchive without continuing it is archived again from the other account.
- After upgrading, fix the account Claude Desktop is signed in to now. `watch` moves sessions only
  when the account changes. Quit Claude Desktop (Cmd+Q) and run in Terminal.app:
  `claude-relay desktop --existing-cards-only --reopen`.

## 2.2.6 — 2026-10-23

- When `watch` cannot write `resume.json`, the list of sessions stopped on a limit, it now finishes
  the switch anyway: it reopens Claude Desktop, saves its state and sends the notification. It adds
  no resume task, since the task reads that file, and the notification names the sessions to resume
  by hand: `Resume them by hand: "<title>", ...`. Until now the error ended that pass with the app
  still closed and no notification, and the saved state still had the old account, so the next pass
  started the move over.

## 2.2.5 — 2026-10-23

- When `watch` cannot write the task that resumes the sessions stopped on a limit (for example a
  permission error, or a file where `~/.claude/scheduled-tasks` should be), it now finishes the
  switch anyway: it reopens Claude Desktop, saves its state and sends the notification, which says
  to resume the sessions by hand from `resume.json`. Until now the error ended that pass with the
  app still closed and no notification.

## 2.2.4 — 2026-10-23

- When `watch` cannot add the task that resumes the sessions stopped on a limit, its macOS
  notification now says so: `Sessions moved to X; N session(s) stopped on the limit. Resume them by
  hand: the list is in <resume.json>.` Until now only `watch.log` said that they would not resume.

## 2.2.3 — 2026-10-23

- The one-time task that `watch` registers to resume sessions stopped on a limit no longer widens
  the account's `scheduled-tasks.json` to 0644; it stays 0600, as Claude Desktop keeps it.
- When that file cannot be read (not JSON, or `scheduledTasks` is not a list), `watch` leaves it
  as it is and says the resume task was not added, instead of replacing it and erasing the
  account's scheduled tasks. Resume the sessions in `resume.json` by hand in that case.

## 2.2.2 — 2026-10-23

- `claude-relay reset NAME` and `use NAME` now clear an exhausted mark on every machine. Before,
  `watch` brought the mark back from the other machine on its next pass, 30 s later. Each mark
  now records when it was made (`since`). Each machine records when each account's mark was last
  cleared (`cleared`), and `watch` and the SSH hosts exchange these times. A mark older than the
  account's last clear is dropped everywhere. A limit hit after the clear marks the account again.
  A plain `reset` clears every configured account. This also fixes a `reset` that ran during a
  `watch` pass: the end of the pass wrote the mark back.
- `claude-relay accounts add NAME` reads a token pasted over several lines. A token copied from a
  narrow terminal arrives broken into lines. Before, only the first line was saved (51 or 73 of
  108 characters), and Claude rejected the token. The lines after `sk-ant-...` that hold only
  token characters are now joined back to it, without the spaces around them.
  - This applies to all three ways in: the hidden prompt, a pipe (`pbpaste | claude-relay
    accounts add NAME`) and `--token-file`.
  - The prompt no longer uses getpass, which returned only the first line and left the rest for
    the shell to run as commands. It reads the lines that arrive within 0.2 s, still hidden, and
    discards anything after them.
  - `accounts add` refuses a token that does not start with `sk-ant-` or is shorter than 100
    characters, and asks for the whole token. Before, it saved the piece.
- `claude-relay accounts add NAME` clears a "token rejected" mark for that account the same way.
  Before, the account stayed skipped for a day on every machine, even after its new token was
  saved. Usage-limit marks stay: a new token does not reset the limit.
- After upgrading, take two steps:
  - Run `claude-relay service install` to restart `watch`. The running agent keeps the old version
    in memory, and it is the agent that sends the merge code to the hosts.
  - Run `claude-relay remote install HOST` again. Until then, `run` on the host still writes marks
    without `since`, and the next clear of that account drops them.

## 2.2.1 — 2026-10-23

- `claude-relay run` works as a drop-in for `claude` behind `alias claude='claude-relay run'`:
  Claude Code subcommands (`setup-token`, `mcp`, `update`, `doctor`, `plugin`, `auth`...) and
  `--version` / `--help` go straight to plain `claude`. Before, `claude setup-token` failed with
  "unknown option '--settings'".
- While no account has a token, `run` starts plain `claude` with a note instead of exiting with an
  error, so the alias can go in before the first `accounts add`.

## 2.2.0 — 2026-10-23

- The terminal follows Claude Desktop: every pass, `watch` publishes the account Claude Desktop
  uses (its `accounts link` name) on the Mac and on the `remote` hosts. `claude-relay run` starts on
  it and a running session moves to it at the end of the turn, whether Claude Desktop switched by
  hand or because of a limit. Exhausted accounts and accounts without a token on that machine are
  skipped. New setting `follow_desktop` (default on).
- New `claude-relay remote install HOST`: copies claude-relay to `~/.local/bin` on the host with the
  account names and Desktop links. Tokens are not copied; add them on the host with `accounts add`.

## 2.1.1 — 2026-10-23

- `claude-relay desktop` (and so `watch`) also brings Claude Desktop's recurring scheduled tasks
  to the account the app is signed in to. Each account registers its own tasks, so before a
  switch left them behind and they stopped running. Tasks the account already has, by id, stay
  as they are; one-time tasks and the record of a task's last run in the other account are not
  copied. `--dry-run` shows how many would be copied, and the backup covers the task lists.

## 2.1.0 — 2026-10-23

- New `claude-relay watch`: every 30 s it reads new transcript lines on the Mac and, over SSH, on
  the `remote` hosts (the script is piped to `python3 -`, so hosts need nothing installed). When a
  Claude Desktop session hits its usage limit it marks the account exhausted until the reset time
  from the transcript (`quotaLimits.resetsAt`), on every machine, and sends a notification naming
  the next account to sign in to. Once Claude Desktop is signed in to another account and no
  session has written for a minute, it quits the app, moves the sessions, restarts the hosts'
  helpers and reopens the app. The sessions that stopped on the limit are listed in `resume.json`
  and resumed by a one-time Claude Desktop scheduled task that `watch` registers, already due,
  before reopening the app (message: new setting `resume_prompt`).
- New `claude-relay service install | uninstall | status`: runs `watch` as a launchd agent.
- New `claude-relay accounts link NAME ACCOUNT_ID`: names a Claude Desktop account, so `watch`
  marks the claude-relay account of the same name.
- `claude-relay run` switches at the end of the turn when its account is marked exhausted by
  `watch` or by another machine.

## 2.0.2 — 2026-10-17

- `claude-relay desktop` no longer copies sessions when it cannot check whether Claude Desktop is
  running. Before, a missing `pgrep` or a `pgrep` error counted as "not running", so the "still
  running" check passed and `--quit` reported success with the app possibly open. It now stops,
  says why, and asks you to quit the app with Cmd+Q and run again with `--ignore-running`.

## 2.0.1 — 2026-10-17

- `claude-relay desktop` now sees Claude Desktop when it runs from a terminal the app started (a
  Code-tab session). On macOS, `pgrep` leaves out its own ancestors unless given `-a`, so `--quit`
  quit nothing and the "still running" check passed with the app open.
- `--quit` warns when it runs inside Claude Desktop: quitting the app most likely stops the command
  before it copies anything. Run it from Terminal.app.

## 2.0.0 — 2026-10-12

The project is now **claude-relay**: it uses several Claude subscriptions as one.

- New `claude-relay run`: starts Claude Code with one of your accounts and, when it reaches the
  usage threshold (default 95% of the 5-hour or weekly window, configurable; 100 = only on the
  limit) or hits its limit, switches to the next account and resumes the same session with
  `--resume`. Works in interactive and `-p` mode. Verified against Claude Code 2.1.296.
- New `claude-relay accounts add | list | remove`, `use`, `reset` and `config`. Tokens from
  `claude setup-token` are kept in the macOS Keychain or in 0600 files on Linux.
- `claude-relay desktop` (formerly `claude-session-restorer`): also restarts Claude Desktop's
  helpers on configured SSH hosts (`claude-relay remote add <host>`), so remote sessions use the new
  account, and updates cards whose copy in another account has newer activity.
- `claude-relay desktop` warns when the `claude` command is signed into a different account than
  Claude Desktop.
- Linux support for everything except `desktop`, with an `install.sh` installer.
- `claude-session-restorer` keeps working and forwards to `claude-relay desktop`.
- Renamed: repository `guedesdiogo/claude-relay`, Homebrew formula `claude-relay`, npm package
  `@guedesdiogo/claude-relay`.

## 1.1.0 — 2026-10-12

- Detect the account Claude Desktop is signed into from its own config (`lastKnownAccountUuid`).
  Claude Desktop does not update `~/.claude.json` when you switch accounts in the app, so 1.0.x
  restored into the previous account. `~/.claude.json` is now only a fallback.
- Clear message when the new account has no session folder yet (open the Code tab once).
- `--list` and the restore output say where the account was detected from.

## 1.0.1 — 2026-10-12

- `--dry-run` no longer requires Claude Desktop to be closed, since it writes nothing.

## 1.0.0 — 2026-10-12

First release. macOS port of
[`restore-code-tab-sessions.ps1`](https://github.com/sahol3/claude-code-session-restorer).

- Copies Code-tab session cards from other Claude accounts into the logged-in account.
- Creates cards for CLI / VS Code transcripts that have none, titled from the transcript.
- Backs up the card folder before every run; never touches transcripts; safe to run repeatedly.
- New compared with the original: `--list`, `--dry-run`, `--quit`, `--reopen`,
  `--cards-dir`, `--projects-dir`, `--version`.
- Fixed: two runs within the same second no longer fail on a backup-folder name collision.
- Distributed through Homebrew (`guedesdiogo/tap`) and npm on GitHub Packages.
