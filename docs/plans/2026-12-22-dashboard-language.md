# The dashboard in Brazilian Portuguese or English

**State:** asked for by the owner on 2026-12-22: "permita selecionar idioma (pt-br / eng)". One PR, no version bump.

## Problem

`claude-relay dashboard` writes a page only in English. Its texts are spread over the drawing code, and some come
ready from Python: why an account is blocked, why a file could not be read, the notes about the token history.
A redesign of the page starts right after this change, so the texts have to be easy to reuse and to add to.

## Goals and non-goals

**Goals:** every text a person reads on `dashboard.html` and on the `--export` copy exists in both languages; a
selector on the page switches at once; the choice survives the next `claude-relay dashboard`; `--json` stays as it
is.

**Non-goals, with the reason:**

- The command line, `watch`'s notifications and `artifacts.html`: they stay in English.
- The layout and the style, beyond placing the selector: they belong to the redesign.
- Commands, names of accounts, projects, hosts and models, session titles, emails and paths, and the text of an
  error from Python or SQLite: they are data, and show as they are.
- A third language. The table takes one more column, and nothing else is prepared for it.

## Proposed architecture

### The table and the lookup

`DASHBOARD_TEXTS`, in `bin/claude-relay` above `DASHBOARD_CSS`, holds every text. One key, both languages side by
side, in the order of `LANGUAGES = ("en", "pt-BR")`:

```python
"view.usage": ("Usage", "Uso"),
"session.active": ("active {when}", "última atividade {when}"),
"count.session": ({"one": "{n} session", "other": "{n} sessions"},
                  {"zero": "Nenhuma sessão", "one": "{n} sessão", "other": "{n} sessões"}),
```

`dashboard_html` puts it in the page as JSON, in `<script type="application/json" id="texts">`, apart from the data
and with the same escaping of `<`, `>` and `&`. In the script, one function reads it: `t(key, values)`.

- A value replaces `{name}`. It can be text, a number, which is written the way the language writes it, or an element
  made with `h()`, such as a link or a relative time. With an element the result is a list of children for `h()`;
  without one it is a string. So a sentence is always one key, and each language orders its words.
- A text with forms is chosen by the value `n`: `zero` when `n` is 0 and the form exists, else what
  `Intl.PluralRules` answers, else `other`. Portuguese needs `zero` because the rule gives it the singular
  ("0 sessão"), which reads badly. `PluralRules` also answers `many` for a million in Portuguese: that is `other`.
- A key is written whole, `t("view.usage")`, or with one value at its end, `` t(`view.${id}`) ``, so that a test can
  read the keys from the script. A key that is not in the table shows as the key, not as an empty page.

A key is `<where or what>.<which>`. The ones that end in a value have a prefix of their own, listed in the test
section below. The Portuguese follows these terms:

