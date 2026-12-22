# claude-relay

- One Python file, `bin/claude-relay`, standard library only, Python 3.8+. English only, except the texts
  of the dashboard, which are in English and Brazilian Portuguese, side by side in `DASHBOARD_TEXTS`.
- A text of the dashboard is a line there, `"key": (English, Portuguese)`, and the script shows it with `t("key", {name: value})`.
  A sentence Python writes in English stays in English in `--json`; `page_data` sends it to the page as a key.
- Tests: `python3 -m unittest discover -s tests -v`. They run the real CLI against a temporary HOME
  with fakes for `claude`, `ssh`, `pgrep`, `osascript`, `open` and `launchctl`.
- Release: bump `version` in `package.json` and `__version__` in `bin/claude-relay`, add a section to
  `CHANGELOG.md`, merge to `main`; the release workflow does the rest.
- No kanban: plans go in `docs/plans/`, PRs have no issue, and a PR merges under the prumo merge
  conditions. The gate's warnings (`aviso=` lines in `prumo/portao`) do not hold it (prumo D56).
  With the repo variable `PRUMO_AUTOMERGE` at `ligado`, the gate does the merge itself (prumo D59).
  A merge that bumps the version publishes the release (`release.yml`). The gate treats
  `package.json` as a protected path, so it leaves that PR to a session, unless the owner added
  `ordem-do-owner` after its last push. A PR with `merge:manual` needs the owner's order in the turn.
