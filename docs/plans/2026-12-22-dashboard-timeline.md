# The dashboard as a timeline

**State:** direction C of three, chosen by the owner on 2026-12-22 on a page with working mockups, and approved
for building the same day, with its four views drawn. One PR, no version bump: the owner asks
for the release. It starts from the language change (`2026-12-22-dashboard-language.md`).

## Problem

The page of 2.9.0 answers its questions, but slowly. The owner's words: "I find the UI/UX too simple, I want something
better developed, usability first, but premium in design too". What the critique found, on data the size of the owner's:

| Question | Today |
|---|---|
| Which account do I use now, and where do I go if it stops? | Three sentences inside the third of five equal cards, below six notices. Nothing says where to go |
| When does each blocked account come back? | A time inside the text of each card, to be compared by hand |
| What stopped and needs me? | The same explanation three times, then a list that repeats them among 16 that went on |
| What does the destination account still need? | Only the publisher can share, so the work goes by publisher. The view does not say so |
| Where did the tokens go? | Six equal tables, with no days and no comparison |

## Goals and non-goals

**Goals:** each view opens with one sentence that answers its question, and with a board that shows the answer; what waits
for a person comes right after, with its next step; everything the page of 2.9.0 says is still there; it works with the
keyboard, without colour, at 390 px, in light and dark, and in both languages.

**Conditions kept:** one static file; nothing from the network; only its own style and script, by hash; the page never acts,
it copies commands. The dashboard starts no `claude`, contacts no host, reads no token and makes no request. A value that is
not known stays unknown, and each value keeps its age. `--json` keeps every field it has.

**Non-goals, with the reason:**

- How many limit resets an account has left: not approved. A lane has room for one more fact.
- The account `watch` suggests and the one `run` picks: both follow the configured order, not the usage, so they can name
  another account than the page. Aligning them changes what those commands do: a separate PR.
- Reading the transcripts when the page is written: only `observe refresh` does it.
- `artifacts.html` and the command line.

## The four views

| View | The sentence | The board | Below |
|---|---|---|---|
| `#overview`, Timeline | Which account to use, and the next one | One lane per account, 7 days back and 7 ahead: signed in, stops, blocked until, the week's reset | Waiting for you, by next step; Coming up; The last 7 days; each account in detail; machines and sources |
| `#sessions` | How many wait for you, how many run | Sessions by the day of their last activity, over 15 days. A day is a filter | Search, filters, states with counts, and the rows: pinned, waiting for you, running now, then by day |
| `#artifacts` | How many the destination still needs | One bar per destination: recorded as delivered, and to deliver | Batches by publisher, with checkboxes, and one command for what was ticked |
| `#usage` | The total and its change | 14 blocks of 24 hours, one row per part, all at the same scale | What stood out, what this does not say, and the table |

### Which account the sentence names

`answer()`, in the script, from `accounts[]`:

1. No account: how to add one.
2. Claude Desktop's account is not known (`is_desktop` is false everywhere): the account `claude-relay run` would start with.
3. `watch` stopped (`is_desktop` is null): the last account seen, and the command that checks the service.
4. The account in use is not blocked, or it is marked blocked but answered later (`answered_at`): stay. The second case says
   so and gives `claude-relay reset`.
5. Its token was rejected: stay. That stops only `claude-relay run`, because Claude Desktop answers with its own login. The
   sentence says so and gives `claude-relay accounts add`.
6. It is blocked: go to the next one, or, with none free, which one is back first.

The next one is the first configured account with no block: measured ones first, the least used week first, then the ones
not measured, then the ones whose token was rejected. The lanes follow the same order, after the account in use, and end with the blocked ones by return time.

### Lanes

- Positions come from `generated_at`; relative times come from the reader's clock, as today.
- The account in use ends at `watch`'s last report when `watch` stopped, not at now.
- A stop whose account is not known gets a lane of its own, "Unassigned". An account that was signed in and is in no
  other lane gets one too.
- A block longer than 7 days runs to the edge, with its return time written.
- Each lane has the same facts as text for a screen reader.

## New data

Two fields in the snapshot, so also in `--json`. Nothing else in it changes.

```json
"sign_ins": [{"account": "work", "from": "…Z", "to": "…Z"}, {"account": "home", "from": "…Z", "to": null}],
"usage_days": {"to": "…Z",
               "totals": {"requests": [14 numbers], "input": […], "output": […], "cache_read": […], "cache_write": […]},
               "by": {"account": [{"key": "work", "requests": [14 numbers], …}], "project": […], "model": […],
                      "host": […], "activity": […], "origin": […]},
               "coverage": {"unassigned": [14 numbers], "conflicts": […], "partial_sessions": […]}}
```