| English | Portuguese | English | Portuguese |
|---|---|---|---|
| account, session | conta, sessão | machine | máquina |
| limit, usage | limite, uso | transcript | transcrição |
| Needs attention | Precisa de atenção | status line | linha de status |
| blocked, paused, running | bloqueada, pausada, em andamento | resume, listed to resume | retomar, na lista para retomar |
| Unassigned | Conta não identificada | (likely) | (provável) |
| mark, marked shared | marca, marcado como compartilhado | pin | fixar |
| request | requisição | Dashboard (the page's title) | Painel |

"tokens", "artifacts", "cache", "shell", "cards", `watch` and the names of products and commands stay as they are.

### Numbers and times

`Intl` with the page's language makes every number, percentage, compact count, date, relative time and list of
counts. The thresholds of minutes, hours and days stay as they are.

- Relative times: `RelativeTimeFormat` with `numeric: "always"` and the long style ("5 minutes ago", "há 5 minutos"). The
  short English forms end in a period, which breaks the sentences. Under a minute has two keys, past and future.
- Lists of counts: `ListFormat` with `type: "unit"` ("3 running, 1 paused", "3 em andamento e 1 pausada").
- Widths and `aria-valuenow` stay plain numbers, and so do the numbers inside a sentence that comes from Python as
  text, such as a file's format.

### Which language

The first that applies:

1. what was chosen on the page, kept in the page's `localStorage` entry beside the pins and the filters;
2. the new setting `claude-relay config language en|pt-BR`, which `dashboard_html` writes in the page as
   `<html data-language="…">`, also as `auto`;
3. with the setting at `auto`, its default, the first of `navigator.languages` that is Portuguese or English;
4. English.

`localStorage` alone would not do: Claude Desktop, Safari and another browser each have their own, some browsers
drop it for files, and an export opens on another device. The setting alone would not do either: a click would last
only until the page is written again. With both, the entry gets `language: {"chosen": "en", "setting": "auto"}`: the
choice and the setting that was in force. It counts only while the setting is still that one: otherwise
`config language pt-BR` would seem to do nothing after a click on the page. Setting the same value again changes nothing.
`remember()`, which saves the pins and the filters, keeps the choice, and never saves a language that nobody chose. A
saved value that does not count is ignored, and leaves the entry the next time something is saved. Without
`localStorage` the choice lasts until the page is closed.

`config language` accepts the three values in any letter case and saves them as written here. Any other is refused with
"language must be auto, en or pt-BR.", and nothing is saved. An invalid value written by hand in `config.json` counts
as `auto`: `dashboard_html(snap, language)` gets the setting as it is and decides.

`<html lang>` and `<title>` start in the setting's language (English for `auto`), and the script corrects them. The
`noscript` line cannot know the language, so it shows both, each with its `lang`.

### Switching

The selector is a `<select>` with a visible label ("Language", "Idioma"), at the right end of the header, in the size of
the page's other controls. Its options are "English" and "Português (Brasil)", each with its `lang`, in both languages.

The skeleton of the page is made once: the header with the selector, the tabs, the notices, `main` and the footer. So
the selector is never taken out of the page, and keeps the focus. `draw()` fills the rest again: `<html lang>`, the
selector's label, the header's line, the tabs, the notices, the view (`show()`, which also sets the title) and the
footer. For that:

- The tables of the script (`STATES`, `HANDOFF`, `ACCESS`, …) keep only their classes and icons. Their texts are looked up
  when they are drawn.
- The view is in the address and the filters are in `filters`, so both stay, and so do the artifacts picked.
- How many rows a list shows moves from a local of `filtered` to an object by list id. Going to another view clears it,
  as today.
- `draw()` notes which `<details>` of the view are open and opens the same ones, by their order, which does not change.
- The notice of an old page is emptied before `age()`, which writes it.

### Texts that Python writes

`dashboard_snapshot` and `--json` do not change. On the way to the page, after `redacted`, `page_data(snap)` returns a
copy in which each of these English sentences is `{"key": …, "values": {…}}`:

| Field | English text in the table | Values |
|---|---|---|
| `accounts[].reason` | `block.limit` "hit its limit", `block.usage` "hit its usage limit", `block.weekly` "hit its weekly limit", `block.five_hour` "hit its 5-hour limit", `block.token` "token rejected", `block.billing` "billing problem" | none |
| | `block.window_5h` "5h window at {used}%", `block.window_7d` "7d window at {used}%" | `used` |
| `warnings[].detail` of `access_unreadable` and `history_unavailable` | `detail.version` "{path} is from another version of claude-relay (format {version})", `detail.unreadable` "{path} could not be read ({error})", `detail.format` "{path} is not in the format claude-relay writes", `detail.unusable` "{path} cannot be used: {error}", `detail.sqlite` "this Python has no sqlite3" | text, as they come |
| `usage[].coverage.notes[]` | `note.account`, `note.terminal`, `note.tokens`: the three `HISTORY_NOTES` | none |

`sentence(text, prefix)` finds it: the first key with that prefix whose English text, with each `{name}` as `(.+)`,
matches the whole sentence, new lines included. The values are the parts found, as text. A sentence that no key fits
stays a string. In the script, `said(x)` shows either form, and null is what it is today: the sentence's default.

They are recognised by their text, not sent as codes from where they are born, because the most common one, the
reason of a mark, is already stored as text: in `state.json`, and by other versions on the hosts.

The names Python makes stay as they are in the data. Commands, filters, option values and joins use the stored name;
one function per kind translates its display, and the search looks at what is displayed:

| Function | Translates |
|---|---|
| `accountName` | `unlinked <id>`: a real account's name has no space (`NAME_RE`) |
| `projectName`, `hostName`, `titleOf` | `Project N`, `Host N`, `Artifact N`, only in the export, where every one is made by Python |
| `hostName` | `local` |
| `titleOf` | `untitled`; an artifact really called that shows translated too, which does no harm |
| `t("source." + name)` | the six names of `sources[]` |

## Alternatives considered

- **Two dictionaries, one per language.** A missing key would then need a test to be found. Side by side it cannot
  happen, and a translation is read next to its original.
- **The table inside the script.** Python could not check it, and it needs two of its texts.
- **Two pages, one per language.** The selector would be a link that loses the pins and the filters, and an export
  would be two files.
- **A `str` subclass that carries its key.** It would change functions that `run` and `watch` use, and the reasons
  already stored would still need to be recognised by text.

## Risks and rollback

- **A text missing from the table.** The key shows in its place. Tests compare the keys used and the keys in the
  table, and the marked page (see the verification) shows any text that does not come from it.
- **The table makes the page and the file sent to the hosts larger**, by about 25 KB. The PR says by how much.
- **Rollback:** install the previous version. It ignores the setting and the saved choice.

## Acceptance criteria

- [ ] Every text of the four views, of the notices and of the export shows in the chosen language, with none left in
  the other one.
- [ ] Switching keeps the view, the filters, the focus, the rows shown and the open details, and sets `<html lang>`.
- [ ] The choice is still there after `claude-relay dashboard` runs again, and gives way when the setting changes to
  another value.
- [ ] With `auto`, a browser in Portuguese opens the page in Portuguese, and one in any other language in English.
- [ ] `--json` has the same keys and values as in 2.9.0 on the same data.
- [ ] The export leaks nothing in either language.
- [ ] No sideways scroll at 390 px in either language.
- [ ] The page still loads nothing and runs only its own script, by hash.

## Implementation plan

Each phase writes its tests first and ends with the whole suite green.

### Phase 1: the setting

- Modify `bin/claude-relay`: `LANGUAGES`; `"language": "auto"` in `DEFAULT_CONFIG`, and its line in `CONFIG_KEYS`; the check
  and the letter case in `cmd_config`.
- Create `tests/test_language.py`: each value in any letter case; an invalid one is refused and changes nothing.

### Phase 2: the texts and the page

- Modify `bin/claude-relay`:
  - add `DASHBOARD_TEXTS`, `sentence` and `page_data`;
  - `dashboard_html(snap, language)` writes `data-language`, `lang`, the title, both `noscript` lines and the `texts` block, and
    `cmd_dashboard` passes the setting;
  - `DASHBOARD_JS` gets `t`, `said`, the names' functions, the `Intl` formats, the choice of the language, the selector and
    `draw()`, and loses every text;
  - `DASHBOARD_CSS` gets the selector's line.
- Tests in `tests/test_language.py`:
  - For each key, both translations use the same `{name}`s and the same plural forms. `zero` is the exception: it is
    optional and may leave `{n}` out.
  - A key counts as used when the script has it whole, when it starts with a prefix the script uses with a value, when
    `page_data` can answer it (`block.`, `detail.`, `note.`) or when `dashboard_html` reads it. Every used key is in the
    table and every key of the table is used.
  - For each prefix used with a value, the keys are exactly the values the program can write. The test lists them, from
    a constant where there is one: views, session states and their reasons, account states, confidence, handoffs,
    access states, usage windows, sources and their states, measures, groups, activities and lists.
  - No loose text: every literal of the script that has a space or starts with a capital letter is in a list in the
    test, of commands, product names, class names and formats. A single lower-case word is left to the marked page.
  - `page_data`: each sentence of the table above, written by the code that writes it today; an unknown one stays as it
    is; the snapshot it gets does not change, and `--json` has the sentences in English.
  - The page, for each setting and for an invalid one written by hand: `lang`, `data-language`, the title, both
    `noscript` lines, and the script's hash in the policy.
  - The export, with the setting in each language, has none of the secrets of `test_the_export_is_redacted`.

### Phase 3: the documentation

- Modify `README.md`: a `language` row in Settings, default `auto`, and a paragraph in Dashboard.
- Modify `CHANGELOG.md`: `## Unreleased` above 2.9.0, with one line.
- Modify `CLAUDE.md`: "English only, except the texts of the dashboard, which are in English and Brazilian Portuguese
  (`DASHBOARD_TEXTS`)", and how to add one.

## Planned verification

| Check | Passes when |
|---|---|
| `python3 -m unittest discover -s tests -v` | all pass |
| `ast.parse` of `bin/claude-relay` with `feature_version=(3, 8)` | no error |
| `dashboard --json` of `git show 90902ef:bin/claude-relay` and of this branch, on the same synthetic homes and with the clock stopped | the outputs are the same, byte by byte |
| the size of the page and of `bin/claude-relay`, before and after | in the PR |

In headless Chrome, driven through its debugging protocol, on synthetic homes that reach every state, notice and empty
list of the page:

| Check | Passes when |
|---|---|
| The marked page: a copy whose texts are wrapped, each piece between two values, in `⟦ ⟧`. All views, and the export | what is left outside the marks in text nodes, `aria-label`, `title` and options is data, commands, punctuation or `Intl` |
| Switching with the keyboard in each view, with a filter set, 50 more rows shown and a detail open | the view, the filter, the rows and the detail stay, the focus is on the selector, `<html lang>` and the title change |
| `auto` with the browser in Portuguese, in English and in French | Portuguese, English, English |
| A choice, then the page written again; then the setting changed | the choice stays; then the setting wins |
| 1280 and 390 px, each view, both languages, and the export | no sideways scroll, and a look at the screenshots |
| The console and the network, throughout | no error, and no request but the file |
