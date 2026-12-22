"""Tests for `claude-relay dashboard`: run the real CLI against a fake HOME, and check that it only reads."""
import base64
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import unittest

from test_relay import CLI, load_module
from test_watch import WatchHome, ended_turn, iso, limit_entry, reply_entry, request_entry, tool_use_entry, user_entry

relay = load_module()
DAY = 86400
PASSIVE = ("ssh", "security", "claude", "osascript", "open", "xdg-open", "pgrep", "launchctl", "ps", "pkill")


def epoch(text):
    return relay.to_epoch_ms(text, 0) / 1000


class DashHome(WatchHome):
    """A home whose external commands only log that they were called."""

    def __init__(self):
        super().__init__()
        self.now = time.time()
        self.calls = self.root / "calls.log"
        for name in PASSIVE:
            script = self.bin / name
            script.write_text(f"#!/bin/sh\necho \"{name} $*\" >> '{self.calls}'\n")
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
        self.relay_home = self.root / ".config" / "claude-relay"
        self.extra_env["CLAUDE_RELAY_CLAUDE_BIN"] = str(self.bin / "claude")

    def called(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def config(self, *names, **extra):
        self.write("config.json", dict({"accounts": [
            {"name": n, "store": "keychain", "desktop_account": f"acct-{n}"} for n in names]}, **extra))

    def write(self, name, data):
        self.relay_home.mkdir(parents=True, exist_ok=True)
        (self.relay_home / name).write_text(data if isinstance(data, str) else json.dumps(data))

    def session(self, account, cli, age=3600, **extra):
        """A Code-tab card in `account`, last active `age` seconds ago."""
        return self.add_card(f"acct-{account}", "org", cli, last=int((self.now - age) * 1000),
                             **dict({"originCwd": f"/Users/x/{cli}-repo", "isArchived": False}, **extra))

    def watch_state(self, desktop, history=None, **extra):
        watch = dict({"history": history or [[self.now - 20 * DAY, f"acct-{desktop}"]],
                      "since": {"local": self.now - 20}, "pending": []}, **extra.pop("watch", {}))
        self.write("state.json", dict({"active": desktop, "usage": {}, "exhausted": {}, "cleared": {},
                                       "desktop": desktop, "desktop_at": self.now - 20, "watch": watch}, **extra))

    def snapshot(self):
        r = self.relay("dashboard", "--json")
        if r.returncode or not r.stdout.startswith("{"):
            raise AssertionError(r.stdout + r.stderr)
        return json.loads(r.stdout)

    def digest(self):
        """Every file but the ones the dashboard derives, by content and mtime."""
        derived = {"cards-index.json", "dashboard.html", ".lock", "calls.log"}
        return {str(p.relative_to(self.root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file() and p.name not in derived}


class DashboardCase(unittest.TestCase):
    def setUp(self):
        self.h = DashHome()
        self.now = self.h.now

    def tearDown(self):
        self.h.cleanup()

    def sessions(self):
        return {s["short"]: s for s in self.h.snapshot()["sessions"]}


class AccountTests(DashboardCase):
    def test_empty_home(self):
        snap = self.h.snapshot()
        self.assertEqual((snap["schema_version"], snap["accounts"], snap["sessions"], snap["handoffs"]), (1, [], [], []))
        self.assertIsNone(snap["usage"])
        self.assertEqual({s["name"]: s["status"] for s in snap["sources"]}["state"], "missing")
        r = self.h.relay("dashboard")
        self.assertEqual(r.returncode, 0, r.stderr)
        page = self.h.relay_home / "dashboard.html"
        self.assertIn(str(page), r.stdout)
        self.assertEqual(page.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.h.called(), [])

    def test_desktop_next_terminal_and_status(self):
        self.h.config("work", "home", "lab", "spare")
        resets = int(self.now + 2 * DAY)
        self.h.watch_state("work", active="home", usage={
            "home": {"updated": self.now - 60, "five_hour": {"used": 12.0, "resets_at": resets, "at": self.now - 60},
                     "seven_day": {"used": 40.0, "resets_at": resets, "at": self.now - 9 * 3600}},
            "lab": {"updated": self.now - 5 * DAY, "seven_day": {"used": 97.0, "resets_at": int(self.now - 60)}},
        }, exhausted={"work": {"until": self.now + DAY, "reason": "hit its weekly limit", "since": self.now - 60}})
        acc = {a["name"]: a for a in self.h.snapshot()["accounts"]}
        self.assertEqual({n: a["is_desktop"] for n, a in acc.items()},
                         {"work": True, "home": False, "lab": False, "spare": False})
        # Claude Desktop's account is blocked, so `run` would start on the active one.
        self.assertEqual([n for n, a in acc.items() if a["is_next_run"]], ["home"])
        self.assertEqual([n for n, a in acc.items() if a["is_shell"]], ["work"])  # plain `claude` follows it anyway
        self.assertEqual({n: a["status"] for n, a in acc.items()},
                         {"work": "blocked", "home": "available", "lab": "unknown", "spare": "unknown"})
        self.assertEqual(acc["work"]["reason"], "hit its weekly limit")
        self.assertAlmostEqual(epoch(acc["work"]["until"]), self.now + DAY, delta=1)
        five, seven = acc["home"]["windows"]["five_hour"], acc["home"]["windows"]["seven_day"]
        self.assertEqual((five["used"], seven["used"], seven["precision"]), (12.0, 40.0, "window"))
        self.assertAlmostEqual(epoch(seven["observed_at"]), self.now - 9 * 3600, delta=2)  # not the 5-hour one's age
        lab = acc["lab"]["windows"]["seven_day"]  # it has reset since: 97% says nothing about now
        self.assertEqual((lab["state"], lab["used"], lab["precision"]), ("reset", None, "shared"))
        self.assertEqual(acc["spare"]["windows"]["seven_day"]["state"], "never")
        self.assertEqual(self.h.called(), [])  # the store is the Keychain: no token was asked for

    def limited(self, *sessions):
        """The snapshot's `work` account and attention: Claude Desktop is on it, marked at its weekly limit two days
        ago. `sessions`: (card's account, cliSessionId, age, transcript)."""
        self.h.config("work", "home")
        self.h.watch_state("work", exhausted={"work": {"until": self.now + DAY, "reason": "hit its weekly limit",
                                                       "since": self.now - 2 * DAY}})
        for account, cli, age, entries in sessions:
            self.h.session(account, cli, age=age)
            self.h.transcript(cli, entries, age=age)
        before = (self.h.relay_home / "state.json").read_bytes()
        snap = self.h.snapshot()
        self.assertEqual((self.h.relay_home / "state.json").read_bytes(), before)
        acc = {a["name"]: a for a in snap["accounts"]}
        # Only the page knows better: `run` still skips the account while the mark holds.
        self.assertEqual((acc["work"]["status"], acc["home"]["is_next_run"]), ("blocked", True))
        return acc["work"]["answered_at"], "account_blocked" in [a["kind"] for a in snap["attention"]]

    def test_a_reply_after_the_mark_shows_the_account_still_answers(self):
        answered, asks = self.limited(("work", "s1", 60, ended_turn(self.now - 60)))
        self.assertAlmostEqual(epoch(answered), self.now - 62, delta=1)  # the reply, not the end of its turn
        self.assertFalse(asks)

    def test_a_mark_stands_without_a_reply_that_proves_otherwise(self):
        n = self.now
        limit = limit_entry(n - 300, int(n + DAY))
        said = dict(reply_entry(n - 60), message={"model": "<synthetic>", "content": "No response requested."})
        for name, sessions in {
            "no session": [],
            "a reply from before it": [("work", "s1", 3 * DAY, ended_turn(n - 3 * DAY))],
            "one already on its way": [("work", "s1", 2 * DAY - 30, ended_turn(n - 2 * DAY + 30))],
            "stopped again on the same window": [("work", "s1", 3600, ended_turn(n - 3600)), ("work", "s2", 300, [limit])],
            "Claude Code's own line": [("work", "s1", 60, [limit, user_entry(n - 90), said])],
            "an account that is only inferred": [("work", "s1", 60, ended_turn(n - 60)), ("home", "s1", 60, ended_turn(n - 60))],
        }.items():
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                self.assertEqual(self.limited(*sessions), (None, True))

    def test_a_rejected_token_still_asks_for_attention(self):
        # Claude Desktop answers with a login of its own, which says nothing about claude-relay's token.
        self.h.config("work")
        self.h.watch_state("work", exhausted={"work": {"until": self.now + DAY / 2, "reason": relay.TOKEN_REJECTED,
                                                       "since": self.now - DAY / 2}})
        self.h.session("work", "s1", age=60)
        self.h.transcript("s1", ended_turn(self.now - 60), age=60)
        snap = self.h.snapshot()
        self.assertIsNone(snap["accounts"][0]["answered_at"])
        self.assertIn("account_blocked", [a["kind"] for a in snap["attention"]])

    def test_a_window_at_the_threshold_blocks_whatever_answered(self):
        self.h.config("work")
        self.h.watch_state("work", exhausted={"work": {"until": self.now + DAY, "since": self.now - 2 * DAY}},
                           usage={"work": {"updated": self.now - 60, "seven_day": {
                               "used": 97.0, "resets_at": int(self.now + DAY), "at": self.now - 60}}})
        self.h.session("work", "s1", age=60)
        self.h.transcript("s1", ended_turn(self.now - 60), age=60)
        snap = self.h.snapshot()
        self.assertIsNone(snap["accounts"][0]["answered_at"])
        self.assertIn("account_blocked", [a["kind"] for a in snap["attention"]])

    def test_a_stopped_watch_makes_the_desktop_account_unknown(self):
        self.h.config("work", "home")
        self.h.watch_state("work", desktop_at=self.now - 3 * 3600)
        snap = self.h.snapshot()
        self.assertEqual({a["name"]: a["is_desktop"] for a in snap["accounts"]}, {"work": None, "home": False})
        self.assertIn("watch_stale", [w["code"] for w in snap["warnings"]])
        self.assertIn("watch_stale", [a["kind"] for a in snap["attention"]])

    def test_an_unlinked_desktop_account_is_still_the_current_one(self):
        self.h.config("work")
        self.h.watch_state("work")
        state = json.loads((self.h.relay_home / "state.json").read_text())
        self.h.write("state.json", dict(state, desktop="acct-new"))  # `watch` publishes the id when it has no name
        acc = {a["name"]: a for a in self.h.snapshot()["accounts"]}
        self.assertEqual({n: (a["is_desktop"], a["configured"]) for n, a in acc.items()},
                         {"work": (False, True), "unlinked acct-new": (True, False)})

    def test_an_account_linked_after_the_last_pass_is_the_current_one(self):
        self.h.config("work", "home")
        self.h.watch_state("work")
        state = json.loads((self.h.relay_home / "state.json").read_text())
        self.h.write("state.json", dict(state, desktop="acct-home"))  # it had no name when `watch` published it
        acc = {a["name"]: a for a in self.h.snapshot()["accounts"]}
        self.assertEqual({n: a["is_desktop"] for n, a in acc.items()}, {"work": False, "home": True})
        # A terminal and `run` follow it only after the next pass.
        self.assertEqual({n: (a["is_shell"], a["is_next_run"]) for n, a in acc.items()},
                         {"work": (False, True), "home": (False, False)})

    def spans(self):
        return [(s["account"], round((self.now - epoch(s["from"])) / DAY, 1), s["to"] and round((self.now - epoch(s["to"])) / DAY, 1))
                for s in self.h.snapshot()["sign_ins"]]

    def test_the_sign_ins_are_spans_that_end_where_the_next_begins(self):
        n = self.now
        self.h.config("work", "home")
        self.assertEqual(self.spans(), [])
        history = [[n - 9 * DAY, "acct-work"], [n - 6 * DAY, "home"], [n - 5 * DAY, "acct-home"], [n - 4 * DAY, "0123456789ab"],
                   ["x", "bad"], [n - DAY, "acct-home"]]
        self.h.watch_state("home", history)
        spans = [("work", 9.0, 6.0), ("home", 6.0, 4.0), ("unlinked 01234567", 4.0, 1.0)]  # two in a row on one account are one
        self.assertEqual(self.spans(), spans + [("home", 1.0, None)])
        self.h.watch_state("home", history, desktop_at=n - DAY / 2)  # `watch` stopped: nobody knows what came after
        self.assertEqual(self.spans(), spans + [("home", 1.0, 0.5)])
        self.h.watch_state("home", history, desktop_at=None)
        self.assertEqual(self.spans(), spans + [("home", 1.0, 1.0)])

    def test_without_a_desktop_account_an_unlinked_one_is_not_the_current_one(self):
        self.h.write("config.json", {"accounts": [{"name": "work", "store": "keychain"}]})
        self.h.watch_state(None)
        self.assertEqual([(a["name"], a["is_desktop"]) for a in self.h.snapshot()["accounts"]], [("work", False)])

    def test_the_status_line_times_each_window(self):
        old = {"used": 40.0, "resets_at": int(self.now + DAY), "at": self.now - 9 * 3600}
        self.h.config("home")
        self.h.watch_state("home", usage={"home": {"updated": self.now - 60, "seven_day": old}})
        line = {"rate_limits": {"five_hour": {"used_percentage": 12, "resets_at": int(self.now + 3600)}}}
        r = subprocess.run([sys.executable, str(CLI), "_statusline"], input=json.dumps(line), capture_output=True,
                           text=True, env=dict(self.h.env(), CLAUDE_RELAY_ACCOUNT="home"))
        self.assertEqual(r.returncode, 0, r.stderr)
        windows = self.h.snapshot()["accounts"][0]["windows"]
        self.assertAlmostEqual(epoch(windows["five_hour"]["observed_at"]), self.now, delta=30)
        self.assertAlmostEqual(epoch(windows["seven_day"]["observed_at"]), old["at"], delta=1)

    def test_unreadable_files_are_named_and_the_rest_still_shows(self):
        self.h.config("work")
        self.h.write("state.json", '{"active": ')
        self.h.session("work", "s1")
        self.h.write("cards-index.json", "[1")  # the dashboard's own cache: rebuilt
        snap = self.h.snapshot()
        self.assertEqual({s["name"]: s["status"] for s in snap["sources"]}["state"], "unreadable")
        self.assertIn({"code": "source_unreadable", "detail": "state"}, snap["warnings"])
        self.assertEqual(len(snap["sessions"]), 1)

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_file_without_read_permission_is_unreadable(self):
        self.h.config("work")
        self.h.watch_state("work")
        (self.h.relay_home / "state.json").chmod(0)
        self.assertEqual({s["name"]: s["status"] for s in self.h.snapshot()["sources"]}["state"], "unreadable")


class SessionTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.h.config("work", "home", remotes=["devbox"])
        self.h.watch_state("home", [[self.now - 20 * DAY, "acct-work"], [self.now - 2 * DAY, "acct-home"]])

    def test_one_row_per_session_on_the_account_that_ran_it_last(self):
        self.h.session("work", "s1", age=3 * DAY)
        self.h.session("home", "s1", age=3600)  # it went on here after the move
        self.h.session("work", "s2", age=3 * DAY)
        self.h.session("home", "s2", age=3 * DAY)  # moved, and nothing ran since
        self.h.session("work", "s3", age=3600)  # still running on the old account's token after the switch
        rows = self.sessions()
        self.assertEqual({k: (r["account"], r["account_confidence"]) for k, r in rows.items()},
                         {"s1": ("home", "observed"), "s2": ("work", "inferred"), "s3": ("work", "observed")})
        self.assertEqual(rows["s1"]["project"], "s1-repo")

    def test_a_tie_from_before_the_history_is_unassigned(self):
        self.h.watch_state("home", [[self.now - 60, "acct-home"]])
        self.h.session("work", "s1", age=DAY)
        self.h.session("home", "s1", age=DAY)
        self.assertEqual([(r["account"], r["account_confidence"]) for r in self.sessions().values()],
                         [(None, "unassigned")])

    def test_archived_old_and_deleted_sessions_are_left_out(self):
        self.h.session("home", "s1")
        self.h.session("home", "s2", isArchived=True)
        self.h.session("home", "s3", age=40 * DAY)
        self.h.session("home", "s4")
        (self.h.cards / "acct-home" / "org" / "deleted_s4").write_text("")
        snap = self.h.snapshot()
        self.assertEqual([s["short"] for s in snap["sessions"]], ["s1"])
        self.assertEqual(snap["sessions_omitted"], {"archived": 1, "older": 1, "over_cap": 0})

    def test_one_archived_copy_of_a_tie_archives_the_session(self):
        self.h.session("home", "s1", age=DAY)
        self.h.session("work", "s1", age=DAY, isArchived=True)
        self.h.session("home", "s3", age=DAY, isArchived=True)
        self.h.session("work", "s3", age=DAY)
        self.h.session("home", "s2", age=3600)  # it went on in one account after being archived in the other
        self.h.session("work", "s2", age=DAY, isArchived=True)
        self.assertEqual(list(self.sessions()), ["s2"])

    def test_states_come_from_the_transcript(self):
        n = self.now
        for cli, age, entries in (
                ("run", 60, [user_entry(n - 90), request_entry(n - 80), tool_use_entry(n - 60)]),
                ("end", 300, ended_turn(n - 300)),
                ("lim", 300, [user_entry(n - 320), limit_entry(n - 300, int(n + 3600))]),
                ("mute", 7200, [user_entry(n - 7300), request_entry(n - 7250), tool_use_entry(n - 7200)])):
            self.h.session("home", cli, age=age)
            self.h.transcript(cli, entries, age=age)
        self.h.session("home", "gone")
        # Its own file is quiet, but a subagent it started is writing.
        self.h.session("home", "sub", age=400)
        self.h.transcript("sub", [request_entry(n - 420), tool_use_entry(n - 1000)], age=400)
        agents = self.h.projects / "sub" / "subagents"
        agents.mkdir(parents=True)
        (agents / "agent-1.jsonl").write_text(json.dumps(tool_use_entry(n - 5)) + "\n")
        rows = self.sessions()
        self.assertEqual({k: (r["state"], r["state_reason"]) for k, r in rows.items()}, {
            "run": ("running", "turn"), "end": ("paused", "ended"), "lim": ("blocked", "limit"),
            "mute": ("unknown", "silent"), "gone": ("unknown", "no_transcript"), "sub": ("running", "turn")})
        self.assertAlmostEqual(epoch(rows["end"]["evidence_at"]), n - 300, delta=1)

    def test_a_host_session_is_read_from_its_local_copy(self):
        ssh = {"sshHost": "devbox", "sshPort": 22, "sshIdentityFile": "/Users/x/.ssh/id"}
        folder = self.h.projects.parent / "ssh-1"
        folder.mkdir()
        entries = ended_turn(self.now - 300)
        (folder / "r1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
        # Its subagents' copies are beside it, and are not sessions.
        (folder / "agent-a1.jsonl").write_text(json.dumps(dict(reply_entry(self.now - 4000), sessionId="r1")) + "\n")
        self.h.session("home", "r1", age=300, sshConfig=ssh)
        self.h.session("home", "r2", age=60, sshConfig=ssh)
        (folder / "r2.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ended_turn(self.now - 3600)))
        snap = self.h.snapshot()
        rows = {s["short"]: s for s in snap["sessions"]}
        self.assertEqual(sorted(rows), ["r1", "r2"])
        self.assertEqual((rows["r1"]["host"], rows["r1"]["state"]), ("devbox", "paused"))
        self.assertEqual((rows["r2"]["state"], rows["r2"]["state_reason"]), ("unknown", "copy_behind"))
        host = {h["name"]: h for h in snap["hosts"]}["devbox"]
        self.assertEqual((host["reachable"], host["sessions"]), (None, 2))  # `watch` never reached it
        self.assertNotIn("/Users/x/.ssh/id", json.dumps(snap))

    def test_a_terminal_run_is_a_session_while_its_process_lives(self):
        self.h.transcript("t1", [dict(e, cwd="/Users/x/tool") for e in ended_turn(self.now - 100)], age=100)
        run = {"pid": os.getpid(), "started": self.now - 500, "account": "work", "session_id": "t1"}
        self.h.write("config.json", (self.h.relay_home / "config.json").read_text())
        (self.h.relay_home / "runs").mkdir()
        (self.h.relay_home / "runs" / "aa.json").write_text(json.dumps(run))
        (self.h.relay_home / "runs" / "bb.json").write_text(json.dumps(dict(run, pid=99999999, session_id="t2")))
        rows = self.sessions()
        self.assertEqual(list(rows), ["t1"])  # the other file was left behind by a killed `run`
        self.assertEqual((rows["t1"]["origin"], rows["t1"]["account"], rows["t1"]["account_confidence"],
                          rows["t1"]["project"]), ("terminal", "work", "observed", "tool"))

    def test_fifty_sessions_with_copies_and_subagents_are_fifty_rows(self):
        for i in range(50):
            self.h.session("work", f"n{i:02}", age=5 * DAY)
            self.h.session("home", f"n{i:02}", age=3600 + i)
            self.h.transcript(f"n{i:02}", ended_turn(self.now - 3600), age=3600)
            self.h.transcript(f"agent-{i:02}", [dict(reply_entry(self.now), sessionId=f"n{i:02}")], age=5)
        snap = self.h.snapshot()
        self.assertEqual(len(snap["sessions"]), 50)
        home = next(a for a in snap["accounts"] if a["name"] == "home")
        self.assertEqual(home["sessions"], {"paused": 50})

    def test_malformed_cards_do_not_stop_the_rest(self):
        self.h.session("home", "s1")
        self.h.session("home", "s2", age=0, lastActivityAt="soon", sshConfig=[1], publishedArtifacts={"a": 1})
        self.assertIn("s1", self.sessions())


class HandoffTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.h.config("work", "home")
        self.stop = self.now - 7200
        self.listed = self.now - 3600
        self.history = [[self.now - 20 * DAY, "acct-work"], [self.now - 5400, "acct-home"]]
        self.pending = {"host": "local", "cli": "s1", "account": "acct-work", "ts": self.stop}
        self.h.watch_state("home", self.history, watch={"pending": [self.pending], "history": self.history})
        for account in ("work", "home"):
            self.h.session(account, "s1", age=7200)

    def resume_list(self):
        self.h.write("resume.json", {"created": self.listed, "account": "home", "sessions": [
            {"sessionId": "local_s1", "cliSessionId": "s1", "title": "t", "host": "local", "stoppedAt": self.stop}]})

    def handoff(self, *entries):
        self.h.transcript("s1", [reply_entry(self.stop - 60), user_entry(self.stop - 9), limit_entry(self.stop, int(self.now + DAY)), *entries],
                          age=60)
        snap = self.h.snapshot()
        (row,) = snap["handoffs"]
        return row, snap["sessions"][0]["state"], [a["kind"] for a in snap["attention"]]

    def test_a_list_proves_only_the_intent(self):
        row, state, attention = self.handoff()
        self.assertEqual((row["state"], row["from"], row["to"], state), ("waiting", "work", None, "blocked"))
        self.assertIn("stopped", attention)
        self.resume_list()
        row, state, attention = self.handoff()
        self.assertEqual((row["state"], row["to"], row["reply_at"], state), ("scheduled", "home", None, "resuming"))
        self.assertIn("not_resumed", attention)  # an hour later, nothing came of it
        # The prompt arrives, and stops on the new account's limit too.
        row, _, _ = self.handoff(user_entry(self.listed + 5), limit_entry(self.listed + 9, int(self.now + DAY)))
        self.assertEqual((row["state"], row["reply_at"]), ("scheduled", None))

    def test_a_later_reply_confirms_it_once(self):
        self.resume_list()
        reply = reply_entry(self.listed + 60)
        for _ in range(3):  # reading it again changes nothing
            row, state, attention = self.handoff(user_entry(self.listed + 5), reply)
            self.assertEqual((row["state"], state), ("resumed", "paused"))
            self.assertAlmostEqual(epoch(row["reply_at"]), self.listed + 60, delta=1)
            self.assertNotIn("not_resumed", attention)
        # Once `watch` sees the session go on it leaves `pending`; the list still tells the story.
        self.h.watch_state("home", self.history)
        self.assertEqual(self.handoff(user_entry(self.listed + 5), reply)[0]["state"], "resumed")

    def test_old_stops_and_subagents_do_not_ask_for_attention(self):
        old = dict(self.pending, cli="s9", ts=self.now - 9 * DAY)
        self.h.session("work", "s9", age=9 * DAY)
        self.h.watch_state("home", watch={"pending": [old, dict(self.pending, cli="agent-a1")]})
        snap = self.h.snapshot()
        self.assertEqual([(h["session"], h["stale"]) for h in snap["handoffs"]], [("local_s9", True)])
        self.assertNotIn("stopped", [a["kind"] for a in snap["attention"]])


class PassiveTests(DashboardCase):
    def fill(self):
        self.h.config("work", "home", remotes=["devbox-secret"])
        self.h.watch_state("home")
        self.h.write("artifacts.json", {"items": {"https://claude.ai/artifact/one": {
            "owner": "work", "title": "Quarter numbers", "session": "s", "updatedAt": int(self.now * 1000)}},
            "shared": {}, "emails": {"home": "home@example.com"}})
        self.h.session("home", "s1", title="</script><img src=x onerror=alert(1)>", originCwd="/Users/x/client-acme",
                       sshConfig={"sshHost": "devbox-secret"},
                       publishedArtifacts=[{"url": "https://claude.ai/artifact/one", "title": "Quarter numbers",
                                            "updatedAt": int(self.now * 1000)}])
        self.h.transcript("s1", ended_turn(self.now - 300), age=300)

    def test_a_hundred_refreshes_change_nothing_and_call_nothing(self):
        self.fill()
        before = self.h.digest()
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from test_relay import load_module; m = load_module()\n"
                "for i in range(100): assert m.main(['dashboard'] + (['--json'] if i % 2 else [])) == 0")
        r = subprocess.run([sys.executable, "-B", "-c", code, str(CLI.parent.parent / "tests")], env=self.h.env(),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.h.called(), [])
        self.assertEqual(self.h.digest(), before)

    def test_the_page_holds_the_data_as_text_and_runs_only_its_own_script(self):
        self.fill()
        self.assertEqual(self.h.relay("dashboard").returncode, 0)
        page = (self.h.relay_home / "dashboard.html").read_text()
        self.assertNotIn("<img", page)
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(data["sessions"][0]["title"], "</script><img src=x onerror=alert(1)>")
        csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotRegex(page, r'<(link|img|iframe)\b|src="|@import|url\(')  # nothing is fetched

    def test_the_export_is_redacted(self):
        self.fill()
        out = self.h.root / "phone.html"
        r = self.h.relay("dashboard", "--export", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        page = out.read_text()
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        data = re.search(r'id="data">(.*?)</script>', page, re.S).group(1)
        for secret in ("example.com", "claude.ai", "Quarter", "onerror", "devbox", "acme", str(self.h.root), "/Users/"):
            self.assertNotIn(secret, data)
        snap = json.loads(data)
        self.assertTrue(snap["export"])
        self.assertEqual((snap["sessions"][0]["project"], snap["sessions"][0]["host"]), ("Project 1", "Host 1"))
        self.assertEqual([(s["account"], s["to"]) for s in snap["sign_ins"]], [("home", None)])
        self.assertEqual(self.h.relay("dashboard", "--export", str(out)).returncode, 0)  # its own export
        out.write_text("<html>mine</html>")
        r = self.h.relay("dashboard", "--export", str(out))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(out.read_text(), "<html>mine</html>")

    def test_open_opens_the_page_only_when_asked(self):
        self.fill()
        self.assertEqual(self.h.relay("dashboard", "--open").returncode, 0)
        opened = [c for c in self.h.called()]
        self.assertEqual(len(opened), 1)
        self.assertIn(str(self.h.relay_home / "dashboard.html"), opened[0])

    def test_only_changed_cards_are_parsed_again(self):
        self.fill()
        self.h.snapshot()
        index = self.h.relay_home / "cards-index.json"
        self.assertEqual(index.stat().st_mode & 0o777, 0o600)
        before = index.stat().st_mtime_ns
        self.h.snapshot()
        self.assertEqual(index.stat().st_mtime_ns, before)  # nothing changed: not even written
        # What the index says is what shows: this process did not parse the card.
        data = json.loads(index.read_text())
        for _, card in data["cards"].values():
            card["title"] = "from the index"
        index.write_text(json.dumps(data))
        self.assertEqual(self.h.snapshot()["sessions"][0]["title"], "from the index")
        self.h.session("home", "s1", age=10, title="renamed")
        self.assertEqual(self.h.snapshot()["sessions"][0]["title"], "renamed")


if __name__ == "__main__":
    unittest.main()