**`sign_ins`** comes from `watch`'s record in state.json, the one the snapshot already reads, oldest first. `watch` keeps the
last 20 changes. `to` is null while the account is still signed in, and `watch`'s last report when `watch` stopped. Names go
through `account_label`, and neighbours with the same name become one.

**`usage_days`** is 14 blocks of 24 hours, the oldest first, and null without a history. They end at the last
`observe refresh`, not at now: what came later was not read, and a block that ends at now would show it as zero and spoil the
comparison with the week before. `usage_reports` already gives the totals of any number of days, so a block is the report of
`n` days less the one of `n - 1`: the blocks add up to the period by construction, with the same rules for conflicts, accounts
and activities, and with no other query to keep in step.

**The export** (`--export`) builds both from a list of fields, as the rest: `sign_ins` with the account names it already keeps, and
`usage_days` with the project and host names replaced by the same numbers as in the other fields.

## The page

- `DASHBOARD_CSS` and `DASHBOARD_JS` are replaced; `h`, `t`, `said`, `speak`, `when`, the names' functions, the selector and the
  saved entry stay. Pins, language and the filters that still have a control are kept. The day chosen is never saved.
- The frame is made once and `draw()` fills it. A view that filters draws again only its rows. `again()` keeps the focus on the
  same control, or on the one now in its place.
- Icons are paths in `ICONS`, drawn with `createElementNS`. Sizes are set with `style.setProperty`, which the policy allows.
- What has no `by_destination` (no Claude Desktop, or an access file that cannot be read) shows the artifacts by publisher
  with the old mark, as today. The export has no checkboxes, links, emails or commands.
- Every text is in `DASHBOARD_TEXTS`, in both languages. Keys the new page does not use leave the table.

## Alternatives considered

- **Direction A, the answer and what needs you.** The owner's first choice, then changed for this one.
- **Direction B, a list of accounts beside the details.** Strong for one account at a time, weak for comparing them.
- **Blocks that end at now, with the part not read marked.** It needs a third state in every number, and the last
  day is never comparable.
- **The sign-ins from the history database.** They go only as far as the last refresh, and without a history there is none.

## Risks and rollback

- **More code in one file:** the script goes from 33.5 to 59 KB and the style from 6.2 to 20.5 KB. The program goes from
  299 to 351 KB.
- **A state the mockups never had.** The homes in the verification reach each one.
- **Rollback:** install the previous version. It ignores what the new page saved.

## Acceptance criteria

- [ ] The four views as approved, in both languages, light and dark, at 1280 and 390 px, with no sideways scroll.
- [ ] Everything 2.9.0 shows is still there: both usage windows with their age, what a new terminal and `run` use, a mark on
  an account that answers and its `reset`, the machines, the sources, the warnings, and records of any state for an artifact.
- [ ] Text contrast of 4.5:1 or more; every control has a name, works with the keyboard and shows its focus; nothing is said by
  colour alone; no motion when the system asks for less.
- [ ] `--json` has the same fields and values as before, plus the two new ones.
- [ ] The export leaks nothing in either language.
- [ ] 300 sessions and 500 artifacts: a filter draws in under 100 ms.
- [ ] Nothing is fetched, and nothing but its own script runs.

## Implementation plan

1. **The data**, tests first: `sign_in_spans` and `usage_days`, `dashboard_snapshot` and `redacted`. Tests in `test_dashboard.py` and
   `test_history.py`: `watch` running and stopped; two neighbours with one name; an account that is not linked; a request in each
   of three blocks, one that is seconds ahead, one that does not add up; the blocks add up to each period in every group; a
   refresh two days old; no history; the export's names.
2. **The frame, the texts and the timeline.**
3. **Sessions, artifacts and usage.**
4. **The table without unused keys**, and `test_language.py`: the new prefixes, commands, class names and icons.
5. **`README.md`**, **`CHANGELOG.md`** under "Unreleased".

## Planned verification

| Check | Passes when |
|---|---|
| `python3 -m unittest discover -s tests -v`, and `ast.parse` with `feature_version=(3, 8)` | all pass |
| `dashboard --json` before and after, same homes, clock stopped | equal once the two new fields are removed |
| Homes: empty, one account, no Claude Desktop, no history, a history read days ago, `watch` stopped, a mark on an account that answers, a rejected token, no access file, every account blocked, a block of 10 days, 300 sessions with 500 artifacts. Page and export | no script error, no "undefined", no "null", no sideways scroll |
| Contrast, names, target sizes and 40 Tab steps, by script, light and dark | none below the limits |
| Each control with the keyboard; the language changed in each view | the focus, the filters and the open rows stay |
| The owner's data on this Mac, in Chrome and Safari | a look at each view; no capture is kept |
