"""Tests for `claude-relay observe`: token counts by request, read once from the transcripts on this machine."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import unittest

from test_dashboard import DAY, DashHome, epoch, relay
from test_relay import CLI
from test_watch import iso

HOUR = 3600
SECRET = "never-keep-this-text"


def line(rid, at, output=10, tools=(), session=None, usage=None, **extra):
    """One block of a request, as Claude Code writes it."""
    content = [{"type": "text", "text": SECRET}] + [
        {"type": "tool_use", "name": n, "input": {"command": c, "file_path": f"/{SECRET}"}}
        for n, c in (t if isinstance(t, tuple) else (t, "") for t in tools)]
    use = {"input_tokens": 2, "output_tokens": output, "cache_read_input_tokens": 1000,
           "cache_creation_input_tokens": 50, "service_tier": "standard"}
    e = {"type": "assistant", "timestamp": iso(at), "requestId": rid, "entrypoint": "claude-desktop",
         "cwd": "/Users/x/tool", "uuid": f"{rid}-{output}",
         "message": {"id": f"msg_{rid}", "model": "claude-opus-5-6", "content": content, "usage": dict(use, **(usage or {}))}}
    if session:
        e["sessionId"] = session
    e.update(extra)
    return e


class HistoryCase(unittest.TestCase):
    def setUp(self):
        self.h = DashHome()
        self.now = self.h.now
        self.h.config("work", "home", remotes=["devbox"])
        self.h.watch_state("home", [[self.now - 20 * DAY, "acct-work"], [self.now - 2 * DAY, "acct-home"]])
        self.root = self.h.projects.parent

    def tearDown(self):
        self.h.cleanup()

    def put(self, path, *entries, mode="w", raw=""):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, mode) as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries) + raw)
        return path

    def refresh(self):
        r = self.h.relay("observe", "refresh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def report(self, days=14):
        r = self.h.relay("observe", "report", "--days", str(days), "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def total(self, days=14):
        self.refresh()
        t = self.report(days)["totals"]
        return t["requests"], t["output"]

    def by(self, group, days=14):
        self.refresh()
        return {row["key"]: row["requests"] for row in self.report(days)["by"][group]}

    def rows(self):
        db = sqlite3.connect(str(self.h.relay_home / "history.sqlite3"))
        try:
            return {r[0]: r for r in db.execute("SELECT id, session, host, project, conflict FROM requests")}
        finally:
            db.close()


class CountTests(HistoryCase):
    def test_a_request_counts_once_however_often_it_is_read(self):
        t = self.now - HOUR
        self.put("a/s1.jsonl", line("r1", t, 5), line("r1", t + 1, 40), line("r1", t + 1, 40), line("r2", t + 5, 7))
        for _ in range(3):
            self.assertEqual(self.total(), (2, 47))
        totals = self.report()["totals"]
        self.assertEqual((totals["input"], totals["cache_read"], totals["cache_write"]), (4, 2000, 100))
        self.assertEqual((self.h.relay_home / "history.sqlite3").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.h.called(), [])

    def test_it_goes_on_from_the_last_whole_line(self):
        t = self.now - HOUR
        half = json.dumps(line("r2", t, 9))
        self.put("a/s1.jsonl", line("r1", t, 5), raw=half[:60])
        self.assertEqual(self.total(), (1, 5))
        self.put("a/s1.jsonl", mode="a", raw=half[60:] + "\n")
        self.assertEqual(self.total(), (2, 14))
        self.put("a/s1.jsonl", line("r3", t, 100), mode="a")
        self.assertIn("1 file", self.refresh())
        self.assertIn("0 files", self.refresh())
        self.assertEqual(self.total(), (3, 114))

    def test_a_file_that_shrank_or_was_replaced_is_read_again(self):
        t = self.now - HOUR
        path = self.put("a/s1.jsonl", line("r1", t, 5), line("r2", t, 5), line("r3", t, 5))
        self.assertEqual(self.total(), (3, 15))
        self.put("a/s1.jsonl", line("r1", t, 5))  # shorter: what was counted happened anyway
        self.assertEqual(self.total(), (3, 15))
        other = self.put("a/new", line("r1", t, 5), line("r4", t, 1), line("r5", t, 1), line("r6", t, 1))
        os.replace(other, path)
        self.assertEqual(self.total(), (6, 18))
        self.put("a/s1.jsonl", *[line(f"w{i}", t, 1) for i in range(9)])  # written over in place, and longer
        self.assertEqual(self.total(), (15, 27))

    def test_a_request_that_does_not_add_up_is_left_out(self):
        t = self.now - HOUR
        self.put("a/s1.jsonl", line("r1", t, 5), line("r1", t, 5, usage={"input_tokens": 900}), line("r2", t, 7))
        self.assertEqual(self.total(), (1, 7))
        self.assertEqual(self.report()["coverage"]["conflicts"], 1)

    def test_a_fork_does_not_count_its_parent_again(self):
        t = self.now - HOUR
        self.put("a/bbb.jsonl", line("r1", t), line("r2", t))
        self.refresh()
        self.put("a/aaa.jsonl", line("r1", t), line("r3", t))
        self.refresh()
        self.assertEqual({k: r[1] for k, r in self.rows().items()}, {"r1": "aaa", "r2": "bbb", "r3": "aaa"})

    def test_lines_that_are_not_a_request(self):
        t = self.now - HOUR
        synthetic = line("r1", t)
        synthetic["message"]["model"] = "<synthetic>"
        no_id = line(None, t)
        del no_id["requestId"], no_id["message"]["id"]
        only_message = line(None, t, 3)
        del only_message["requestId"]
        quoted = {"type": "user", "timestamp": iso(t), "message": {"content": '"usage" "assistant"'}, "usage": {}}
        self.put("a/s1.jsonl", synthetic, no_id, only_message, quoted, raw='{"type":"assistant","usage" broken\n')
        self.assertEqual(self.total(), (1, 3))
        self.assertEqual(self.report()["coverage"]["without_id"], 1)

    def test_a_damaged_transcript_does_not_stop_the_rest(self):
        t = self.now - HOUR
        damaged = {"a session id that is no file name": line("bad", t, session="a/b"),
                   "a session id that is no text": line("bad", t, session="\ud800")}
        for count in (float("nan"), float("inf"), 10 ** 30):
            damaged[f"a count of {count}"] = line("bad", t, session="r1", usage={"input_tokens": count})
        for name, entry in damaged.items():
            with self.subTest(name):
                self.put("ssh-1/agent-1.jsonl", entry)
                self.put("a/s1.jsonl", line(name, t), mode="a")
                self.assertIn("Not counted: 1 damaged transcript.", self.refresh())
                self.assertIn(name, self.rows())
                self.assertNotIn("bad", self.rows())

    def test_a_damaged_card_does_not_stop_the_refresh(self):
        self.put("a/s1.jsonl", line("r1", self.now - HOUR))
        self.assertNotIn("Not counted", self.refresh())
        self.h.session("home", "s1", originCwd="/Users/x/\ud800")
        self.refresh()
        self.assertEqual(self.rows()["r1"][3], "tool")

    def test_nothing_of_the_conversation_is_kept(self):
        self.put("a/s1.jsonl", line("r1", self.now - HOUR, tools=[("Bash", f"cat {SECRET}"), "Read"]))
        self.refresh()
        self.assertNotIn(SECRET.encode(), (self.h.relay_home / "history.sqlite3").read_bytes())

    def test_old_requests_leave(self):
        self.put("a/s1.jsonl", line("r1", self.now - 15 * DAY), line("r2", self.now - 13 * DAY), line("r3", self.now - HOUR))
        self.refresh()
        self.assertEqual(sorted(self.rows()), ["r2", "r3"])
        self.assertEqual((self.report(14)["totals"]["requests"], self.report(1)["totals"]["requests"]), (2, 1))


class GroupTests(HistoryCase):
    def test_accounts_come_from_the_sign_in_history(self):
        n = self.now
        self.put("a/s1.jsonl", line("old", n - 13 * DAY), line("work", n - 3 * DAY),
                 line("grace", n - 2 * DAY + 60), line("home", n - DAY), line("cli", n - DAY, entrypoint="cli"))
        self.put("a/s2.jsonl", {"type": "derived-from", "sessions": [{"via": "subprocess"}]}, line("sub", n - DAY))
        agent = line("agent", n - DAY)
        self.put("a/s2/subagents/agent-1.jsonl", agent)  # of a subprocess: not Claude Desktop's token either
        self.assertEqual(self.by("account"), {"work": 2, "home": 1, None: 4})
        self.assertEqual(self.report()["coverage"]["unassigned"], 4)

    def test_before_the_history_nobody_is_guessed(self):
        self.h.watch_state("home", [[self.now - DAY, "acct-home"]])
        self.put("a/s1.jsonl", line("r1", self.now - 2 * DAY), line("r2", self.now - DAY + 60))
        self.assertEqual(self.by("account"), {None: 1, "home": 1})  # the first entry is not a switch

    def test_sign_ins_are_kept_beyond_what_watch_keeps(self):
        self.refresh()
        self.h.watch_state("home", [[self.now - DAY, "acct-home"]])  # watch dropped the older ones
        self.put("a/s1.jsonl", line("r1", self.now - 3 * DAY), line("r2", self.now - 12 * HOUR))
        self.assertEqual(self.by("account"), {"work": 1, "home": 1})

    def test_hosts_projects_and_subagents(self):
        t = self.now - HOUR
        self.h.session("home", "r1", sshConfig={"sshHost": "devbox"}, originCwd="/srv/api", subagentsTruncatedFor="r1")
        self.h.session("home", "s1", originCwd="/Users/x/site")
        self.put("ssh-1/r1.jsonl", line("a", t))
        self.put("ssh-1/agent-1.jsonl", line("b", t, session="r1"))
        self.put("ssh-2/r9.jsonl", line("c", t))  # a copy with no card: which host is not known
        self.put("a/s1.jsonl", line("d", t))
        self.put("a/s1/subagents/agent-2.jsonl", line("e", t, session="s1"))
        self.put("a/s3.jsonl", line("f", t))
        self.assertEqual(self.by("host"), {"devbox": 2, "local": 3, None: 1})
        self.assertEqual(self.by("project"), {"api": 2, "site": 2, "tool": 2})
        self.assertEqual(self.by("origin"), {"session": 4, "subagent": 2})
        self.assertEqual({r[1] for r in self.rows().values()}, {"r1", "r9", "s1", "s3"})
        self.assertEqual(self.report()["coverage"]["partial_sessions"], 1)

    def test_a_host_subagent_of_a_subprocess_is_not_claude_desktops(self):
        t = self.now - HOUR
        self.put("ssh-1/r1.jsonl", {"type": "derived-from", "sessions": [{"via": "subprocess"}]}, line("a", t))
        self.put("ssh-1/agent-1.jsonl", line("b", t, session="r1"))
        self.assertEqual(self.by("account"), {None: 2})

    def test_a_host_subagent_read_before_its_parents_copy(self):
        t = self.now - HOUR
        self.put("ssh-1/agent-1.jsonl", line("a", t, session="r1"))
        self.put("ssh-2/agent-2.jsonl", line("b", t, session="r2"))
        self.assertEqual(self.by("account"), {"home": 2})
        self.put("ssh-1/r1.jsonl", {"type": "derived-from", "sessions": [{"via": "subprocess"}]})
        self.put("ssh-2/r2.jsonl", {"type": "derived-from", "sessions": [{"via": "launch"}]})
        self.assertEqual(self.by("account"), {None: 1, "home": 1})

    def test_copies_that_differ_only_in_who_started_them(self):
        t = self.now - HOUR
        self.put("a/s1.jsonl", line("r1", t), line("r2", t, entrypoint="cli"))
        self.refresh()
        self.put("b/s1.jsonl", line("r1", t, entrypoint="cli"), line("r2", t))
        self.assertEqual(self.by("account"), {None: 2})  # whichever was read first

    def test_a_card_that_comes_later_says_the_project_of_a_local_session(self):
        t = self.now - HOUR
        self.put("a/s1.jsonl", line("a", t))
        self.put("a/s2.jsonl", line("b", t))
        self.assertEqual(self.by("project"), {"tool": 2})
        self.h.session("home", "s1", originCwd="/Users/x/zsite")
        self.h.session("home", "s2", originCwd="/Users/x/zsite")
        self.put("a/s1.jsonl", line("c", t), mode="a")  # and nothing new in s2
        self.assertEqual((self.by("project"), self.by("host")), ({"zsite": 3}, {"local": 3}))

    def test_a_card_that_comes_later_says_the_host_and_the_project(self):
        self.put("ssh-1/r1.jsonl", line("a", self.now - HOUR))
        self.assertEqual(self.by("host"), {None: 1})
        self.h.session("home", "r1", sshConfig={"sshHost": "devbox"}, originCwd="/srv/api")
        self.put("ssh-1/r1.jsonl", line("b", self.now - HOUR), mode="a")
        self.assertEqual((self.by("host"), self.by("project")), ({"devbox": 2}, {"api": 2}))

    def test_each_request_has_one_activity(self):
        cases = {"test": [("Bash", "cd x && python3 -m unittest discover"), "Edit"], "edit": ["Read", "Edit"], "agent": ["Agent", "Read"],
                 "shell": [("Bash", "ls -la testing"), "Read"], "web": ["WebSearch"], "mcp": ["mcp__x__y"], "read": ["Grep"],
                 "other": ["Skill"], "reply": []}
        t = self.now - HOUR
        self.put("a/s1.jsonl", *[line(k, t, tools=v) for k, v in cases.items()])
        self.assertEqual(self.by("activity"), dict.fromkeys(cases, 1))

    def test_what_counts_as_a_check(self):
        for command in ("npm test", "bun run test:unit", "pytest -q", "cargo test", "go vet ./...", "npx tsc --noEmit",
                        "ruff check .", "make check", "(cd tests && python3 -m unittest -v)", "FOO=1 yarn lint"):
            self.assertTrue(relay.is_check(command), command)
        for command in ("git commit -m 'fix the test'", "cat pytest.ini", "ls tests", "echo lint", "grep -r test .", ""):
            self.assertFalse(relay.is_check(command), command)


class DayTests(HistoryCase):
    """`usage_days`: 14 blocks of 24 hours that end at the last refresh."""
    def days(self):
        self.refresh()
        return self.h.snapshot()["usage_days"]

    def test_each_request_is_in_its_block(self):
        n = self.now
        self.put("a/s1.jsonl", line("now", n + 20, 1), line("today", n - HOUR, 2), line("yesterday", n - 30 * HOUR, 4),
                 line("first", n - 13 * DAY - HOUR, 8), line("older", n - 15 * DAY, 16),
                 line("odd", n - HOUR, 32), line("odd", n - HOUR, 32, usage={"input_tokens": 9}))
        days = self.days()
        self.assertEqual(days["totals"]["output"], [8] + [0] * 11 + [4, 3])
        self.assertEqual(days["totals"]["requests"], [1] + [0] * 11 + [1, 2])
        self.assertEqual([(r["key"], r["output"][-2:]) for r in days["by"]["project"]], [("tool", [4, 3])])
        self.assertEqual(days["coverage"]["conflicts"], [0] * 13 + [1])

    def test_the_blocks_add_up_to_each_period_in_every_group(self):
        n = self.now
        self.h.session("home", "r1", sshConfig={"sshHost": "devbox"}, originCwd="/srv/api")
        for i in range(28):
            self.put(f"a/s{i}.jsonl", line(f"r{i}", n - i * DAY / 2 - 60, i + 1, tools=[("Bash", "ls"), ("Read", "")][:i % 3]))
        self.put("ssh-1/r1.jsonl", *[line(f"h{i}", n - i * DAY - 60, 100, session="r1") for i in range(14)])
        days, usage = self.days(), self.h.snapshot()["usage"]
        for report in usage:
            for key in relay.DAY_COVERAGE:
                self.assertEqual(sum(days["coverage"][key][-report["days"]:]), report["coverage"][key], key)
            for group, rows in dict(report["by"], totals=[dict(report["totals"], key=None)]).items():
                blocks = {r["key"]: r for r in days["by"].get(group) or [dict(days["totals"], key=None)]}
                for row in rows:
                    for count in relay.COUNTS:
                        self.assertEqual(sum(blocks[row["key"]][count][-report["days"]:]), row[count], (group, row["key"], count))

    def test_they_end_at_the_last_refresh(self):
        self.put("a/s1.jsonl", line("r1", self.now - 2 * DAY - HOUR, 5), line("r2", self.now - 15 * DAY + HOUR, 7))
        self.refresh()
        db = sqlite3.connect(str(self.h.relay_home / "history.sqlite3"))
        with db:  # as if it had been two days ago
            db.execute("INSERT OR REPLACE INTO requests SELECT 'old', at - 13.4 * 86400, session, subagent, desktop, host, project, model, "
                       "input, output, cache_read, cache_write, activity, conflict FROM requests WHERE id = 'r1'")
            db.execute("UPDATE requests SET desktop = 0")  # no account is known for them
            db.execute("UPDATE meta SET value = value - ?", (2 * DAY,))
        db.close()
        snap = self.h.snapshot()
        self.assertEqual(snap["usage_days"]["totals"]["output"], [5] + [0] * 12 + [5])
        self.assertEqual(snap["usage_days"]["to"], snap["usage_coverage"]["refreshed_at"])
        self.assertEqual([u["totals"]["output"] for u in snap["usage"]], [0, 5, 5])  # these still end at now
        self.assertEqual(snap["usage_days"]["coverage"]["unassigned"], [1] + [0] * 12 + [1])
        self.assertEqual(snap["usage"][0]["coverage"]["unassigned"], 0)

    def test_no_history_has_no_days(self):
        self.assertIsNone(self.h.snapshot()["usage_days"])
        self.put("a/s1.jsonl", {"type": "summary"})
        self.assertEqual(self.days()["totals"]["requests"], [0] * 14)

    def test_the_export_hides_a_project_only_the_days_have(self):
        self.put("a/s1.jsonl", line("r1", self.now - 3 * DAY), line("r2", self.now - 13 * DAY, cwd="/Users/x/hidden-one"))
        self.refresh()
        db = sqlite3.connect(str(self.h.relay_home / "history.sqlite3"))
        with db:  # in the 14 days before the refresh, and out of the 14 days before now
            db.execute("UPDATE requests SET at = at - 2 * 86400, host = 'devbox-secret' WHERE id = 'r2'")
            db.execute("UPDATE meta SET value = value - ?", (2 * DAY,))
        db.close()
        self.assertIn("hidden-one", [r["key"] for r in self.h.snapshot()["usage_days"]["by"]["project"]])
        out = self.h.root / "x.html"
        self.assertEqual(self.h.relay("dashboard", "--export", str(out)).returncode, 0)
        page = out.read_text()
        for secret in ("hidden-one", "devbox-secret", '"tool"'):
            self.assertNotIn(secret, page)
        days = json.loads(re.search(r'id="data">(.*?)</script>', page, re.S).group(1))["usage_days"]
        self.assertEqual({r["key"] for r in days["by"]["project"]}, {"Project 1", "Project 2"})
        self.assertEqual({r["key"] for r in days["by"]["host"]}, {"local", "Host 2"})


class CommandTests(HistoryCase):
    def test_the_report_says_what_is_missing(self):
        r = self.h.relay("observe", "report")
        self.assertEqual(r.returncode, 1)
        self.assertIn("claude-relay observe refresh", r.stderr)
        self.assertIsNone(self.h.snapshot()["usage"])
        self.put("a/s1.jsonl", line("r1", self.now - HOUR, 1234567))
        self.refresh()
        out = self.h.relay("observe", "report").stdout
        for text in ("7 days", "home", "tool", "claude-opus-5-6", "1.2M", "not a share of any subscription"):
            self.assertIn(text, out)
        for days in ("0", "15", "x"):
            r = self.h.relay("observe", "report", "--days", days)
            self.assertNotEqual(r.returncode, 0)

    def test_the_dashboard_shows_it_and_does_not_refresh_it(self):
        self.put("a/s1.jsonl", line("r1", self.now - HOUR))
        self.refresh()
        self.put("a/s1.jsonl", line("r2", self.now - HOUR), mode="a")
        before = self.h.digest()
        snap = self.h.snapshot()
        self.assertEqual([(u["days"], u["totals"]["requests"]) for u in snap["usage"]], [(1, 1), (7, 1), (14, 1)])
        self.assertAlmostEqual(epoch(snap["usage_coverage"]["refreshed_at"]), self.now, delta=60)
        self.assertEqual(self.h.digest(), before)
        out = self.h.root / "x.html"
        self.assertEqual(self.h.relay("dashboard", "--export", str(out)).returncode, 0)
        page = out.read_text()
        self.assertNotIn('"key":"tool"', page)
        self.assertIn('"key":"Project 1"', page)

    def test_a_database_it_cannot_use(self):
        path = self.h.relay_home / "history.sqlite3"
        db = sqlite3.connect(str(path))
        db.execute("PRAGMA user_version = 99")
        db.close()
        for content in (path.read_bytes(), b"not a database" * 100):
            path.write_bytes(content)
            for command in ("refresh", "report"):
                r = self.h.relay("observe", command)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("history.sqlite3", r.stderr)
            snap = self.h.snapshot()
            self.assertIsNone(snap["usage"])
            self.assertIn("history_unavailable", [w["code"] for w in snap["warnings"]])
            self.assertEqual(path.read_bytes(), content)

    def test_without_sqlite(self):
        (self.h.root / "blocked").mkdir()
        (self.h.root / "blocked" / "sqlite3.py").write_text("raise ImportError('no sqlite3 here')\n")
        env = dict(self.h.env(), PYTHONPATH=str(self.h.root / "blocked"))
        r = subprocess.run([sys.executable, str(CLI), "observe", "refresh"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("sqlite3", r.stderr)
        r = subprocess.run([sys.executable, str(CLI), "dashboard", "--json"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
