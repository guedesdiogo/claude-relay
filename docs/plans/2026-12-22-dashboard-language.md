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

`dashboard_html` puts it in the page as JSON, in `<script type="application/json" id="texts">`, apart from the data.
In the script, one function reads it: `t(key, values)`.

- A value replaces `{name}`. It can be text, a number, which is written the way the language writes it, or an element
  made with `h()`, such as a link or a relative time. With an element the result is a list of children for `h()`;
  without one it is a string. So a sentence is always one key, and each language orders its words.
- A text with forms is chosen by the value `n`: `zero` when `n` is 0 and the form exists, else what
  `Intl.PluralRules` answers, else `other`. Portuguese needs `zero` because the rule gives it the singular
  ("0 sessão"), which reads badly. `PluralRules` also answers `many` for a million in Portuguese: that is `other`.
- A key is written whole, `t("view.usage")`, or with one value at its end, `` t(`view.${id}`) ``, so that a test can
  read the keys from the script. A key that is not in the table shows as the key, not as an empty page.

### Numbers and times

`Intl` with the page's language makes every number, percentage, compact count, date, relative time and list of
counts. Relative times are written out ("5 minutes ago", "há 5 minutos"): the short English forms end in a period,
which breaks the sentences. Under a minute has its own keys. Widths and `aria-valuenow` stay plain numbers.

### Which language

The first that applies:

1. what was chosen on the page, kept in the page's `localStorage` entry beside the pins and the filters;
2. the new setting `claude-relay config language en|pt-BR`, which the command writes into the page;
3. with the setting at `auto`, its default, the first of `navigator.languages` that is Portuguese or English;
4. English.

`localStorage` alone would not do: Claude Desktop, Safari and another browser each have their own, some browsers
drop it for files, and an export opens on another device. The setting alone would not do either: a click would last
only until the page is written again. With both, the page's choice is saved with the setting that was in force, and
it stops counting when the setting changes: otherwise `config language` would seem to do nothing. A saved value
that is not valid is ignored. Without `localStorage` the choice lasts until the page is closed.

`config language` accepts the three values in any letter case and saves them as written here. Any other is refused, and
nothing is saved. An invalid value written by hand in `config.json` counts as `auto`.

`<html lang>` and `<title>` start in the setting's language (English for `auto`), and the script corrects them. The
`noscript` line cannot know the language, so it shows both, each with its `lang`.

### Switching

The selector is a labelled `<select>` in the header, with each language named in itself. Its element is made once and
is never taken out of the page, so it keeps the focus. `draw()` fills everything else again: header, tabs, notices,
view and footer. The view is in the address and the filters are in `filters`, so both stay. The rows shown by
"Show 50 more", the open details and the artifacts picked stay too.

### Texts that Python writes

`dashboard_snapshot` and `--json` do not change. On the way to the page, after `redacted`, `page_data` replaces
each of these English sentences with `{"key", "values"}`, found by the English text of the table:

| Field | Keys |
|---|---|
| `accounts[].reason` | `reason.*` |
| `warnings[].detail` of `access_unreadable` and `history_unavailable` | `detail.*` |
| `usage[].coverage.notes[]` | `note.*` |

They are recognised by their text, not sent as codes from where they are born, because the most common one, the
reason of a mark, is already stored as text: in `state.json`, and by other versions on the hosts. A sentence that no
key fits shows as it is. A test runs the code that writes each sentence, so a change of wording there fails it.

The names Python makes stay as they are in the data, where filters and joins use them, and only their display is
translated: `unlinked 1a2b3c4d` (an account's own name has no spaces), `untitled`, the names of the sources and,
in the export, `Project 1`, `Host 1` and `Artifact 1`.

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
  table, and the check in Chrome marks every text of the table to find any that does not come from it.
- **The table adds about 25 KB to the page and to the file sent to the hosts.** Measured before the merge.
- **Rollback:** install the previous version. It ignores the setting and the saved choice.

## Acceptance criteria

- [ ] Every text of the four views, of the notices and of the export shows in the chosen language, with none left in
  the other one.
- [ ] Switching keeps the view, the filters, the focus, the rows shown and the open details, and sets `<html lang>`.
- [ ] The choice is still there after `claude-relay dashboard` runs again, and gives way to a later `config language`.
- [ ] With `auto`, a browser in Portuguese opens the page in Portuguese, and one in any other language in English.
- [ ] `--json` has the same keys and values as in 2.9.0 on the same data.
- [ ] The export leaks nothing in either language.
- [ ] No sideways scroll at 390 px in either language.
- [ ] The page still loads nothing and runs only its own script, by hash.

## Implementation plan

1. `bin/claude-relay`: `LANGUAGES`, `DASHBOARD_TEXTS`, `page_data`, `dashboard_html(snap, language)`, the script, the
   selector's style, and `language` in `DEFAULT_CONFIG`, `CONFIG_KEYS` and `cmd_config`.
2. `tests/test_language.py`, before the code it tests:
   - both languages of each key have the same values, and the same forms but for `zero`;
   - every key the script uses is in the table, every key in the table is used, and the keys that end in a value
     match the values Python writes (states, reasons, access states, activities, sources);
   - no text loose in the script: its strings with a space are commands or names in a short list;
   - the sentences Python writes are recognised, by running the code that writes them;
   - the export has no secret, and its policy still matches the script;
   - `config language`: each value, letter case, a refusal, a bad value by hand.
3. `README.md`, `CHANGELOG.md` under "Unreleased", and `CLAUDE.md`: "English only" gets its exception.

## Planned verification

- The whole suite, and `ast.parse(source, feature_version=(3, 8))`.
- `--json` from 2.9.0 and from this branch on the same synthetic home, compared.
- Headless Chrome at 1280 and 390 px, in both languages, with synthetic data that reaches every state, notice and
  empty list: the marked table described above, the switch by keyboard, `auto` with the browser in Portuguese and
  in French, the saved choice, the export, and sideways scroll.
