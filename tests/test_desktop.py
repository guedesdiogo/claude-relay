"""End-to-end tests for `claude-relay desktop`: run the real CLI against a fake HOME directory."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "claude-relay"
SHIM = ROOT / "bin" / "claude-session-restorer"
CARDS_REL = Path("Library") / "Application Support" / "Claude" / "claude-code-sessions"
NOT_AN_ANCESTOR = 9999999  # above pid_max on macOS and Linux, so never a real process
TOKEN_W = "sk-ant-oat01-" + "w" * 95  # 108 characters, like a token from `claude setup-token`
TOKEN_H = "sk-ant-oat01-" + "h" * 95


class FakeHome:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="relay-desktop-"))
        self.cards = self.root / CARDS_REL
        self.projects = self.root / ".claude" / "projects" / "-Users-x-proj"
        self.cards.mkdir(parents=True)
        self.projects.mkdir(parents=True)
        self.bin = self.root / "fakebin"
        self.bin.mkdir()
        self.shell = "/bin/sh"  # `$SHELL -c` reads no startup file, so shells do not load claude.env
        self.config_dir = None  # CLAUDE_CONFIG_DIR, Claude Code's config folder; unset by default

    def shells_load_claude_env(self, home=None):
        """Shells like zsh, which reads ~/.zshenv in every shell, and a ~/.zshenv in `home` that loads
        claude-relay's claude.env, as the README says."""
        script = self.bin / "fake-zsh"
        script.write_text('#!/bin/sh\n[ -r "$HOME/.zshenv" ] && . "$HOME/.zshenv"\nexec /bin/sh "$@"\n')
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        self.shell = str(script)
        (home or self.root).joinpath(".zshenv").write_text(
            '[ -r "$HOME/.config/claude-relay/claude.env" ] && . "$HOME/.config/claude-relay/claude.env"\n')

    def add_account(self, name, token, desktop_account=None):
        path = self.root / f"token-{name}"
        path.write_text(token + "\n")
        r = self.relay("accounts", "add", name, "--token-file", str(path))
        assert r.returncode == 0, r.stdout + r.stderr
        if desktop_account:
            assert self.relay("accounts", "link", name, desktop_account).returncode == 0

    def claude_env(self, home=None):
        return (home or self.root) / ".config" / "claude-relay" / "claude.env"

    def login(self, account, org, home=None):
        """Claude Code's own login (`claude /login`), as it caches it in ~/.claude.json."""
        (home or self.root).joinpath(".claude.json").write_text(json.dumps(
            {"numStartups": 3, "oauthAccount": {"accountUuid": account, "organizationUuid": org,
                                                "emailAddress": "cli@example.com"}}))

    def desktop_login(self, account, filename="config.json", nested=False):
        data = {"lastKnownAccountUuid": account}
        if nested:
            data = {"accounts": {"state": data}}
        (self.cards.parent / filename).write_text(json.dumps(data))

    def add_card(self, account, org, cli_id, title="desk", last=None, **extra):
        d = self.cards / account / org
        d.mkdir(parents=True, exist_ok=True)
        card = dict({"sessionId": f"local_{cli_id}", "cliSessionId": cli_id, "model": "m-test",
                     "effort": "medium", "title": title}, **extra)
        if last is not None:
            card["lastActivityAt"] = last
        (d / f"{card['sessionId']}.json").write_text(json.dumps(card))
        return card

    def add_tasks(self, account, org, tasks, **extra):
        """Claude Desktop's per-account scheduled-tasks.json (format observed in October 2026)."""
        d = self.cards / account / org
        d.mkdir(parents=True, exist_ok=True)
        (d / "scheduled-tasks.json").write_text(json.dumps(dict({"scheduledTasks": tasks}, **extra)))

    def tasks_of(self, account, org):
        path = self.cards / account / org / "scheduled-tasks.json"
        return json.loads(path.read_text()) if path.exists() else None

    def add_transcript(self, cli_id, lines):
        (self.projects / f"{cli_id}.jsonl").write_text("\n".join(json.dumps(l) for l in lines) + "\n")

    def cards_of(self, account, org):
        d = self.cards / account / org
        return [json.loads(p.read_text()) for p in sorted(d.glob("local_*.json"))] if d.exists() else []

    def fake_ssh(self):
        log = self.root / "ssh.log"
        script = self.bin / "ssh"
        script.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return log

    def fake_desktop(self, pid, after_quit=1):
        """Fake pgrep, osascript and open: Claude Desktop runs as `pid` until osascript asks it to quit.
        After that, pgrep exits with `after_quit` (1: no match)."""
        log = self.root / "desktop.log"
        gone = self.root / "desktop-quit"
        scripts = {
            "pgrep": f"#!/bin/sh\necho \"pgrep $*\" >> '{log}'\n[ -e '{gone}' ] && exit {after_quit}\necho {pid}\n",
            "osascript": f"#!/bin/sh\necho \"osascript $*\" >> '{log}'\ntouch '{gone}'\n",
            "open": f"#!/bin/sh\necho \"open $*\" >> '{log}'\n",
        }
        for name, body in scripts.items():
            script = self.bin / name
            script.write_text(body)
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return log

    def break_pgrep(self, code):
        """Make the fake pgrep fail: it exits 2 on a syntax error and 3 on a fatal one (macOS and procps)."""
        script = self.bin / "pgrep"
        script.write_text(f"#!/bin/sh\necho \"pgrep $*\" >> '{self.root / 'desktop.log'}'\n"
                          f"echo 'pgrep: fake error' >&2\nexit {code}\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)

    def env(self, path=None):
        env = dict(os.environ, HOME=str(self.root), NO_COLOR="1", CLAUDE_RELAY_TOKEN_STORE="file",
                   CLAUDE_RELAY_NO_NOTIFY="1", SHELL=self.shell,
                   PATH=path or f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}")
        for k in ("XDG_CONFIG_HOME", "CLAUDE_RELAY_HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
                  "CLAUDE_RELAY_DESKTOP"):
            env.pop(k, None)
        if self.config_dir:
            env["CLAUDE_CONFIG_DIR"] = str(self.config_dir)
        return env

    def relay(self, *args, path=None):
        return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                              env=self.env(path))

    def run(self, *args):
        return self.relay("desktop", "--ignore-running", *args)

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.h = FakeHome()
        self.h.add_card("acctA", "orgA", "S1")
        self.h.add_transcript("S1", [{"type": "user", "cwd": "/Users/x/proj",
                                      "timestamp": "2026-10-01T10:00:00.123Z",
                                      "message": {"content": "hello there"}}])
        self.h.add_transcript("S2", [
            {"type": "user", "cwd": "/Users/x/proj", "timestamp": "2026-10-02T10:00:00Z",
             "message": {"content": [{"type": "text", "text": "build an api"}]}},
            {"type": "ai-title", "aiTitle": "Build API"},
        ])

    def tearDown(self):
        self.h.cleanup()

    def test_migrates_and_generates(self):
        self.h.login("acctB", "orgB")
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cards = self.h.cards_of("acctB", "orgB")
        self.assertEqual(sorted(c["cliSessionId"] for c in cards), ["S1", "S2"])
        gen = next(c for c in cards if c["cliSessionId"] == "S2")
        self.assertEqual(gen["title"], "Build API")
        self.assertEqual(gen["cwd"], "/Users/x/proj")
        self.assertEqual(gen["model"], "m-test")
        self.assertEqual(gen["createdAt"], 1790935200000)

    def test_idempotent(self):
        self.h.login("acctB", "orgB")
        self.h.run()
        self.h.run()
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)

    def test_round_trip_between_accounts(self):
        self.h.login("acctB", "orgB")
        self.h.run()
        self.h.add_card("acctB", "orgB", "S3", title="made in B")
        self.h.login("acctA", "orgA")
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ids = sorted(c["cliSessionId"] for c in self.h.cards_of("acctA", "orgA"))
        self.assertEqual(ids, ["S1", "S2", "S3"])

    def card(self, account, org, session_id):
        return next(c for c in self.h.cards_of(account, org) if c["sessionId"] == session_id)

    def test_newer_copy_replaces_the_card(self):
        # The session went on in B after it was archived in A: B's card is the one to keep, whole.
        self.h.add_card("acctA", "orgA", "S9", title="old title", last=100, completedTurns=4, prs=[],
                        error="usage limit", isArchived=True)
        newer = self.h.add_card("acctB", "orgB", "S9", title="renamed in B", last=200, completedTurns=9,
                                prs=[{"number": 7}], isArchived=False)
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.card("acctA", "orgA", "local_S9"), newer)
        self.assertEqual((self.h.cards / "acctA" / "orgA" / "local_S9.json").stat().st_mode & 0o777, 0o600)
        self.assertIn("Copied 0 card(s) from other accounts; updated 1 from a newer copy.", r.stdout)
        r = self.h.run("--existing-cards-only")
        self.assertIn("Copied 0 card(s) from other accounts.", r.stdout)

    def test_card_left_stale_by_older_versions_is_replaced(self):
        # Before 2.3.0 only lastActivityAt and the title were copied, so both copies can show the same
        # lastActivityAt; latestUserFrameAt still tells which one went on.
        self.h.add_card("acctA", "orgA", "S9", last=200, latestUserFrameAt=100, completedTurns=4)
        newer = self.h.add_card("acctB", "orgB", "S9", last=200, latestUserFrameAt=150, completedTurns=9)
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.card("acctA", "orgA", "local_S9"), newer)

    def test_archived_in_another_account_is_archived_here(self):
        # Archiving changes no timestamp, so both copies show the same activity.
        mine = self.h.add_card("acctA", "orgA", "S9", last=100, latestUserFrameAt=90, isArchived=False)
        self.h.add_card("acctB", "orgB", "S9", title="other title", last=100, latestUserFrameAt=90,
                        isArchived=True)
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.card("acctA", "orgA", "local_S9"), dict(mine, isArchived=True))
        self.assertIn("Copied 0 card(s) from other accounts; archived 1 archived in another account.",
                      r.stdout)
        r = self.h.run("--existing-cards-only")
        self.assertIn("Copied 0 card(s) from other accounts.", r.stdout)

    def test_newer_card_here_is_kept(self):
        # The session went on here after the other account archived or renamed its older copy.
        mine = self.h.add_card("acctA", "orgA", "S9", last=300, isArchived=False)
        self.h.add_card("acctB", "orgB", "S9", title="renamed in B", last=200, isArchived=True)
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.card("acctA", "orgA", "local_S9"), mine)
        self.assertIn("Copied 0 card(s) from other accounts.", r.stdout)

    def test_continuation_under_a_new_cli_session_replaces_the_card(self):
        # Claude Desktop can move a card to a new transcript; the card's sessionId stays the same.
        self.h.add_card("acctA", "orgA", "S9", sessionId="local_card", last=100)
        newer = self.h.add_card("acctB", "orgB", "S10", sessionId="local_card", last=200,
                                priorCliSessionIds=["S9"])
        for cli in ("S9", "S10"):
            self.h.add_transcript(cli, [{"type": "user", "cwd": "/Users/x/proj",
                                         "timestamp": "2026-10-03T10:00:00Z", "message": {"content": cli}}])
        self.h.desktop_login("acctA")
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cards = self.h.cards_of("acctA", "orgA")
        self.assertEqual(sorted(c["cliSessionId"] for c in cards), ["S1", "S10", "S2"])
        self.assertEqual(self.card("acctA", "orgA", "local_card"), newer)
        self.assertIn("updated 1 from a newer copy", r.stdout)

    def test_archive_index_follows_the_cards(self):
        # Claude Desktop also lists each account's archived cards in archived-sessions.idx (sorted).
        index = self.h.cards / "acctA" / "orgA" / "archived-sessions.idx"
        index.write_text(json.dumps({"v": 1, "archived": ["local_S0", "local_S8"]}))
        self.h.add_card("acctA", "orgA", "S8", last=100, isArchived=True)  # continued in B since
        self.h.add_card("acctB", "orgB", "S8", last=200, isArchived=False)
        self.h.add_card("acctA", "orgA", "S9", last=100)
        self.h.add_card("acctB", "orgB", "S9", last=100, isArchived=True)
        self.h.add_card("acctB", "orgB", "S7", last=50, isArchived=True)  # new here
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(index.read_text()), {"v": 1, "archived": ["local_S0", "local_S7", "local_S9"]})
        self.assertEqual(index.stat().st_mode & 0o777, 0o600)

    def test_archive_index_is_left_to_claude_desktop_when_missing_or_unreadable(self):
        self.h.add_card("acctB", "orgB", "S9", isArchived=True)
        self.h.desktop_login("acctA")
        index = self.h.cards / "acctA" / "orgA" / "archived-sessions.idx"
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(index.exists())
        index.write_text("{not json")
        self.h.add_card("acctB", "orgB", "S8", isArchived=True)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(index.read_text(), "{not json")

    def test_session_deleted_here_is_not_copied_back(self):
        # Deleting a session leaves deleted_<uuid> for its sessionId and deleted_<cliSessionId>.
        here = self.h.cards / "acctA" / "orgA"
        (here / "deleted_card1").write_text("1792094249469")
        (here / "deleted_S10").write_text("1792094249469")
        self.h.add_card("acctB", "orgB", "S9", sessionId="local_card1", last=500)
        self.h.add_card("acctB", "orgB", "S10", sessionId="local_card2", last=500)
        self.h.add_transcript("S10", [{"type": "user", "cwd": "/Users/x/proj",
                                       "timestamp": "2026-10-03T10:00:00Z", "message": {"content": "hi"}}])
        self.h.desktop_login("acctA")
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(c["cliSessionId"] for c in self.h.cards_of("acctA", "orgA")), ["S1", "S2"])
        self.assertIn("Copied 0 card(s) from other accounts.", r.stdout)

    def test_dry_run_counts_card_updates_without_writing(self):
        self.h.add_card("acctA", "orgA", "S8", last=100)
        self.h.add_card("acctB", "orgB", "S8", last=200)
        self.h.add_card("acctA", "orgA", "S9", last=100)
        self.h.add_card("acctB", "orgB", "S9", last=100, isArchived=True)
        before = self.h.cards_of("acctA", "orgA")
        self.h.desktop_login("acctA")
        r = self.h.run("--existing-cards-only", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Would copy 0 card(s) from other accounts; updated 1 from a newer copy; "
                      "archived 1 archived in another account.", r.stdout)
        self.assertEqual(self.h.cards_of("acctA", "orgA"), before)

    def watch_history(self, history):
        """`accounts link` names and the Claude Desktop accounts `watch` saw signed in, as [[epoch s, id]]."""
        cfg = self.h.root / ".config" / "claude-relay"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "config.json").write_text(json.dumps({"accounts": [
            {"name": "alpha", "desktop_account": "acctA"}, {"name": "beta", "desktop_account": "acctB"}]}))
        (cfg / "state.json").write_text(json.dumps({"watch": {"history": history}}))

    def test_artifacts_published_by_another_account_are_listed(self):
        # claude.ai keeps an artifact in the account that published it: signed in to B, a session
        # copied from A cannot open or update A's artifacts. Its updatedAt (ms) tells whose it is.
        self.watch_history([[1000, "acctA"], [2000, "acctB"]])
        art = lambda name, at: {"url": f"https://claude.ai/artifact/{name}", "title": name.title(),
                                "sourcePath": f"/tmp/{name}.html", "updatedAt": at}
        self.h.add_card("acctA", "orgA", "S7", title="weekly report", last=1600000,
                        publishedArtifacts=[art("froma", 1500000), art("early", 500000)])
        self.h.add_card("acctB", "orgB", "S8", title="mine", last=2600000, publishedArtifacts=[art("mine", 2500000)])
        self.h.add_card("acctB", "orgB", "S9", title="old", last=1600000, isArchived=True,
                        publishedArtifacts=[art("shelved", 1500000)])
        # An older copy here that the other account's newer card replaces.
        self.h.add_card("acctB", "orgB", "S6", title="went on in A", last=1000000)
        self.h.add_card("acctA", "orgA", "S6", title="went on in A", last=1700000,
                        publishedArtifacts=[art("updated", 1650000)])
        self.h.desktop_login("acctB")
        for args in (["--dry-run"], []):  # the dry run lists the card it would copy
            r = self.h.run("--existing-cards-only", *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("2 artifact(s) in 2 open session(s) were published by another account.", r.stdout)
            self.assertIn('alpha: "weekly report" · Froma · https://claude.ai/artifact/froma', r.stdout)
            self.assertIn('alpha: "went on in A" · Updated · https://claude.ai/artifact/updated', r.stdout)
            for left_out in ("artifact/mine", "artifact/shelved", "artifact/early"):
                self.assertNotIn(left_out, r.stdout)

    def test_artifacts_are_not_listed_without_watch_history(self):
        self.h.add_card("acctA", "orgA", "S7", last=1600000, publishedArtifacts=[
            {"url": "https://claude.ai/artifact/froma", "title": "Froma", "updatedAt": 1500000}])
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("artifact", r.stdout)

    def test_recurring_scheduled_tasks_follow_the_account(self):
        daily = {"id": "daily", "displayName": "Daily", "cronExpression": "30 8 * * *", "enabled": True,
                 "filePath": "/Users/x/.claude/scheduled-tasks/daily/SKILL.md", "createdAt": 100,
                 "cwd": "/Users/x/Repos", "permissionMode": "auto", "permissionModeCarried": True,
                 "lastRunAt": "2026-10-17T11:39:41.471Z", "lastScheduledFor": "2026-10-17T11:30:00.000Z",
                 "notifySessionId": "local_abc"}
        self.h.add_tasks("acctA", "orgA", [
            daily,
            {"id": "shared", "cronExpression": "0 9 * * 1", "enabled": True, "filePath": "/a/SKILL.md"},
            {"id": "once", "fireAt": 1792000000000, "enabled": True, "filePath": "/o/SKILL.md"},
            {"id": "claude-relay-resume", "fireAt": 1792000000000, "enabled": True, "filePath": "/r/SKILL.md"},
        ], recordedSkips={"daily": ["from A"]})
        self.h.add_tasks("acctC", "orgC", [dict(daily, cwd="/Users/x/used-last")])
        older = self.h.cards / "acctA" / "orgA" / "scheduled-tasks.json"
        os.utime(older, (1000, 1000))
        mine = {"id": "shared", "cronExpression": "0 18 * * 5", "enabled": False, "filePath": "/b/SKILL.md"}
        self.h.add_tasks("acctB", "orgB", [mine], recordedSkips={}, sundayAliasBoundaryStamped=True)
        self.h.desktop_login("acctB")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Copied 1 scheduled task(s) from other accounts.", r.stdout)
        data = self.h.tasks_of("acctB", "orgB")
        # The destination keeps its own tasks and fields; recurring tasks from other accounts are added
        # once each, without the bookkeeping of their last run there.
        self.assertEqual([t["id"] for t in data["scheduledTasks"]], ["shared", "daily"])
        self.assertEqual(data["scheduledTasks"][0], mine)
        copied = data["scheduledTasks"][1]
        for k in ("lastRunAt", "lastScheduledFor", "notifySessionId"):
            self.assertNotIn(k, copied)
        self.assertEqual(copied["cronExpression"], "30 8 * * *")
        self.assertEqual((copied["permissionMode"], copied["permissionModeCarried"]), ("auto", True))
        self.assertEqual(copied["cwd"], "/Users/x/used-last")  # the newest file wins
        self.assertEqual(data["recordedSkips"], {})
        self.assertIs(data["sundayAliasBoundaryStamped"], True)
        mode = (self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json").stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)  # as Claude Desktop writes it
        # The sources are left as they were.
        self.assertEqual(len(self.h.tasks_of("acctA", "orgA")["scheduledTasks"]), 4)
        r = self.h.run("--existing-cards-only")
        self.assertIn("Copied 0 scheduled task(s) from other accounts.", r.stdout)
        self.assertEqual(len(self.h.tasks_of("acctB", "orgB")["scheduledTasks"]), 2)

    def test_scheduled_tasks_file_is_created_and_dry_run_only_counts(self):
        self.h.add_tasks("acctA", "orgA", [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True}])
        self.h.login("acctB", "orgB")
        r = self.h.run("--dry-run")
        self.assertIn("Would copy 1 scheduled task(s) from other accounts.", r.stdout)
        self.assertIsNone(self.h.tasks_of("acctB", "orgB"))
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.h.tasks_of("acctB", "orgB"),
                         {"scheduledTasks": [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True}]})

    def test_existing_scheduled_task_gets_the_fields_it_lacks(self):
        self.h.add_tasks("acctA", "orgA", [
            {"id": "daily", "displayName": "Daily A", "cronExpression": "0 21 * * *", "enabled": True,
             "filePath": "/a/daily/SKILL.md", "cwd": "/Users/x/a", "permissionMode": "auto",
             "useWorktree": False, "lastRunAt": "2026-11-25T00:04:00.000Z"},
            {"id": "kept", "cronExpression": "0 9 * * *", "enabled": True, "filePath": "/a/kept/SKILL.md",
             "permissionMode": "auto", "permissionModeCarried": True, "useWorktree": False},
            {"id": "once", "fireAt": 1792000000000, "enabled": True, "permissionMode": "auto"},
            {"id": "claude-relay-resume", "fireAt": 1792000000000, "enabled": True,
             "permissionMode": "auto", "permissionModeCarried": True},
        ])
        # The destination's old copies: "daily" has no mode and no worktree setting, "kept" has a mode.
        daily = {"id": "daily", "displayName": "Daily B", "cronExpression": "30 8 * * *", "enabled": False,
                 "filePath": "/b/daily/SKILL.md", "cwd": "/Users/x/b", "permissionMode": None,
                 "lastRunAt": "2026-11-24T11:30:00.000Z"}
        kept = {"id": "kept", "cronExpression": "0 9 * * *", "enabled": True, "filePath": "/b/kept/SKILL.md",
                "permissionMode": "default", "useWorktree": None}
        once = {"id": "once", "fireAt": 1792000000000, "enabled": True}
        resume = {"id": "claude-relay-resume", "fireAt": 1792000000000, "enabled": True}
        self.h.add_tasks("acctB", "orgB", [daily, kept, once, resume], recordedSkips={"daily": ["B"]})
        self.h.desktop_login("acctB")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Copied 0 scheduled task(s) from other accounts.", r.stdout)
        self.assertIn("Filled missing fields in 2 scheduled task(s) from other accounts.", r.stdout)
        data = self.h.tasks_of("acctB", "orgB")
        # Only the missing fields are filled; the schedule, the switch, the folder, the prompt and the
        # record of the last run stay the destination's.
        self.assertEqual(data["scheduledTasks"], [
            dict(daily, permissionMode="auto", useWorktree=False),
            # A mode that is set stays, and does not become a carried one.
            dict(kept, useWorktree=False),
            once,
            resume,
        ])
        self.assertEqual(data["recordedSkips"], {"daily": ["B"]})
        path = self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        # Nothing left to fill: the file is not written again.
        os.utime(path, (1000, 1000))
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Filled", r.stdout)
        self.assertEqual(path.stat().st_mtime, 1000)

    def test_missing_task_fields_come_from_the_newest_copy(self):
        # acctC's file is newer but sorts after acctA's by path.
        self.h.add_tasks("acctA", "orgA", [
            {"id": "daily", "cronExpression": "0 21 * * *", "enabled": True,
             "permissionMode": "acceptEdits", "permissionModeCarried": True, "useWorktree": True},
            {"id": "set", "cronExpression": "0 9 * * *", "enabled": True,
             "permissionMode": "acceptEdits", "useWorktree": False},
        ])
        self.h.add_tasks("acctC", "orgC", [
            {"id": "daily", "cronExpression": "0 21 * * *", "enabled": True, "permissionMode": "auto"},
            {"id": "set", "cronExpression": "0 9 * * *", "enabled": True, "permissionMode": "auto",
             "useWorktree": False},
        ])
        os.utime(self.h.cards / "acctA" / "orgA" / "scheduled-tasks.json", (1000, 1000))
        os.utime(self.h.cards / "acctC" / "orgC" / "scheduled-tasks.json", (2000, 2000))
        self.h.add_tasks("acctB", "orgB", [
            {"id": "daily", "cronExpression": "0 21 * * *", "enabled": True},
            {"id": "set", "cronExpression": "0 9 * * *", "enabled": True, "useWorktree": True},
        ])
        self.h.desktop_login("acctB")
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Filled missing fields in 2 scheduled task(s) from other accounts.", r.stdout)
        self.assertEqual(self.h.tasks_of("acctB", "orgB")["scheduledTasks"], [
            # The mode comes from the newest copy, without the older copy's carried flag; the older
            # copy gives the field the newest one lacks.
            {"id": "daily", "cronExpression": "0 21 * * *", "enabled": True, "permissionMode": "auto",
             "useWorktree": True},
            # A field the destination has keeps its value, whatever the other copies say.
            {"id": "set", "cronExpression": "0 9 * * *", "enabled": True, "useWorktree": True,
             "permissionMode": "auto"},
        ])

    def test_dry_run_only_counts_the_fields_it_would_fill(self):
        self.h.add_tasks("acctA", "orgA", [{"id": "daily", "cronExpression": "0 21 * * *", "enabled": True,
                                            "permissionMode": "auto"}])
        self.h.add_tasks("acctB", "orgB", [{"id": "daily", "cronExpression": "0 21 * * *", "enabled": True}])
        path = self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json"
        before = path.read_text()
        self.h.desktop_login("acctB")
        r = self.h.run("--existing-cards-only", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Would fill missing fields in 1 scheduled task(s) from other accounts.", r.stdout)
        self.assertEqual(path.read_text(), before)

    def test_unreadable_scheduled_tasks_file_is_left_alone(self):
        self.h.add_tasks("acctA", "orgA", [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True,
                                            "permissionMode": "auto"}])
        path = self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json"
        path.parent.mkdir(parents=True)
        self.h.desktop_login("acctB")
        for content in ("{not json", '{"scheduledTasks": {"daily": {}}}'):
            with self.subTest(content=content):
                path.write_text(content)
                r = self.h.run("--existing-cards-only")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("Could not read", r.stdout)
                self.assertEqual(path.read_text(), content)

    def test_existing_cards_only(self):
        self.h.login("acctB", "orgB")
        self.h.run("--existing-cards-only")
        self.assertEqual([c["cliSessionId"] for c in self.h.cards_of("acctB", "orgB")], ["S1"])

    def test_dry_run_writes_nothing(self):
        self.h.login("acctB", "orgB")
        r = self.h.run("--dry-run")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])
        self.assertFalse(list(self.h.cards.parent.glob("claude-code-sessions_backup_*")))

    def test_backups_do_not_collide(self):
        self.h.login("acctB", "orgB")
        self.h.run()
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(list(self.h.cards.parent.glob("claude-code-sessions_backup_*"))), 2)

    def test_list(self):
        self.h.login("acctA", "orgA")
        r = self.h.run("--list")
        self.assertEqual(r.returncode, 0)
        self.assertIn("acctA/orgA: 1 card(s)  <- logged in", r.stdout)

    def test_missing_login(self):
        r = self.h.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Could not read the logged-in account", r.stdout)

    def test_desktop_account_wins_over_cli_login(self):
        self.h.login("acctA", "orgA")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Detected from     : ", r.stdout)
        self.assertEqual([c["cliSessionId"] for c in self.h.cards_of("acctB", "orgB")], ["S1"])
        self.assertIn("acctB/orgB: 1 card(s)  <- logged in", self.h.run("--list").stdout)
        self.assertIn("Claude Code's own login on this machine (`claude /login`) is cli@example.com, not acctB, "
                      "the account Claude Desktop uses.", r.stdout)
        # Without claude-relay accounts the terminal is not claude-relay's: no claude.env, no note about it.
        self.assertFalse(self.h.claude_env().exists())
        self.assertNotIn("claude.env", r.stdout)

    def test_no_login_note_when_the_login_is_the_desktop_account(self):
        self.h.login("acctB", "orgB")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Claude Code's own login", r.stdout)

    def use_config_dir(self):
        """CLAUDE_CONFIG_DIR set: Claude Code 2.1.312 then keeps its login in $CLAUDE_CONFIG_DIR/.claude.json
        and does not read ~/.claude.json."""
        self.h.config_dir = self.h.root / "claude-config"
        self.h.config_dir.mkdir()
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)

    def test_login_note_reads_claude_config_dir(self):
        self.use_config_dir()
        self.h.login("acctB", "orgB")  # a ~/.claude.json Claude Code no longer reads
        self.h.login("acctA", "orgA", home=self.h.config_dir)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Claude Code's own login on this machine (`claude /login`) is cli@example.com, not acctB",
                      r.stdout)

    def test_no_login_note_from_a_home_file_claude_config_dir_replaces(self):
        self.use_config_dir()
        self.h.login("acctA", "orgA")
        self.h.login("acctB", "orgB", home=self.h.config_dir)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Claude Code's own login", r.stdout)

    def test_account_from_claude_config_dir_without_desktop(self):
        self.h.config_dir = self.h.root / "claude-config"
        self.h.config_dir.mkdir()
        self.h.login("acctA", "orgA", home=self.h.config_dir)
        r = self.h.run("--list")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("acctA/orgA: 1 card(s)  <- logged in", r.stdout)

    def test_shells_use_the_desktop_account(self):
        self.h.login("acctA", "orgA")  # the `claude` login is another account; the shells' token wins over it
        self.h.add_account("work", TOKEN_W, "acctB")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        self.h.shells_load_claude_env()
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("`claude` started from a shell on this machine uses work, like Claude Desktop.", r.stdout)
        # A `claude` that gets no token, outside these shells, still uses the login: say so.
        self.assertIn("Claude Code's own login on this machine (`claude /login`) is cli@example.com, not work, "
                      "the account Claude Desktop uses.", r.stdout)
        env_file = self.h.claude_env()
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
        self.assertIn("uses work, the account Claude Desktop uses", env_file.read_text())
        self.assertNotIn(TOKEN_W, env_file.read_text())  # read from the token store as each shell starts
        shell = subprocess.run([self.h.shell, "-c", 'printf %s "$CLAUDE_CODE_OAUTH_TOKEN"'],
                               capture_output=True, text=True, env=self.h.env())
        self.assertEqual(shell.stdout, TOKEN_W)
        self.assertNotIn(TOKEN_W, r.stdout + r.stderr)

    def test_shells_that_do_not_use_the_desktop_account_are_named(self):
        self.h.add_account("work", TOKEN_W, "acctB")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("shells on this machine do not load ~/.config/claude-relay/claude.env", r.stdout)
        self.assertIn("[ -r ~/.config/claude-relay/claude.env ] && . ~/.config/claude-relay/claude.env", r.stdout)

        self.h.shells_load_claude_env()
        with open(self.h.root / ".zshenv", "a") as f:
            f.write("export CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-fixed\n")
        r = self.h.run("--existing-cards-only")
        self.assertIn("set CLAUDE_CODE_OAUTH_TOKEN again after it", r.stdout)

        self.h.shells_load_claude_env()
        (self.h.root / ".config" / "claude-relay" / "tokens" / "work").unlink()
        r = self.h.run("--existing-cards-only")
        self.assertIn("there is no token for work on this machine", r.stdout)
        self.assertIn("claude-relay accounts add work", r.stdout)

    def test_desktop_account_not_linked_leaves_shells_on_their_own_login(self):
        self.h.add_account("work", TOKEN_W, "acctA")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        self.h.shells_load_claude_env()
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("claude-relay accounts link NAME acctB", r.stdout)
        shell = subprocess.run([self.h.shell, "-c", 'printf %s "${CLAUDE_CODE_OAUTH_TOKEN-unset}"'],
                               capture_output=True, text=True, env=self.h.env())
        self.assertEqual(shell.stdout, "unset")  # not work's token, which is another account

    def test_turning_follow_desktop_off_removes_claude_env(self):
        self.h.add_account("work", TOKEN_W, "acctB")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        self.assertEqual(self.h.run("--existing-cards-only").returncode, 0)
        self.assertTrue(self.h.claude_env().exists())
        self.assertEqual(self.h.relay("config", "follow_desktop", "false").returncode, 0)
        self.assertEqual(self.h.relay("watch", "--once").returncode, 0)
        self.assertFalse(self.h.claude_env().exists())  # shells go back to their own login

    def test_dry_run_leaves_claude_env_alone(self):
        self.h.add_account("work", TOKEN_W, "acctB")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run("--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.h.claude_env().exists())

    def shell_env(self, **extra):
        return dict(self.h.env(), RELAY_PY=sys.executable, RELAY_CLI=str(CLI), **extra)

    def test_open_shells_follow_a_switch_at_their_next_prompt(self):
        self.h.add_account("work", TOKEN_W, "acctA")
        self.h.add_account("home", TOKEN_H, "acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        # Each line is read at the shell's prompt, so the prompt hooks run between lines. The
        # PROMPT_COMMAND set first shows what a prompt theme placed after the check sees in $?.
        hooks = {"bash": 'PROMPT_COMMAND=\'printf "seen=%s\\n" "$?"\'\n',
                 "zsh": ""}
        shown = {"bash": 'printf "hooks=%s\\n" "$PROMPT_COMMAND"\n',
                 "zsh": 'printf "hooks=%s\\n" "${(j:,:)precmd_functions}"\n'}
        args = {"bash": ["--noprofile", "--norc", "-i"], "zsh": ["-f", "-i"]}
        shells = [(n, shutil.which(n)) for n in ("bash", "zsh") if shutil.which(n)]
        self.assertTrue(shells)
        for name, path in shells:
            with self.subTest(shell=name):
                self.h.desktop_login("acctA")
                self.assertEqual(self.h.run("--existing-cards-only").returncode, 0)
                self.h.desktop_login("acctB")
                script = (hooks[name]
                          + '. "$HOME/.config/claude-relay/claude.env"\n'
                          + '. "$HOME/.config/claude-relay/claude.env"\n'
                          + shown[name]
                          + 'printf "before=%s\\n" "${CLAUDE_CODE_OAUTH_TOKEN-unset}"\n'
                          + '"$RELAY_PY" "$RELAY_CLI" desktop --ignore-running --existing-cards-only >/dev/null 2>&1\n'
                          + 'printf "after=%s %s\\n" "${CLAUDE_CODE_OAUTH_TOKEN-unset}" "$CLAUDE_RELAY_DESKTOP"\n'
                          + 'false\n'
                          + 'printf "done\\n"\n')
                r = subprocess.run([path, *args[name]], input=script, capture_output=True, text=True,
                                   env=self.shell_env(), timeout=120)
                if name == "bash":
                    self.assertIn('hooks=_claude_relay_env_check;printf "seen=%s\\n" "$?"\n', r.stdout)
                    self.assertIn("seen=1\n", r.stdout)  # the check keeps $? for what runs after it
                else:
                    self.assertIn("hooks=_claude_relay_env_check\n", r.stdout)
                self.assertIn(f"before={TOKEN_W}\n", r.stdout)
                self.assertIn(f"after={TOKEN_H} home\n", r.stdout)
                self.assertIn("done\n", r.stdout)

    def test_open_shell_gets_a_token_added_after_it_started(self):
        self.h.add_account("work", TOKEN_W, "acctA")
        self.assertEqual(self.h.relay("accounts", "link", "home", "acctB").returncode, 0)  # no token yet
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        self.assertEqual(self.h.run("--existing-cards-only").returncode, 0)
        token_file = self.h.root / "token-home"
        token_file.write_text(TOKEN_H + "\n")
        script = ('. "$HOME/.config/claude-relay/claude.env"\n'
                  'printf "before=%s\\n" "${CLAUDE_CODE_OAUTH_TOKEN-unset}"\n'
                  '_claude_relay_env_check\n'
                  'printf "same=%s\\n" "${CLAUDE_CODE_OAUTH_TOKEN-unset}"\n'
                  '"$RELAY_PY" "$RELAY_CLI" accounts add home --token-file "$TOKEN_FILE" >/dev/null 2>&1\n'
                  '"$RELAY_PY" "$RELAY_CLI" desktop --ignore-running --existing-cards-only >/dev/null 2>&1\n'
                  '_claude_relay_env_check\n'
                  'printf "after=%s %s\\n" "${CLAUDE_CODE_OAUTH_TOKEN-unset}" "$CLAUDE_RELAY_DESKTOP"\n'
                  'printf "left=%s\\n" "${_claude_relay_env_status-none}"\n')
        r = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True,
                           env=self.shell_env(TOKEN_FILE=str(token_file)), timeout=120)
        self.assertEqual(r.stdout, f"before=unset\nsame=unset\nafter={TOKEN_H} home\nleft=none\n", r.stderr)

    def test_only_a_token_the_keychain_does_not_have_counts_as_missing(self):
        self.assertEqual(self.h.relay("accounts", "link", "home", "acctB").returncode, 0)
        config = self.h.root / ".config" / "claude-relay" / "config.json"
        cfg = json.loads(config.read_text())
        for acc in cfg["accounts"]:
            acc["store"] = "keychain"
        config.write_text(json.dumps(cfg))
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        fake = self.h.bin / "security"
        # 44 is errSecItemNotFound. 36 (a locked Keychain) or any other error says nothing about the
        # token, so open shells must not be sent to reload claude.env without one.
        for code, missing in ((36, False), (44, True), (0, False)):
            with self.subTest(exit=code):
                fake.write_text(f"#!/bin/sh\nexit {code}\n")
                fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
                self.assertEqual(self.h.run("--existing-cards-only").returncode, 0)
                first = self.h.claude_env().read_text().split("\n", 1)[0]
                self.assertIn("uses home, the account Claude Desktop uses", first)
                self.assertEqual("once this machine has its token" in first, missing, first)

    def test_shells_that_are_not_interactive_install_no_check(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("no bash")
        self.h.add_account("work", TOKEN_W, "acctA")
        self.h.desktop_login("acctA")
        (self.h.cards / "acctA" / "orgA").mkdir(parents=True, exist_ok=True)
        self.assertEqual(self.h.run("--existing-cards-only").returncode, 0)
        r = subprocess.run([bash, "--noprofile", "--norc", "-c",
                            '. "$HOME/.config/claude-relay/claude.env"; printf %s "${PROMPT_COMMAND-unset}"'],
                           capture_output=True, text=True, env=self.shell_env())
        self.assertEqual(r.stdout, "unset", r.stderr)

    def test_desktop_account_nested_key_and_other_file(self):
        self.h.desktop_login("acctB", filename="claude_desktop_config.json", nested=True)
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)

    def test_desktop_account_without_folder_asks_to_open_code_tab(self):
        self.h.login("acctA", "orgA")
        self.h.desktop_login("acctB")
        r = self.h.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Open the Code tab", r.stdout)

    def test_explicit_account(self):
        r = self.h.run("--account", "acctZ", "--org", "orgZ")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.h.cards_of("acctZ", "orgZ")), 2)

    def test_restarts_helpers_on_configured_hosts(self):
        log = self.h.fake_ssh()
        self.assertEqual(self.h.relay("remote", "add", "devbox").returncode, 0)
        self.h.login("acctB", "orgB")
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Restarted Claude Desktop's helpers on devbox", r.stdout)
        sent = log.read_text()
        self.assertIn("devbox", sent)
        self.assertIn(".claude/remote/(srv|ccd-cli)/", sent)
        r = self.h.run("--no-remotes")
        self.assertNotIn("devbox", r.stdout)

    def test_running_check_sees_desktop_above_this_process(self):
        # macOS pgrep leaves out its own ancestors unless given -a, so from a Code-tab shell
        # (a descendant of Claude Desktop) a plain `pgrep -x Claude` never saw the app.
        log = self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.h.add_tasks("acctA", "orgA", [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True}])
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"Claude Desktop is still running (PID {NOT_AN_ANCESTOR})", r.stdout)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])
        self.assertIsNone(self.h.tasks_of("acctB", "orgB"))
        expected = "pgrep -a -x Claude" if sys.platform == "darwin" else "pgrep -x Claude"
        self.assertIn(expected, log.read_text().splitlines())

    def test_quit_from_a_terminal(self):
        log = self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop", "--quit")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('osascript -e quit app "Claude"', log.read_text())
        self.assertNotIn("inside Claude Desktop", r.stdout)
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)

    def test_quit_from_inside_desktop_warns(self):
        # The test runner stands in for Claude Desktop: it is an ancestor of the CLI it starts.
        log = self.h.fake_desktop(os.getpid())
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop", "--quit")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"running inside Claude Desktop (PID {os.getpid()})", r.stdout)
        self.assertIn("Run it from Terminal.app", r.stdout)
        self.assertIn('osascript -e quit app "Claude"', log.read_text())
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)

    def quit_with_ssh_doing(self, script):
        """`desktop --quit --reopen` with one host whose ssh first runs `script` on this machine, as
        if done while the helpers restart."""
        log = self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.assertEqual(self.h.relay("remote", "add", "devbox").returncode, 0)
        ssh = self.h.bin / "ssh"
        ssh.write_text(f"#!/bin/sh\n{script}\nexit 0\n")
        ssh.chmod(ssh.stat().st_mode | stat.S_IEXEC)
        self.h.login("acctB", "orgB")
        return log, self.h.relay("desktop", "--quit", "--reopen")

    def test_desktop_opened_during_the_copy_is_reported(self):
        log, r = self.quit_with_ssh_doing(f"rm -f '{self.h.root / 'desktop-quit'}'")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"Claude Desktop opened again (PID {NOT_AN_ANCESTOR}) while the sessions were being copied",
                      r.stdout)
        self.assertIn("Quit it with Cmd+Q and run again.", r.stdout)
        self.assertNotIn("Done.", r.stdout)
        self.assertNotIn("open -a", log.read_text())  # it is open already
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)  # the copy itself went through

    def test_check_after_the_copy_fails_closed_when_pgrep_errors(self):
        broken = self.h.bin / "pgrep"
        log, r = self.quit_with_ssh_doing(f"printf '#!/bin/sh\\nexit 3\\n' > '{broken}'")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("Could not check that Claude Desktop stayed closed while the sessions were being copied "
                      "(pgrep exited with code 3)", r.stdout)
        self.assertIn("If it is open, quit it with Cmd+Q and run again.", r.stdout)
        self.assertNotIn("open -a", log.read_text())

    def test_running_check_fails_closed_when_pgrep_errors(self):
        self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.h.login("acctB", "orgB")
        for code in (2, 3):
            with self.subTest(code=code):
                self.h.break_pgrep(code)
                r = self.h.relay("desktop")
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("Could not check whether Claude Desktop is running "
                              f"(pgrep exited with code {code}: pgrep: fake error)", r.stdout)
                self.assertIn("run again with --ignore-running.", r.stdout)
                self.assertEqual(self.h.cards_of("acctB", "orgB"), [])
                self.assertFalse(list(self.h.cards.parent.glob("claude-code-sessions_backup_*")))

    def test_running_check_fails_closed_without_pgrep(self):
        self.h.fake_desktop(NOT_AN_ANCESTOR)
        (self.h.bin / "pgrep").unlink()
        self.h.login("acctB", "orgB")
        # Only fakebin: with no PATH at all, Python would fall back to /bin:/usr/bin and the real pgrep.
        r = self.h.relay("desktop", path=str(self.h.bin))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("Could not check whether Claude Desktop is running (could not run pgrep", r.stdout)
        self.assertIn("run again with --ignore-running.", r.stdout)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def test_overrides_do_not_need_the_running_check(self):
        self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.h.break_pgrep(2)
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dest = self.h.root / "dest"
        r = self.h.relay("desktop", "--dest-root", str(dest))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(list(dest.glob("local_*.json"))), 2)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])
        r = self.h.relay("desktop", "--ignore-running")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.h.cards_of("acctB", "orgB")), 2)

    def test_quit_does_not_act_without_a_running_check(self):
        log = self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.h.break_pgrep(2)
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop", "--quit", "--reopen")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("Could not check whether Claude Desktop is running", r.stdout)
        self.assertIn("run again with --ignore-running instead of --quit.", r.stdout)
        self.assertNotIn("osascript", log.read_text())
        self.assertNotIn("open ", log.read_text())
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def test_quit_is_not_confirmed_by_a_failed_check(self):
        # pgrep sees the app, osascript asks it to quit, then pgrep fails: that is not "it quit".
        log = self.h.fake_desktop(NOT_AN_ANCESTOR, after_quit=3)
        self.h.login("acctB", "orgB")
        r = self.h.relay("desktop", "--quit", "--reopen")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("Could not check whether Claude Desktop is running (pgrep exited with code 3)",
                      r.stdout)
        self.assertIn('osascript -e quit app "Claude"', log.read_text())
        self.assertNotIn("open ", log.read_text())
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def test_compat_command(self):
        self.h.login("acctA", "orgA")
        r = subprocess.run([sys.executable, str(SHIM), "--ignore-running", "--list"], capture_output=True,
                           text=True, env=self.h.env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("now `claude-relay desktop`", r.stderr)
        self.assertIn("acctA/orgA: 1 card(s)  <- logged in", r.stdout)


if __name__ == "__main__":
    unittest.main()
