# claude-relay

[![CI](https://github.com/guedesdiogo/claude-relay/actions/workflows/ci.yml/badge.svg)](https://github.com/guedesdiogo/claude-relay/actions/workflows/ci.yml)
![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Use several Claude subscriptions as one, without losing your sessions.**

- **In the terminal**, `claude-relay run` starts Claude Code with one of your accounts. When that
  account gets close to its usage limit, or hits it, claude-relay switches to the
  [next account](#the-next-account) and resumes the **same session** on its own: you keep working where
  you were.
- **In Claude Desktop**, `claude-relay desktop` brings your Code-tab sessions along when you switch
  accounts, and restarts Claude Desktop's helpers on your SSH servers so remote sessions use the
  new account too.
- **In the background**, `claude-relay watch` notices when an account hits its limit, on your Mac
  and on your SSH servers, marks it everywhere, tells you to switch Claude Desktop, and moves your
  sessions as soon as you have. Signing Claude Desktop in is the only step left to you.

Everything stays in one conversation history: sessions are files on disk that belong to no
account, so you can go from account A to B and back as often as you like.

> Unofficial community tool, not affiliated with or endorsed by Anthropic.
> Anthropic staff have said publicly that holding several Max subscriptions is not against the
> terms, and there are also reports of multi-account users being flagged by automated abuse
> systems. Make sure your use fits Anthropic's terms and the rules of whoever pays for each
> subscription.

---

## Contents

- [Install](#install)
- [Terminal: automatic account failover](#terminal-automatic-account-failover)
- [Claude Desktop: switching accounts](#claude-desktop-switching-accounts)
- [Automatic switching: watch](#automatic-switching-watch)
- [SSH servers](#ssh-servers)
- [Artifacts index](#artifacts-index)
- [Dashboard](#dashboard)
- [Token history](#token-history)
- [Commands](#commands)
- [Settings](#settings)
- [How it works](#how-it-works)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Upgrading from claude-session-restorer](#upgrading-from-claude-session-restorer)
- [Development](#development)
- [Credits and license](#credits-and-license)

---

## Install

Requirements: **Python 3.8+** and [Claude Code](https://code.claude.com). The `desktop` command
is for Claude Desktop on **macOS**; everything else also works on **Linux**.

### Homebrew (macOS, recommended)

```bash
brew install guedesdiogo/tap/claude-relay
```

### Script (Linux servers, or any machine without Homebrew)

```bash
curl -fsSL https://raw.githubusercontent.com/guedesdiogo/claude-relay/main/install.sh | sh
```

It installs into `~/.local/bin` (change with `CLAUDE_RELAY_BIN_DIR`).

### npm from GitHub Packages

GitHub Packages asks for a GitHub token even for public packages. Create a classic token with only
the `read:packages` scope at <https://github.com/settings/tokens/new>, then:

```bash
echo "@guedesdiogo:registry=https://npm.pkg.github.com" >> ~/.npmrc
echo "//npm.pkg.github.com/:_authToken=YOUR_GITHUB_TOKEN" >> ~/.npmrc
npm install -g @guedesdiogo/claude-relay
```

Check with `claude-relay --version`.

---

## Terminal: automatic account failover

### 1. Add your accounts (once)

For **each** subscription, create a long-lived token. Run this in a terminal on a computer with a
browser, and sign in to that account when the browser opens:

```bash
claude setup-token
```

It prints a token that starts with `sk-ant-oat01-` and is valid for one year. Store it:

```bash
claude-relay accounts add work      # paste the token when asked; it is not shown
claude-relay accounts add personal
claude-relay accounts list
```

A narrow terminal may break the token over several lines when you copy it. Paste it as it is:
claude-relay joins the lines back. The prompt, `pbpaste | claude-relay accounts add NAME` and
`--token-file PATH` all accept a split token. A piece of a token is refused, and nothing is saved.

On macOS tokens go into the **Keychain**; on Linux into `~/.config/claude-relay/tokens/` with
permissions `600`. The first account you add is the one used first; after it, claude-relay goes to
[the one with the least used week](#the-next-account).

### 2. Start Claude through claude-relay

```bash
claude-relay run                     # same as `claude`
claude-relay run --model opus "fix the failing test"
claude-relay run -c                  # any claude option works
```

To use it every time, add an alias to `~/.zshrc` or `~/.bashrc`:

```bash
alias claude='claude-relay run'
```

Subcommands such as `claude setup-token`, `claude mcp list` or `claude update`, and `--version` /
`--help`, go straight to plain `claude`. So does everything else while no account has a token yet.

The status line shows which account is in use and how much of it you have used:

```
⇄ work · 5h 42% · 7d 81%
```

If you already have a status line of your own, it is kept and this line is added under it.

### 3. What happens near the limit

| Situation | What claude-relay does |
| --------- | ---------------------- |
| The account reaches the **threshold** (95% of the 5-hour or weekly window by default) | Waits for the current reply to finish, then restarts Claude on the [next account](#the-next-account) and resumes the same session. Nothing is interrupted. |
| The account **hits its limit** in the middle of a reply | Restarts on the next account, resumes the session and sends *"Continue exactly where you left off."* |
| An account's **token is rejected** (expired or revoked) | Same as above, and `run` skips that account for a day; for Claude Desktop it still counts, [last](#the-next-account). Fix it with `claude-relay accounts add <name>` again. |
| A **temporary** "capacity" error (429) | Nothing: that is not your account's limit. Claude retries as usual. |
| **No other account** is available | Leaves Claude running and shows *no other account available* in the status line. |

Accounts that reached the threshold or the limit are skipped until their window resets.
`claude-relay accounts list` shows when each one is available again.

#### The next account

`run`, the notification of [`watch`](#automatic-switching-watch) and the [dashboard](#dashboard) name the same next
account. It is the first of these that is neither blocked nor at the threshold:

1. the **active** account: the one you chose with `claude-relay use NAME`, or the one `run` last moved to. When Claude
   Desktop changes account, `watch` makes that one active;
2. the account with the **least used week**. A week that has reset since it was measured counts as 0%;
3. an account whose week was never measured;
4. only for `watch` and the dashboard, an account whose token was rejected, because Claude Desktop has a login of its
   own, and then an account of Claude Desktop that is not linked to a name, shown as "unlinked" and the start of its id.

Accounts that tie follow the order in which you added them. So the order is not a priority: an account you keep as a
spare is used first when its week is the least used. To choose one yourself, run `claude-relay use NAME`.

While Claude Desktop is on an account that is not linked to a name, `watch` and the dashboard also leave out your
accounts that are not linked, because one of them may be the one that just stopped. Link them with
`claude-relay accounts link`.

`run` can still go to another account in that case, when this machine has no token for the one named, and when
`follow_desktop` is off.

On an SSH host, `run` ranks by the usage measured on every machine that `watch` reaches, so it starts on the account that
the Mac names. It can still differ in what each machine keeps for itself: the active account, after `claude-relay use NAME`
or a `run` that moved to another one; the threshold; the order in which you added the accounts; and the tokens. Between two
passes of `watch`, or while the host cannot be reached, it ranks by the usage it last received.

Set the threshold with `claude-relay config threshold 90`. **`100` means "only switch when the
limit is actually hit"**.

Non-interactive runs work too: `claude-relay run -p "…"` continues on the next account with
`--resume` if the run stops on a usage limit.

### 4. Every `claude` on the account Claude Desktop uses

The alias only covers the `claude` you type. A `claude` that something else starts skips it and
signs in with the machine's own login (below): `claude -p` from a Code-tab session's
Bash tool (Claude Desktop gives its sessions its token, not the commands they run), `env claude …`,
a script. To put every `claude` started from a shell on the account Claude Desktop uses, add this
line on the Mac and on each SSH host, to `~/.zshenv` (zsh reads it in every shell, including the
ones the Bash tool starts) or to `~/.bashrc` (bash reads it in interactive shells and in commands run
over ssh; for other `bash -c` shells, point `BASH_ENV` at it):

```bash
[ -r ~/.config/claude-relay/claude.env ] && . ~/.config/claude-relay/claude.env
```

`claude-relay desktop` and every `watch` pass point `claude.env` at the account Claude Desktop is
signed in to, on the Mac and on the hosts you added with `remote add`. The file holds no token: as
each shell starts, it reads that account's token from the machine's own store (Keychain or
`tokens/`), so every machine needs the token (`claude-relay accounts add NAME` there). After copying
the sessions, `desktop` says for the Mac and for each host whether a new shell uses that account,
and what to fix when it does not.

A `claude` that gets no token, outside these shells, uses Claude Code's own login (`claude /login`).
So `desktop` and every `watch` pass also switch that login, on the Mac and on each host, to the
account Claude Desktop uses. They write that account's token, from the same machine's store, where
Claude Code keeps its login: the Keychain item `Claude Code-credentials` on macOS, and
`~/.claude/.credentials.json` elsewhere (in `$CLAUDE_CONFIG_DIR` when it is set). Only the token's
entry changes; the logins of your MCP servers stay. A `claude /login` of that same account stays as
it is, because it has more scopes than the token, which can only make model requests. A
`claude /login` of another account, or a `claude /logout`, is undone at the next `watch` pass. A
`claude` that is running picks up the new login after its next failed request.

Shells that are already open follow too. In an interactive zsh or bash, `claude.env` adds a check
that runs before each prompt. The check reads the file's first line and loads the file again when
that line has changed. The line changes when Claude Desktop moves to another account, when you link
that account, and when its token is added on that machine. So an open terminal picks up the new
account at its next prompt, one `watch` pass (30 s) after the change, or on a host after the first
pass that reaches it. The check starts no process and keeps `$?`. It also replaces a token you
exported by hand in that shell. Shells opened before 2.6.0 never got the check: open them once more. A
`claude` that is already running keeps its token; `claude-relay run` moves it at the end of its
turn. Turn it all off with `claude-relay config follow_desktop false`: the next `watch` pass removes
`claude.env`. Shells already open keep their token, and new shells do not get one.

---

## Claude Desktop: switching accounts

Claude Desktop keeps a separate session list per account, and its SSH helpers keep using the
account that started them. claude-relay cannot sign Claude Desktop in for you (there is no
supported way to do that), but it handles everything else.

**Every time you switch, in either direction:**

1. In Claude Desktop, sign out, sign in with the other account and open the **Code** tab once.
2. Run, in Terminal.app (not in a Code-tab session, which stops when the app quits):

   ```bash
   claude-relay desktop --existing-cards-only --quit --reopen
   ```

It quits Claude Desktop, copies the session list and the recurring scheduled tasks from your
other accounts into this one, restarts Claude Desktop's helpers on the SSH hosts you configured,
and opens the app again. Your sessions are there; continue any of them.

Sessions this account already had are brought up to date too:

- A session you continued in another account takes that account's card whole: title, summary,
  branch, pull requests, errors. This also applies when Claude Desktop moved it to a new
  transcript.
- A session you archived in another account, with no activity since, is archived here too.
- A session you deleted in this account is not copied back from the others.

Useful shortcut:

```bash
alias claude-switch='claude-relay desktop --existing-cards-only --quit --reopen'
```

Leave out `--existing-cards-only` if you also want sessions you started from the `claude` CLI or
VS Code to appear in the app. Run `claude-relay desktop --dry-run` first to see how many that is.

**Scheduled tasks:** each account keeps its own list. Recurring tasks from your other accounts are
added to this one unless it already has a task with the same id; one-time tasks stay behind. A task
this account already has only gets the settings its copy lacks: the permission mode (such as Auto)
and the worktree setting, from the most recently used account that has them. A setting the copy
has is never replaced, so other changes (its schedule, turning it off, another mode) stay in the
account where you made them. A task you delete in one account comes back from the others on the
next switch, so delete it in each account.

**What stays per account:** usage limits, one-time scheduled tasks, claude.ai connectors, cloud
sessions (Claude Code on the web) and artifacts. Unarchiving is per account too: a session you
unarchive without continuing it is archived again from the other account on the next switch. Send
it a message to keep it open everywhere.

**Thinking:** Claude's thinking is tied to the organization of the account that wrote it. A session
you continue in another account cannot use the thinking from before the switch: Claude Code says
"Claude can't use thinking from another organization", and its next replies reread the session and
think again, so they are slower and use more tokens. The thinking is not deleted (claude-relay never
edits transcripts) and counts again when you continue the session in that account. Keeping Claude
Desktop and every terminal on one account ([claude.env](#4-every-claude-on-the-account-claude-desktop-uses))
avoids this between them; a switch to another account still brings it.

**Artifacts:** a page a session publishes lives on claude.ai, in the account that published it, and
is private. The session's card keeps the link in every account, but signed in to another account the
session cannot open or update the page: the Artifact tool answers "not shared with you" or "no
longer have write access" and drops the link, and publishing again makes a new page at a new link.
claude-relay cannot move or share artifacts. After copying, `desktop` lists the artifacts in this
account's open sessions that another account published, with the account and the link. It knows the
account from `watch`'s record of switches, so artifacts from before `watch` started are not listed.
For each one, share it with this account on claude.ai, or continue the session in the account that
owns it.

---

## Automatic switching: watch

`claude-relay watch` runs in the background on your Mac and does the switching work for you:

1. Every 30 s it reads new transcript lines on the Mac and, over SSH, on the hosts you added with
   `claude-relay remote add`. A Claude Desktop session that hits its usage limit leaves the reset
   time in its transcript.
2. It marks that account as exhausted until then, on the Mac and on every host, so
   `claude-relay run` skips it everywhere. A `claude-relay run` already on that account switches
   at the end of its current turn. To clear a mark, run `claude-relay reset NAME` or
   `claude-relay use NAME` on any of these machines. A new token from `claude-relay accounts add NAME`
   also clears a "token rejected" mark. The next pass clears the mark everywhere. A limit hit after
   that marks the account again. Each pass also shares the usage each machine measured, so an account
   at the threshold on one is skipped on all of them. Only `claude-relay reset NAME` forgets the usage.
3. It sends a notification that names [the next account](#the-next-account): *"work hit its weekly limit
   until Thu 22 Oct 17:00. Sign Claude Desktop in to home."*
4. When Claude Desktop is signed in to another account and every session on the Mac and on your
   hosts has ended its turn, it quits the app, moves the sessions, restarts the helpers on your hosts
   and reopens the app. A session that wrote in the last 30 s still counts as in its turn, and so
   does a session whose subagent is working. A turn that has written nothing for 15 min counts as
   ended. If sessions are still in a turn 30 min after the switch, `watch` moves them anyway:
   Claude Desktop asks before it quits while sessions run, and `watch` waits up to 15 min for you to
   answer Quit. If the app opens again before the move is done, `watch` counts the move as failed
   and tries again 5 minutes later, with the same wait for the turns. Leave the app closed until it
   reopens, or the retry quits it under you.
5. It resumes the sessions that stopped on the limit. Before reopening the app, it lists them in
   `~/.config/claude-relay/resume.json` and registers a one-time Claude Desktop scheduled task,
   already due, so the app runs it as it opens. The task sends each session `resume_prompt`, 10 at a
   time. It runs in Auto permission mode, because nobody opens it to approve the messages. If Auto
   mode is not available to the account, the run cannot send and the sessions stay stopped. Only the account the list is for keeps
   the task: a move removes it from the others. A session the task did not resume, for instance
   because you switched again first, goes into the next list too. If the task cannot
   be added (the account's `scheduled-tasks.json` cannot be read, or a write fails), the
   notification says to resume the sessions by hand from `~/.config/claude-relay/resume.json`. If
   `resume.json` itself cannot be written, no task is added and the notification names the sessions
   to resume by hand.
6. The terminal follows. Every pass, `watch` tells the Mac and every host which account Claude
   Desktop uses (its `accounts link` name). `claude-relay run` starts on that account, and a running
   session moves to it at the end of its current turn, resuming the same conversation. This holds
   whether you switched Claude Desktop by hand or because of a limit. If that account is exhausted
   or has no token on that machine, `run` uses another one. The first choice (`*` in
   `accounts list`) moves to it too, also when you link the account after the switch;
   `claude-relay use NAME` picks another one until the next switch. Shells that load `claude.env`, including
   the ones already open, export that account's token from their next prompt on
   ([Terminal, step 4](#4-every-claude-on-the-account-claude-desktop-uses)). Turn this off with
   `claude-relay config follow_desktop false`.

**What you still do:**

| When | What |
| ---- | ---- |
| Each switch | Sign Claude Desktop in to the account the notification names, and open the Code tab. |
| Once per account | `claude-relay accounts link NAME ACCOUNT_ID` (ids from `claude-relay desktop --list`). |
| Once per account per year | `claude setup-token`, then `claude-relay accounts add NAME` on each machine where you use the terminal or Claude Code's own login (the same token works on all of them). |
| Once | `claude-relay service install` (starts `watch` now and at every login). |
| Once per host, and after each upgrade | `claude-relay remote install HOST` (copies claude-relay and the account names there). |
| Once per machine | Start Claude through claude-relay: `alias claude='claude-relay run'` in your shell. |

```bash
claude-relay desktop --list                  # account ids
claude-relay accounts link work <id-1>       # name them
claude-relay accounts link home <id-2>
claude-relay accounts add work               # token from `claude setup-token`
claude-relay accounts add home
claude-relay remote add my-server
claude-relay remote install my-server        # then, on my-server: claude-relay accounts add work/home
claude-relay service install
claude-relay service status                  # running? last lines of the log
```

SSH hosts need nothing running, and `watch` needs nothing installed on them: the Mac sends the
script to `python3 -` over SSH. Install claude-relay on a host (`remote install`) to use
`claude-relay run` there. Tokens are never copied between machines.

A plain `claude` started without claude-relay uses Claude Code's own login, and `watch` switches
that login to the account Claude Desktop uses, on the Mac and on each host
([Terminal, step 4](#4-every-claude-on-the-account-claude-desktop-uses)). Each switch goes to the
log, and the first one for an account also to a notification. When a machine has no token for that
account, or the switch fails, `watch` says so once.

Errors from before `watch` started are ignored: it only knows which account they belong to from
the moment it sees Claude Desktop signed in. Rotating accounts automatically is exactly what
automated abuse systems look for; see the note at the top.

---

## SSH servers

There are two separate things, depending on how you use the server.

**You open Claude Code in a terminal on the server** (over SSH): install claude-relay **on the
server** with the script above, add your accounts there, and use `claude-relay run` as on your
Mac. Tokens are created on a computer with a browser (`claude setup-token`) and pasted into
`claude-relay accounts add` on the server.

**Claude Desktop runs sessions on the server** (sessions whose folder is on the server): Claude
Desktop starts a helper there with the credentials of the account that started it. Tell
claude-relay about the host once, on your Mac:

```bash
claude-relay remote add my-server    # a host name that works with plain `ssh my-server`
```

From then on, `claude-relay desktop` stops those helpers on each switch (Claude Desktop starts new
ones with the current account), and `claude-relay watch` keeps the host's exhausted accounts and
usage in sync with the Mac. Both also switch the host's own Claude Code login to the account Claude Desktop
uses, with the host's token (`claude-relay accounts add NAME` there). It needs key-based SSH login
(no password prompt). Running sessions on that host are interrupted, so let replies finish before
switching (`watch` waits for that on its own).

---

## Artifacts index

claude.ai keeps an artifact in the account that published it, and has no API to share it or to tell
whether it is shared. After Claude Desktop moves to another account, share the old account's artifacts
with the other accounts on claude.ai by hand. `watch` keeps the list for you:

- Each pass reads the artifacts published from Code-tab sessions (archived ones too; deleted sessions
  are left out) and gives each one the account Claude Desktop was signed in to when it was last
  updated. Artifacts from before `watch` started have no known owner and are not listed.
- It writes `~/.config/claude-relay/artifacts.html`: one tab per owning account with each artifact's
  link, title, date and state (pending or shared), the other accounts' emails with copy buttons (and
  an "All" button that copies them comma-separated), an "open all pending" button and, next to each
  pending artifact, a button that copies its link and the command that marks it shared.
- `watch` sends the list to each `remote` host, which writes the same page; marks made on a host come
  back to the Mac on the next pass. `artifacts shared` on a host needs 2.5.0 there
  (`claude-relay remote install <host>`).

```bash
claude-relay artifacts                                  # the page's path and the pending artifacts
claude-relay artifacts email great you@example.com      # the email shown for an account (set it on the Mac)
claude-relay artifacts shared https://claude.ai/...     # mark one artifact shared
claude-relay artifacts shared --all genesis             # mark every artifact of an account shared
```

### Which account has which artifact

`shared` is one mark per artifact and does not say with whom. When you have more than two accounts, record
it for each destination, on the Mac:

```bash
claude-relay artifacts pending --to great               # what this account still needs
claude-relay artifacts access LINK... --to great --state sent        # you shared these with it
claude-relay artifacts access LINK... --to great --state confirmed   # and it opened them
```

- `pending` lists the artifacts of sessions that are not archived and were active in the last 14 days, by the
  account that published them. `--closed` adds the others.
- `confirmed` turns into `recheck` when the artifact is updated after that. `legacy` means that only the old
  `shared` mark exists. `--state pending` puts an artifact back on the list.
- The account must be linked to a Claude Desktop account (`accounts link`). The records follow that account, so
  renaming it keeps them.
- These commands only record what you did: sharing is still by hand on claude.ai. The records are in
  `artifact-access.json`, which nothing can rebuild, so keep it in your backups.
- The [dashboard](#dashboard)'s Artifacts view does the same with checkboxes and one command to copy.

---

## Dashboard

```bash
claude-relay dashboard --open                 # write the page and open it
claude-relay dashboard --json                 # the same data, for a script
claude-relay dashboard --export ~/relay.html  # a redacted copy, to read on another device
```

One page, `~/.config/claude-relay/dashboard.html`, with four views. Each one opens with a sentence that answers
its question:

- **Timeline:** which account to use now, and [where to go](#the-next-account) if it stops. Each account has a lane, 7 days back and
  7 ahead: when it was signed in to Claude Desktop, which sessions stopped, until when it is blocked and when its
  week resets. Below it are what waits for you, with the next step, and each account in detail.
- **Sessions:** how many wait for you and how many are running. Choose a day, search, or filter by account,
  project, machine and state.
- **Artifacts:** how many the account in use, or the one you choose, still needs, in batches by the account that has
  to share them.
- **Usage:** the tokens of the last 14 days, by account, project, model, activity, origin or host, and what stood out.

It is a picture of the moment you ran the command: run it again to update it. The page never acts: it copies the
command, the email or the title you need, and you run or paste it.

The page is in English and in Brazilian Portuguese, and so is its copy for another device. It opens in the
browser's language, or in the one you set with `claude-relay config language pt-BR` (or `en`). The selector at the
top changes it at once, and the browser remembers what you chose there until that setting changes.

It only reads files that are already on this machine. It starts no `claude`, contacts no host, reads no
token and moves nothing, so it uses no tokens. The first run reads every Code-tab card, which can take a
while with thousands of sessions; the next ones read only what changed.

What it can and cannot know:

- **Usage** comes only from the status line of `claude-relay run`, on this machine and, through `watch`, on your
  SSH hosts. Claude Desktop does not report it, so an account used only there shows "not measured", which does not
  mean it is free. The age of a value is since it was first seen: a status line that repeats it does not renew it.
- **The account of a session** is the one with its newest activity. When several accounts hold the same
  copy, right after a move, it is the one signed in at the time ("likely"), or Unassigned.
- **When each account was signed in** comes from `watch`, which keeps the last 20 changes. While `watch` is stopped,
  the page says so and shows only what it last saw.
- **"Listed to resume"** says only that `watch` put the session in its resume list. It shows as resumed
  after a later reply that is not an error.
- **A session on a host** is read from Claude Desktop's local copy. When that copy is 10 minutes or more
  behind, its state is unknown.

The export leaves out titles, links, emails, paths and commands, and numbers the projects, hosts and
artifacts. It keeps the account names you chose.

---

## Token history

```bash
claude-relay observe refresh               # read what is new in the transcripts of the last 14 days
claude-relay observe report --days 7       # tokens by account, project, model, host and activity
claude-relay observe report --json         # the same, for a script
```

Claude Code writes the tokens of each request in its transcripts. `refresh` adds them up in
`~/.config/claude-relay/history.sqlite3`, and the dashboard's Usage view shows them for 24 hours, 7 and 14 days.
Only `refresh` counts the tokens in the transcripts. The first time it reads all of the last 14 days, which can take minutes
with many gigabytes; after that it goes on from where it stopped. It uses no tokens.

- **Each request counts once**, although Claude Code repeats it in the transcript. When the copies do not agree,
  the request is left out and counted apart.
- **The account is inferred** from when each one was signed in to Claude Desktop. It is "Unassigned" for the first
  30 minutes after a switch, before `watch` started, and for sessions outside Claude Desktop.
- **Hosts** are covered through the copies Claude Desktop keeps on this machine. Sessions started in a terminal on
  a host are not measured, and the report says how many sessions have subagents missing.
- **These are tokens, not a share of a subscription.** claude-relay does not turn one into the other.
- **Nothing of the conversation is kept:** only times, counts, the model, the session's id, the folder's name, the
  host and the kind of activity. Counts older than 14 days are deleted.

---

## Commands

| Command | What it does |
| ------- | ------------ |
| `claude-relay run [claude options]` | Start Claude Code with automatic failover. |
| `claude-relay accounts add NAME` | Store the token for an account (`--token-file PATH` to read it from a file). |
| `claude-relay accounts list` / `status` | Accounts, recorded usage and availability. `*` marks the first choice. |
| `claude-relay accounts remove NAME` | Forget an account and delete its token. |
| `claude-relay accounts link NAME ACCOUNT_ID` | Name a Claude Desktop account, so `watch` marks and names it. |
| `claude-relay use NAME` | Make an account the first choice: [the next account](#the-next-account) while it is free. |
| `claude-relay reset [NAME]` | Forget recorded usage and marks, so skipped accounts are tried again (on every machine, through `watch`). |
| `claude-relay config [KEY [VALUE]]` | Show or change settings. |
| `claude-relay remote add/remove/list HOST` | SSH hosts that `desktop` restarts and `watch` keeps in sync. |
| `claude-relay remote install HOST` | Copy claude-relay to `~/.local/bin` on the host, with the account names and Desktop links (not the tokens). |
| `claude-relay desktop [options]` | Move Code-tab sessions to the account Claude Desktop is signed into. |
| `claude-relay watch [--once] [--interval S]` | Follow usage limits and Claude Desktop account switches (see above). |
| `claude-relay artifacts [shared LINK \| shared --all NAME \| email NAME ADDRESS]` | Artifacts by owning account and whether they are shared (see [Artifacts index](#artifacts-index)). |
| `claude-relay artifacts access LINK... --to NAME --state sent\|confirmed\|pending` | Record what you shared with an account (see [Artifacts index](#artifacts-index)). |
| `claude-relay artifacts pending --to NAME [--closed]` | The artifacts an account still needs. |
| `claude-relay observe refresh` / `observe report [--days N] [--json]` | Count the tokens in this machine's transcripts (see [Token history](#token-history)). |
| `claude-relay dashboard [--open \| --json \| --export PATH]` | One page with accounts, sessions and artifacts, only by reading (see [Dashboard](#dashboard)). |
| `claude-relay service install/uninstall/status` | Run `watch` as a launchd agent (macOS). Log: `~/.config/claude-relay/watch.log`. |

`claude-relay desktop` options:

| Option | What it does |
| ------ | ------------ |
| `--list` | Account folders, how many sessions each has, which one is signed in. Changes nothing. |
| `--dry-run` | Show what would change without writing anything. |
| `--existing-cards-only` | Only sessions created in the Desktop Code tab (skip CLI / VS Code sessions). |
| `--quit` / `--reopen` | Quit Claude Desktop first / open it again when done. |
| `--remote HOST` / `--no-remotes` | Restart helpers on this host instead of the configured list / on none. |
| `--account UUID --org UUID` | Target this account instead of the detected one. |
| `--cards-dir`, `--projects-dir`, `--dest-root` | Other folders (testing or unusual setups). |
| `--ignore-running`, `--no-backup` | Testing only. |

---

## Settings

`claude-relay config` shows them; `claude-relay config KEY VALUE` changes one.

| Key | Default | Meaning |
| --- | ------- | ------- |
| `threshold` | `95` | Switch when the 5-hour or weekly window reaches this %. `100` = only when the limit is hit. |
| `continue_prompt` | `Continue exactly where you left off.` | Sent after a switch that interrupted a reply. |
| `cooldown_minutes` | `30` | How long to skip an account that hit its limit when its reset time is unknown. |
| `claude_bin` | `claude` | The Claude Code command to start. |
| `notify` | `true` | macOS notification when an account switch happens. |
| `follow_desktop` | `true` | `run` uses the account Claude Desktop uses (published by `watch`) and moves with it; `desktop` and `watch` point `claude.env` and Claude Code's own login at it. Off: claude-relay leaves the login as it is. |
| `desktop_backups` | `5` | How many copies of the card folder `desktop` keeps, counting the one it just made. It deletes the older ones. `0` = keep them all. |
| `language` | `auto` | The language the [dashboard](#dashboard) opens in: `en`, `pt-BR`, or `auto` for the browser's. The rest of claude-relay is in English. |
| `resume_prompt` | *(see `config`)* | What `watch`'s resume task sends to each session that stopped on the limit. |

Files live in `~/.config/claude-relay/` (or `$XDG_CONFIG_HOME/claude-relay`, or
`$CLAUDE_RELAY_HOME`).

---

## How it works

**Terminal failover** uses documented Claude Code features only:

- Each account's token is passed to Claude Code in `CLAUDE_CODE_OAUTH_TOKEN`, which takes priority
  over the `/login` credentials. `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are removed for that
  process, because they would take priority over the token.
- claude-relay adds, for that session only (`--settings`, nothing is written to your settings
  files), a status line that records `rate_limits` (5-hour and weekly usage and reset times) and
  three hooks: `SessionStart` (session id), `Stop` (end of a reply) and `StopFailure` (a reply
  failed on `rate_limit`, `billing_error` or `authentication_failed`).
- When a switch is needed, claude-relay stops Claude, starts it again with the next account and
  `--resume <session id>`, keeping your other options. Conversations are files under
  `~/.claude/projects` that belong to no account, so the history is intact.
- In `-p` mode Claude can exit before a hook finishes, so claude-relay also reads the failure from
  the session transcript.

**Claude Desktop** does not list transcripts directly. It keeps a small "card" per session, per
account, in
`~/Library/Application Support/Claude/claude-code-sessions/<accountId>/<orgId>/local_*.json`, each
pointing at a transcript through `cliSessionId`. `claude-relay desktop` reads the signed-in
account from Claude Desktop's own config (`lastKnownAccountUuid`; Claude Desktop does not update
`~/.claude.json`), backs up the card folder, copies cards from other accounts, and optionally
creates cards for CLI / VS Code transcripts. A card the account already has (same `sessionId`, or
the same `cliSessionId`) is replaced by a copy with newer activity (`lastActivityAt`, then
`latestUserFrameAt`), or archived when an equally recent copy is archived; the account's
`archived-sessions.idx` is kept in line with the cards. Sessions with a `deleted_<id>` marker in
the account are skipped. It
also adds the other accounts' recurring scheduled tasks to `scheduled-tasks.json` in the same
folder, without the record of their last run there. A recurring task the account already has gets
only the `permissionMode` (with its `permissionModeCarried`) and `useWorktree` it lacks, from the
newest file that has them; values it has are kept. The task prompts live in
`~/.claude/scheduled-tasks/<id>/SKILL.md` and are shared by all accounts.
Remote helpers live in `~/.claude/remote/` on each SSH host.

**`watch`** looks for turns that failed on the usage limit: transcript entries with
`"entrypoint": "claude-desktop"`, `"error": "rate_limit"` and `"quotaLimits": {"status": "rejected",
"resetsAt": …}` (verified with Claude Code 2.1.299). Temporary capacity errors are ignored, and so
are terminal sessions, which `claude-relay run` already handles. So is a `claude` that a session
started itself, such as `claude -p` from its Bash tool: it inherits the `claude-desktop` entrypoint
but not Claude Desktop's token, and signs in with that machine's own login. Its transcript starts
with `{"type": "derived-from", "sessions": [{"via": "subprocess", …}]}` (verified with Claude Code
2.1.330). Each error belongs to the account
that holds the session's newest card: a session that was running when Claude Desktop switched
accounts keeps the old account's token until it restarts, and only that account's card follows it.
With no card, or the same activity in two accounts, it belongs to the account Claude Desktop was
signed in to at that moment. Marks are merged between machines, and the later
reset wins. Each mark records when it was made (`since`). Each machine records when each account's
mark was last cleared (`cleared`). Marks older than the account's last clear are dropped. Marks from
before 2.2.2 have no `since` and count as older. Usage is merged too, one window at a time: the window
that resets later wins and, when both reset at the same time, the higher percentage, because usage
only grows until the reset. If it really goes down before that (a bigger plan, for example), the old
value stays until the reset or until `claude-relay reset NAME`. Each machine records when `reset` last
forgot an account's usage (`usage_cleared`), and what was measured up to then is dropped everywhere.

The Claude Desktop file format was worked out by observation and may change in any app update.

---

## Security

- Tokens are stored in the macOS Keychain (service `claude-relay`) or in files readable only by
  you. claude-relay only ever hands them to the Claude Code process it starts, through its
  environment. If your shells load `claude.env` (Terminal, step 4), every program started from
  those shells gets the token of the account Claude Desktop uses in `CLAUDE_CODE_OAUTH_TOKEN`, not
  only `claude`. Leave the line out if you run tools from that shell that you do not trust with it.
- `claude-relay accounts add` hides the token while you paste it, and on macOS the token is passed
  to the Keychain through standard input, so it never shows up in the process list.
- With `follow_desktop` on, `desktop` and `watch` write the token of the account Claude Desktop uses
  into Claude Code's own credentials store on each machine (see
  [Terminal, step 4](#4-every-claude-on-the-account-claude-desktop-uses)), so every `claude` there
  can use it. On macOS, claude-relay writes that Keychain item the way Claude Code does: through
  standard input while the command fits in 4032 characters, and as `security` arguments when it is
  longer. The item also holds your MCP servers' logins (`mcpOAuth`), so with several of them it is
  often longer. Then the whole item, that token and those logins, shows in the process list to any
  user of the Mac while that `security` command runs. Claude Code does the same each time it
  refreshes a login that long. Turn `follow_desktop` off if you do not want this.
- A token from `claude setup-token` can only make model requests and lasts one year. If one leaks,
  revoke it from your Claude account settings and run `claude-relay accounts remove`.
- `claude-relay desktop` backs up the whole card folder before writing and never modifies or
  deletes transcripts. On an APFS volume, the usual one on a Mac, the backup is a clone: it takes
  almost no space until cards change, although Finder and `du` show its full size.
- It keeps the 5 newest backups and deletes the older ones, also when `watch` starts it. Change the
  number with `claude-relay config desktop_backups N`; `0` keeps them all. To keep one backup for
  good, rename its folder: `desktop` only deletes folders with exactly the name it gives them.
- Undo: quit Claude Desktop, replace `claude-code-sessions` with a backup folder
  `claude-code-sessions_backup_<date>_<time>` (a second one in the same second ends in `_2`), reopen.
  Choose by the date and time in the name: every run makes a backup, so after a second run or a
  retry by `watch` the newest one already has the first run's changes. A folder that ends in
  `.partial` is a copy that was interrupted: do not restore it, you can delete it.

Claude Code deletes transcripts older than 30 days by default. To keep sessions longer, put this in
`~/.claude/settings.json` on each machine:

```json
{ "cleanupPeriodDays": 3650 }
```

---

## Troubleshooting

**Claude still says the limit was reached after a Desktop switch** — Sessions that run on an SSH
host use Claude Desktop's helper there. Add the host with `claude-relay remote add <host>` and run
`claude-relay desktop` again, or on the host run
`pkill -u "$USER" -f "$HOME/.claude/remote/(srv|ccd-cli)/"` with Claude Desktop closed.

**"Claude Desktop is still running"** — The app rewrites its session list when it exits. Use
`--quit`, or quit with **Cmd+Q** (closing the window only hides it).

**"Claude Desktop opened again … while the sessions were being copied"** — Something opened the
app while `desktop` was still writing, so it may have loaded part of the session list and none of
the copied scheduled tasks. Quit it with **Cmd+Q** and run `desktop` again; `watch` does this on
its own 5 minutes later.

**"Could not check whether Claude Desktop is running"** — `pgrep` is missing or failed, so
`desktop` cannot tell if the app is open and copies nothing. Quit Claude Desktop with **Cmd+Q**,
then run again with `--ignore-running` (without `--quit`).

**"… has no session folder yet. Open the Code tab …"** — Claude Desktop creates the folder for an
account the first time you open the Code tab with it.

**The plain `claude` command uses the wrong account** — Claude Desktop and the `claude` command
have separate logins. Load `claude.env` in your shells
([Terminal, step 4](#4-every-claude-on-the-account-claude-desktop-uses)) and use `claude-relay run`.
`claude-relay desktop` says, for the Mac and each host, whether a new shell uses Claude Desktop's
account. A shell opened before 2.6.0 does not check `claude.env` before its prompts: open it again.
`desktop` and `watch` also switch Claude Code's own login: check what they said about it on that
machine (below).

**"Claude Code's own login on HOST is not NAME's: this machine has no token for NAME"** — Add the
token there: `claude-relay accounts add NAME`. The next `watch` pass switches the login.

**"Could not switch Claude Code's own login on HOST to NAME (…)"** — The reason is in the
parentheses: a locked Keychain, a credentials store that is not JSON, a folder that cannot be
written. Fix it, or run `claude /login` there and sign in to NAME. claude-relay reads and writes the
login where Claude Code keeps it, in `$CLAUDE_CONFIG_DIR` when that is set: `service install` gives
`watch` the `CLAUDE_CONFIG_DIR` of the shell that runs it (after you set or change it, run
`service install` again), and on a host, `watch` sees it only if a non-interactive SSH command gets
it there (for zsh, `~/.zshenv`). If `claude auth status` still names another account after a switch,
check that variable and `$USER` there.

**"Claude Code's own login on HOST (`claude /login`) is X, not Y"** — Given only where claude-relay
does not switch the login: `follow_desktop` is off on that machine. That machine's `claude /login`
is another account than Claude Desktop's. Shells that load `claude.env` and `claude-relay run` use
Claude Desktop's account anyway. A `claude` started without a token from claude-relay uses X: a
cron job, or a shell that does not load `claude.env`. To change it, run `claude /login` on that
machine and sign in to Y, or turn `follow_desktop` on there. `watch` says this once for each
machine, and again only when the login or Claude Desktop's account changes. claude-relay reads the
login where Claude Code keeps it: `~/.claude.json`, or `$CLAUDE_CONFIG_DIR/.claude.json` when
`CLAUDE_CONFIG_DIR` is set.

**A `claude /login` was replaced** — With `follow_desktop` on, claude-relay replaces a login of
another account, an expired one and a `claude /logout`. It does not restore them: run
`claude /login` again after turning `follow_desktop` off.

**"Claude can't use thinking from another organization"** — The session was continued in another
account than the one that wrote its thinking. See **Thinking** under
[Claude Desktop: switching accounts](#claude-desktop-switching-accounts).

**An account is skipped although it has usage left** — `claude-relay accounts list` shows why and
until when. `claude-relay reset NAME` makes claude-relay try it again, on every machine `watch`
reaches. If the reason is "token rejected", add a new token with `claude-relay accounts add NAME`.
The usage may have been measured on another machine. On a host with 2.10.0 or older, `reset` does not
hold: type it on the Mac, and update the host with `claude-relay remote install HOST`. Until then, a
session left open there can bring the old usage back to every machine.

**No usage shown for an account** — Usage comes from Claude Code's status line, which only
receives it for Pro and Max subscriptions and only after the first reply. After a `reset`, an account
in use shows its usage again when the percentage changes. Usage measured on an SSH host arrives with
the next pass of `watch`.

---

## Upgrading from claude-session-restorer

This project used to be called `claude-session-restorer`. `brew upgrade` moves you to
`claude-relay` automatically, and the old command keeps working: `claude-session-restorer [options]`
runs `claude-relay desktop [options]`. Old links to the repository redirect here.

---

## Development

```bash
git clone https://github.com/guedesdiogo/claude-relay.git
cd claude-relay
python3 -m unittest discover -s tests -v
```

The tests run the real CLI against a temporary home folder and a fake `claude`
(`tests/fake_claude.py`) that calls the status line and hooks the way Claude Code does. They never
touch your real Claude data.

**Releasing:** bump `version` in `package.json` and `__version__` in `bin/claude-relay`, add a
`## x.y.z` section to `CHANGELOG.md`, and push to `main`. The
[release workflow](.github/workflows/release.yml) runs the tests, creates the tag and the GitHub
Release, publishes the npm package to GitHub Packages and renders the Homebrew formula. With a
`HOMEBREW_TAP_DEPLOY_KEY` secret (the private half of an SSH deploy key with write access on
`guedesdiogo/homebrew-tap`), it also updates the tap.

---

## Credits and license

- The Claude Desktop session list format and the original Windows tool:
  [sahol3/claude-code-session-restorer](https://github.com/sahol3/claude-code-session-restorer).
- claude-relay: [Diogo Guedes](https://github.com/guedesdiogo).

[MIT](LICENSE).
