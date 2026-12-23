"""End-to-end tests for `claude-relay watch` and `service`: run the real CLI against fake HOME folders.

A fake `ssh` runs the remote command against a second fake HOME, standing in for an SSH host."""
import json
import os
import plistlib
import stat
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from test_desktop import NOT_AN_ANCESTOR, FakeHome, live_login, token_login
from test_relay import CLI, load_module

relay = load_module()
WEEKLY = "You've hit your weekly limit · resets 5pm (America/Sao_Paulo)"
TOKEN_G = "sk-ant-oat01-" + "g" * 95


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(epoch))


def limit_entry(at, resets_at, entrypoint="claude-desktop", kind="seven_day"):
    """A failed turn as Claude Code 2.1.299 records it when the account hits its usage limit."""
    return {"type": "assistant", "uuid": str(uuid.uuid4()), "timestamp": iso(at), "entrypoint": entrypoint,
            "isApiErrorMessage": True, "error": "rate_limit", "apiError": "usage_limit_reached",
            "quotaLimits": {"status": "rejected", "resetsAt": resets_at, "rateLimitType": kind},
            "message": {"role": "assistant", "content": [{"type": "text", "text": WEEKLY}]}}


def capacity_entry(at):
    return {"type": "assistant", "uuid": str(uuid.uuid4()), "timestamp": iso(at), "entrypoint": "claude-desktop",
            "isApiErrorMessage": True, "error": "rate_limit",
            "message": {"content": [{"type": "text", "text": "Request rejected (429) · this may be a "
                                                             "temporary capacity issue"}]}}


def reply_entry(at):
    return {"type": "assistant", "uuid": str(uuid.uuid4()), "timestamp": iso(at), "entrypoint": "claude-desktop",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "done"}],
                        "stop_reason": "end_turn"}}


def user_entry(at):
    return {"type": "user", "uuid": str(uuid.uuid4()), "timestamp": iso(at), "entrypoint": "claude-desktop",
            "cwd": "/Users/x/proj", "message": {"content": "keep going"}}


def request_entry(at):
    """Claude Code 2.1.335 writes one as each request of a turn starts; it has no entrypoint."""
    return {"type": "api-request", "id": str(uuid.uuid4()), "timestamp": iso(at), "params": {"model": "m"}}


def tool_use_entry(at):
    return {"type": "assistant", "uuid": str(uuid.uuid4()), "timestamp": iso(at), "entrypoint": "claude-desktop",
            "message": {"role": "assistant", "stop_reason": "tool_use",
                        "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "make"}}]}}


def stop_entry(at):
    """The line Claude Code writes after the Stop hooks, at the end of a turn."""
    return {"type": "system", "subtype": "stop_hook_summary", "uuid": str(uuid.uuid4()), "timestamp": iso(at),
            "entrypoint": "claude-desktop", "hookCount": 2, "preventedContinuation": False}


def ended_turn(at):
    """A turn that ended at `at`."""
    return [user_entry(at - 20), request_entry(at - 19), reply_entry(at - 2), stop_entry(at)]


class WatchHome(FakeHome):
    def __init__(self):
        super().__init__()
        self.remote = self.root / "remote-home"
        self.remote_projects = self.remote / ".claude" / "projects" / "-home-x-proj"
        self.remote_projects.mkdir(parents=True)

    def transcript(self, cli_id, entries, age=600, remote=False):
        """Write a transcript last modified `age` seconds ago."""
        path = (self.remote_projects if remote else self.projects) / f"{cli_id}.jsonl"
        path.write_text("".join(json.dumps(e) + "\n" for e in entries))
        t = time.time() - age
        os.utime(path, (t, t))
        return path

    def fake_remote_ssh(self):
        """ssh that runs the command against the fake remote HOME; `pkill` is only logged. A script in
        `during-ssh` runs once on this machine first, as if typed while `watch` waits on ssh. One in
        `during-pkill` runs once when the helpers are restarted, in the middle of a move."""
        log = self.root / "ssh.log"
        during = self.root / "during-ssh"
        during_pkill = self.root / "during-pkill"
        script = self.bin / "ssh"
        script.write_text(
            "#!/bin/sh\n"
            "while [ $# -gt 0 ]; do case \"$1\" in -o) shift 2 ;; -*) shift ;; *) break ;; esac; done\n"
            "host=\"$1\"; shift\n"
            f"echo \"$host $*\" >> '{log}'\n"
            f"if [ -e '{during}' ]; then sh '{during}' < /dev/null; rm -f '{during}'; fi\n"
            "case \"$*\" in\n"
            f"  *pkill*) if [ -e '{during_pkill}' ]; then sh '{during_pkill}' < /dev/null; rm -f '{during_pkill}'; fi\n"
            "           cat > /dev/null ;;\n"
            f"  *) HOME='{self.remote}' exec sh -c \"$*\" ;;\n"
            "esac\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return log

    def watch(self):
        return self.relay("watch", "--once")

    def relay_on_host(self, *args):
        return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                              env=dict(self.env(), HOME=str(self.remote)))

    def status_line(self, account, run, remote=False, **windows):
        """Claude Code draws the status line of a `run` on `account`. `windows`: {window: (percentage, resets_at)}."""
        data = {"rate_limits": {k: {"used_percentage": used, "resets_at": at} for k, (used, at) in windows.items()}}
        env = dict(self.env(), CLAUDE_RELAY_ACCOUNT=account, CLAUDE_RELAY_RUN=run)
        r = subprocess.run([sys.executable, str(CLI), "_statusline"], input=json.dumps(data), capture_output=True,
                           text=True, env=dict(env, HOME=str(self.remote)) if remote else env)
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)

    def state(self, remote=False):
        path = (self.remote if remote else self.root) / ".config" / "claude-relay" / "state.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def write_state(self, data, remote=False):
        path = (self.remote if remote else self.root) / ".config" / "claude-relay" / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def resume_list(self):
        return json.loads((self.root / ".config" / "claude-relay" / "resume.json").read_text())


class CardCacheTests(unittest.TestCase):
    """`watch` lives for weeks beside thousands of cards, so each one is parsed only when it changed."""

    def setUp(self):
        self.h = WatchHome()
        self.h.add_card("acctA", "orgA", "S1", last=1000, publishedArtifacts=[
            {"url": "https://claude.ai/artifact/one", "title": "One", "updatedAt": 5000}])
        self.h.add_card("acctB", "orgB", "S2", last=2000)
        self.cache = {}

    def tearDown(self):
        self.h.cleanup()

    def read(self):
        """({cliSessionId: card}, the file names parsed)"""
        with mock.patch.object(relay, "load_json", wraps=relay.load_json) as load:
            cards = {c["cliSessionId"]: c for _, c in relay.read_cards(self.h.cards, self.cache)}
        return cards, sorted(Path(c.args[0]).name for c in load.call_args_list)

    def test_an_unchanged_card_is_parsed_once(self):
        first, parsed = self.read()
        self.assertEqual(parsed, ["local_S1.json", "local_S2.json"])
        self.assertEqual(first["S1"]["publishedArtifacts"][0]["title"], "One")
        self.assertNotIn("effort", first["S1"])  # only the fields `watch` uses stay in memory
        self.assertEqual(self.read(), (first, []))

    def test_a_changed_card_is_parsed_again(self):
        self.read()
        path = self.h.cards / "acctA" / "orgA" / "local_S1.json"
        before = path.stat()
        path.write_text(path.read_text().replace('"One"', '"Two"'))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))  # same size, same mtime
        cards, parsed = self.read()
        self.assertEqual(parsed, ["local_S1.json"])
        self.assertEqual(cards["S1"]["publishedArtifacts"][0]["title"], "Two")

    def test_a_removed_card_leaves_and_an_unreadable_one_is_tried_again(self):
        self.read()
        (self.h.cards / "acctB" / "orgB" / "local_S2.json").unlink()
        broken = self.h.cards / "acctA" / "orgA" / "local_S3.json"
        broken.write_text('{"cliSessionId": "S3"')
        self.assertEqual(sorted(self.read()[0]), ["S1"])
        self.assertEqual(self.read()[1], ["local_S3.json"])
        self.assertEqual([p.name for p in self.cache], ["local_S1.json"])

    def test_the_index_and_the_versions_share_one_read(self):
        history = [[1, "acctA"]]
        with mock.patch.object(relay, "load_json", wraps=relay.load_json) as load:
            for _ in range(3):
                items = relay.scan_artifacts({"accounts": []}, self.h.cards, history)
                versions = relay.card_versions(self.h.cards)
        self.assertEqual(load.call_count, 2)
        self.assertEqual([i["title"] for i in items.values()], ["One"])
        self.assertEqual(versions, {"s1": {"acctA": (1000, 0)}, "s2": {"acctB": (2000, 0)}})


class LimitEntryTests(unittest.TestCase):
    def test_usage_limit_with_reset_time(self):
        self.assertEqual(relay.limit_from_entry(limit_entry(100, 5000)), (5000, "seven_day"))
        self.assertEqual(relay.limit_from_entry(limit_entry(100, 7000, kind="five_hour")), (7000, "five_hour"))

    def test_reset_time_from_error_params(self):
        e = limit_entry(100, 5000)
        del e["quotaLimits"]
        e["apiErrorParams"] = {"rate_limit_info": {"status": "rejected", "resetsAt": 6000,
                                                   "rateLimitType": "five_hour"}}
        self.assertEqual(relay.limit_from_entry(e), (6000, "five_hour"))

    def test_not_a_usage_limit(self):
        self.assertIsNone(relay.limit_from_entry(capacity_entry(100)))
        self.assertIsNone(relay.limit_from_entry(reply_entry(100)))
        e = limit_entry(100, 5000)
        e["error"] = "server_error"
        self.assertIsNone(relay.limit_from_entry(e))
        e = capacity_entry(100)  # a 429 that does not name the usage limit
        e["message"]["content"][0]["text"] = "API Error: Request rejected (429)"
        self.assertIsNone(relay.limit_from_entry(e))

    def test_usage_limit_without_details(self):
        e = limit_entry(100, 5000)
        del e["quotaLimits"]
        self.assertEqual(relay.limit_from_entry(e), (None, None))


class MergeMarksTests(unittest.TestCase):
    def test_a_clear_drops_older_marks_on_both_sides(self):
        # A host learns of a clear: its own older mark (no `since`, as 2.2.1 wrote it) goes.
        st = {"exhausted": {"a": {"until": 500, "reason": "token rejected"}, "b": 400}, "cleared": {}}
        relay.merge_marks(st, {"exhausted": {"c": {"until": 900, "reason": "x", "since": 300}},
                               "cleared": {"a": 100, "c": 200}})
        self.assertEqual(st["exhausted"], {"b": 400, "c": {"until": 900, "reason": "x", "since": 300}})
        # A mark read before a clear that happened meanwhile does not come back; the later clear wins.
        relay.merge_marks(st, {"exhausted": {"a": {"until": 600, "reason": "y", "since": 50}}, "cleared": {"a": 90}})
        self.assertNotIn("a", st["exhausted"])
        self.assertEqual(st["cleared"], {"a": 100, "c": 200})
        # Among the marks made after the clear, the later reset wins.
        relay.merge_marks(st, {"exhausted": {"a": {"until": 700, "reason": "z", "since": 150},
                                             "c": {"until": 800, "reason": "w", "since": 400}}})
        self.assertEqual(st["exhausted"]["a"]["until"], 700)
        self.assertEqual(st["exhausted"]["c"]["until"], 900)


class MergeUsageTests(unittest.TestCase):
    """The usage two machines measured, a window at a time."""

    def merged(self, mine, theirs, **times):
        st = {"usage": mine, "usage_cleared": dict(times.get("cleared") or {})}
        relay.merge_usage(st, {"usage": theirs, "usage_cleared": times.get("their_cleared") or {}})
        return st["usage"]

    def week(self, used, resets_at=9000, **more):
        return {"a": {"seven_day": dict({"used": used, "resets_at": resets_at}, **more)}}

    def assertBothWays(self, mine, theirs, expected):
        for a, b in ((mine, theirs), (theirs, mine)):
            once = self.merged(a, b)
            self.assertEqual({n: {k: w for k, w in u.items() if k != "updated"} for n, u in once.items()}, expected)
            self.assertEqual(self.merged(once, b), once)

    def test_the_window_that_resets_later_wins(self):
        self.assertBothWays(self.week(90, 9000, at=500), self.week(5, 9600, at=400), self.week(5, 9600, at=400))

    def test_the_higher_percentage_wins_in_the_same_window(self):
        # An idle session writes an old value with a new time.
        self.assertBothWays(self.week(60, at=100), self.week(20, at=500), self.week(60, at=100))
        self.assertBothWays(self.week(60, at=100), self.week(60, at=500), self.week(60, at=500))

    def test_each_window_and_each_account_on_its_own(self):
        mine = {"a": {"five_hour": {"used": 10, "resets_at": 700, "at": 1}, "seven_day": {"used": 50, "resets_at": 9000, "at": 1}}}
        theirs = {"a": {"seven_day": {"used": 70, "resets_at": 9000, "at": 2}}, "b": {"five_hour": {"used": 1, "resets_at": 700, "at": 3}}}
        self.assertBothWays(mine, theirs, {"a": {"five_hour": mine["a"]["five_hour"], "seven_day": theirs["a"]["seven_day"]},
                                           "b": theirs["b"]})

    def test_a_window_with_no_time_of_its_own_takes_the_accounts(self):
        old = {"a": {"updated": 300, "seven_day": {"used": 60, "resets_at": 9000}}}  # as before 2.9.0
        self.assertBothWays(old, self.week(20, at=500), self.week(60, at=300, shared=True))
        # It still says so after another merge, and when it comes in a reply.
        self.assertBothWays(self.week(60, at=300, shared=True), {}, self.week(60, at=300, shared=True))
        w = self.week(60, at=300, shared=True)["a"]
        self.assertEqual(relay.usage_window(w, "seven_day", 400)["precision"], "shared")
        self.assertBothWays(self.week(60), {}, self.week(60))  # no time at all

    def test_a_reset_drops_what_was_measured_up_to_it_on_both_sides(self):
        self.assertEqual(self.merged(self.week(97, at=100), self.week(98, at=200), cleared={"a": 200}), {})
        self.assertEqual(self.merged(self.week(97, at=100), self.week(98, at=90), their_cleared={"a": 100}), {})
        self.assertEqual(self.merged(self.week(97, at=100), self.week(3, at=201), cleared={"a": 200}), self.week(3, at=201))
        self.assertEqual(self.merged(self.week(97), {}, their_cleared={"a": 1}), {})  # no time: older than any reset
        st = {"usage": {}, "usage_cleared": {"a": 200, "b": 5}}
        relay.merge_usage(st, {"usage_cleared": {"a": 100, "b": 6}})
        self.assertEqual(st["usage_cleared"], {"a": 200, "b": 6})

    def test_what_is_not_usage_is_ignored(self):
        good = self.week(60, at=100)
        for bad in (None, "x", {"a": None}, {"a": "x"}, {"a": {"seven_day": None}}, {"a": {"seven_day": [1]}},
                    self.week("99"), self.week(None), self.week(True)):
            with self.subTest(bad):
                self.assertBothWays(good, bad, good) if isinstance(bad, dict) else self.assertEqual(self.merged(good, bad), good)
        self.assertEqual(self.merged({}, {"a": {"updated": "x", "seven_day": {"used": 5, "resets_at": "x", "at": "x"}}}),
                         {"a": {"seven_day": {"used": 5, "resets_at": None}}})
        self.assertEqual(self.merged(good, {}, their_cleared={"a": "x"}), good)
        st = {"usage": good, "usage_cleared": {}}
        relay.merge_usage(st, {"usage_cleared": ["a"]})
        self.assertEqual(st, {"usage": good, "usage_cleared": {}})

    def test_the_dicts_it_is_given_do_not_change(self):
        mine, theirs = self.week(20, at=100), self.week(60, at=90)
        account = mine["a"]
        self.merged(mine, theirs)
        self.assertEqual((account, theirs), (self.week(20, at=100)["a"], self.week(60, at=90)))


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.h = WatchHome()
        self.now = time.time()
        self.h.desktop_login("acctA")
        self.h.add_card("acctA", "orgA", "S1", title="stopped on the limit")
        self.h.add_card("acctA", "orgA", "S2", title="finished")
        self.h.add_card("acctA", "orgA", "S3", title="resumed by hand")
        self.desktop_log = self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.ssh_log = self.h.fake_remote_ssh()

    def tearDown(self):
        self.h.cleanup()

    def first_pass(self):
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_first_pass_remembers_the_account_and_ignores_older_errors(self):
        self.h.transcript("S1", [user_entry(self.now - 700), limit_entry(self.now - 650, self.now + 3600)])
        self.first_pass()
        st = self.h.state()
        self.assertEqual(st["watch"]["restored"], "acctA")
        self.assertEqual(st.get("exhausted"), {})
        self.assertNotIn("osascript", self.desktop_log.read_text() if self.desktop_log.exists() else "")

    def test_marks_the_desktop_account_exhausted(self):
        self.first_pass()
        t = time.time()
        resets = int(t + 3600)
        self.h.transcript("S1", [user_entry(t), limit_entry(t + 1, resets)], age=1)
        self.h.transcript("S2", [capacity_entry(t + 1)], age=1)
        self.h.transcript("CLI1", [limit_entry(t + 1, resets, entrypoint="cli")], age=1)
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.h.state()["exhausted"],
                         {"acctA": {"until": resets, "reason": "hit its weekly limit", "since": int(t + 1)}})
        self.assertIn("acctA hit its weekly limit", r.stdout)

    def test_linked_name_and_expired_limits(self):
        self.assertEqual(self.h.relay("accounts", "link", "work", "acctA").returncode, 0)
        self.first_pass()
        t = time.time()
        self.h.transcript("S1", [limit_entry(t + 1, t - 1)], age=1)  # already reset
        self.h.watch()
        self.assertEqual(self.h.state()["exhausted"], {})
        self.h.transcript("S2", [limit_entry(t + 2, int(t + 600), kind="five_hour")], age=1)
        r = self.h.watch()
        self.assertIn("work hit its 5-hour limit", r.stdout)
        self.assertEqual(self.h.state()["exhausted"]["work"]["until"], int(t + 600))

    def test_remote_limit_and_state_are_synced_both_ways(self):
        self.h.relay("accounts", "link", "work", "acctA")
        self.h.relay("remote", "add", "devbox")
        remote_cfg = self.h.remote / ".config" / "claude-relay"
        remote_cfg.mkdir(parents=True)
        (remote_cfg / "state.json").write_text(json.dumps(
            {"active": "home", "usage": {},
             "exhausted": {"home": {"until": self.now + 900, "reason": "hit its usage limit"}}}))
        self.first_pass()
        t = time.time()
        resets = int(t + 3600)
        self.h.transcript("R1", [limit_entry(t + 1, resets)], age=1, remote=True)
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("work hit its weekly limit", r.stdout)
        self.assertEqual(self.h.state()["exhausted"]["work"]["until"], resets)
        self.assertEqual(self.h.state()["exhausted"]["home"]["until"], self.now + 900)
        self.assertEqual(self.h.state(remote=True)["exhausted"]["work"]["until"], resets)
        self.assertIn("devbox python3 - _sync", self.ssh_log.read_text())

    def mark_on_both_machines(self, reason):
        """A mark for `great` on the Mac and on the host, the way 2.2.1 wrote it (no `since`)."""
        self.h.relay("remote", "add", "devbox")
        self.h.relay("accounts", "link", "great", "acctG")
        mark = {"until": self.now + 86400, "reason": reason}
        for remote in (False, True):
            self.h.write_state({"active": "great", "usage": {}, "exhausted": {"great": mark}}, remote=remote)
        self.first_pass()

    def marks_after_two_passes(self):
        for _ in range(2):
            r = self.h.watch()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.h.state()["exhausted"], self.h.state(remote=True)["exhausted"]

    def test_reset_on_the_mac_survives_watch_with_the_mark_still_on_the_host(self):
        self.mark_on_both_machines("token rejected")
        self.assertEqual(self.h.relay("reset", "great").returncode, 0)
        self.assertNotIn("great", self.h.state()["exhausted"])
        self.assertIn("great", self.h.state(remote=True)["exhausted"])
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))
        self.assertGreater(self.h.state(remote=True)["cleared"]["great"], self.now)

    def test_reset_during_a_watch_pass_is_not_undone(self):
        self.mark_on_both_machines("token rejected")
        # `reset` runs while this pass waits on ssh, after it read the state it will write back.
        (self.h.root / "during-ssh").write_text(f"'{sys.executable}' '{CLI}' reset great\n")
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.h.root / "during-ssh").exists())
        self.assertIn("great", self.h.state(remote=True)["exhausted"])  # the host got the old snapshot
        self.assertNotIn("great", self.h.state()["exhausted"])
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))

    def test_use_on_the_mac_clears_the_mark_everywhere(self):
        self.mark_on_both_machines("hit its weekly limit")
        self.assertEqual(self.h.relay("use", "great").returncode, 0)
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))

    def test_reset_on_the_host_clears_the_mark_on_the_mac(self):
        self.mark_on_both_machines("token rejected")
        self.assertEqual(self.h.relay_on_host("reset", "great").returncode, 0)
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))

    def test_plain_reset_covers_a_mark_only_on_the_host(self):
        self.h.relay("remote", "add", "devbox")
        self.h.relay("accounts", "link", "great", "acctG")
        self.h.write_state({"active": "great", "usage": {},
                            "exhausted": {"great": {"until": self.now + 86400, "reason": "token rejected"}}},
                           remote=True)
        self.assertEqual(self.h.relay("reset").returncode, 0)
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))

    def test_a_new_token_lifts_a_rejected_token_mark_everywhere(self):
        self.mark_on_both_machines("token rejected")
        token_file = self.h.root / "great.token"
        token_file.write_text(TOKEN_G + "\n")
        self.assertEqual(self.h.relay("accounts", "add", "great", "--token-file", str(token_file)).returncode, 0)
        self.assertEqual(self.marks_after_two_passes(), ({}, {}))

    def test_a_new_token_keeps_a_usage_limit_mark(self):
        self.mark_on_both_machines("hit its weekly limit")
        token_file = self.h.root / "great.token"
        token_file.write_text(TOKEN_G + "\n")
        self.assertEqual(self.h.relay("accounts", "add", "great", "--token-file", str(token_file)).returncode, 0)
        mac, host = self.marks_after_two_passes()
        self.assertEqual((mac["great"]["reason"], host["great"]["reason"]),
                         ("hit its weekly limit", "hit its weekly limit"))

    def test_only_a_limit_after_the_reset_marks_the_account_again(self):
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        st = self.h.state()
        st["watch"]["history"] = [[self.now - 600, "acctA"]]  # as if `watch` had run for 10 minutes
        self.h.write_state(st)
        t = time.time()
        resets = int(t + 3600)
        self.h.transcript("S1", [limit_entry(t - 5, resets)], age=1)  # before the reset, seen after it
        self.assertEqual(self.h.relay("reset", "acctA").returncode, 0)
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("hit its weekly limit", r.stdout)
        self.assertEqual(self.h.state()["exhausted"], {})
        t = time.time()
        self.h.transcript("S2", [limit_entry(t + 1, resets)], age=1)
        r = self.h.watch()
        self.assertIn("acctA hit its weekly limit", r.stdout)
        self.assertEqual(self.h.state()["exhausted"]["acctA"]["until"], resets)
        self.assertEqual(self.h.state(remote=True)["exhausted"]["acctA"]["until"], resets)

    # What `great` has used of its week, on the Mac and on a host.
    def usage_on_both_machines(self):
        """`great` at 97%, measured a minute ago on the Mac; the first pass takes it to the host."""
        self.week = int(self.now + 5 * 86400)
        self.h.relay("remote", "add", "devbox")
        self.h.relay("accounts", "link", "great", "acctG")
        self.h.write_state({"active": "great", "usage": {"great": {"updated": self.now - 60, "seven_day": {
            "used": 97.0, "resets_at": self.week, "at": self.now - 60}}}})
        self.first_pass()
        self.assertEqual(self.weeks(), (97, 97))

    def weeks(self, passes=0):
        """`great`'s percentage on the Mac and on the host, after `passes` more passes."""
        for _ in range(passes):
            self.first_pass()
        return tuple(self.h.state(remote=r)["usage"].get("great", {}).get("seven_day", {}).get("used") for r in (False, True))

    def test_reset_on_the_mac_forgets_the_usage_on_the_host(self):
        self.usage_on_both_machines()
        self.assertEqual(self.h.relay("reset", "great").returncode, 0)
        self.assertEqual(self.weeks(), (None, 97))
        self.assertEqual(self.weeks(passes=2), (None, None))
        self.h.status_line("great", "r1", remote=True, seven_day=(3, self.week))  # measured after it
        self.assertEqual(self.weeks(passes=1), (3, 3))

    def test_reset_on_the_host_forgets_the_usage_on_the_mac(self):
        self.usage_on_both_machines()
        self.assertEqual(self.h.relay_on_host("reset", "great").returncode, 0)
        self.assertEqual(self.weeks(passes=2), (None, None))
        self.h.status_line("great", "r1", seven_day=(3, self.week))
        self.assertEqual(self.weeks(passes=1), (3, 3))

    def test_reset_during_a_watch_pass_forgets_the_usage(self):
        self.usage_on_both_machines()
        (self.h.root / "during-ssh").write_text(f"'{sys.executable}' '{CLI}' reset great\n")
        self.assertEqual(self.weeks(passes=1), (None, 97))  # the host got what the pass had read before it
        self.assertEqual(self.weeks(passes=2), (None, None))

    def test_a_status_line_drawn_again_does_not_undo_a_reset(self):
        self.usage_on_both_machines()
        self.h.status_line("great", "r1", remote=True, five_hour=(50, self.week), seven_day=(97, self.week))
        self.assertEqual(self.h.relay("reset", "great").returncode, 0)
        self.assertEqual(self.weeks(passes=1), (None, None))
        self.h.status_line("great", "r1", remote=True, seven_day=(97, self.week))  # the 5-hour window ended
        self.assertEqual(self.weeks(passes=1), (None, None))
        self.h.status_line("great", "r1", remote=True, seven_day=(98, self.week))  # a reply
        self.assertEqual(self.weeks(passes=1), (98, 98))

    def test_use_and_a_new_token_keep_the_usage(self):
        self.usage_on_both_machines()
        token_file = self.h.root / "great.token"
        token_file.write_text(TOKEN_G + "\n")
        for relay_there in (self.h.relay, self.h.relay_on_host):
            for args in (("accounts", "add", "great", "--token-file", str(token_file)), ("use", "great")):
                r = relay_there(*args)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.weeks(passes=2), (97, 97))

    def test_a_status_line_writes_only_what_changed(self):
        def drawn(account, run, **windows):
            self.h.write_state({})
            self.h.status_line(account, run, **windows)
            return {k: w["used"] for k, w in self.h.state().get("usage", {}).get(account, {}).items() if k != "updated"}
        five, week = int(self.now + 3600), int(self.now + 86400)
        self.assertEqual(drawn("great", "r1", five_hour=(10, five), seven_day=(40, week)), {"five_hour": 10, "seven_day": 40})
        self.assertEqual(drawn("great", "r1", five_hour=(10, five), seven_day=(40, week)), {})
        self.assertEqual(drawn("great", "r1", seven_day=(40, week)), {})
        self.assertEqual(drawn("great", "r1", five_hour=(12, five), seven_day=(40, week)), {"five_hour": 12})
        self.assertEqual(drawn("great", "r1", seven_day=(40, week + 86400)), {"seven_day": 40})
        self.assertEqual(drawn("other", "r1", seven_day=(40, week + 86400)), {"seven_day": 40})  # the run moved
        self.assertEqual(drawn("other", "r2", seven_day=(40, week + 86400)), {"seven_day": 40})

    def test_an_older_host_takes_part(self):
        self.usage_on_both_machines()
        host = self.h.state(remote=True)
        week = int(self.now + 6 * 86400)
        host["usage"]["great"] = {"updated": self.now - 30, "seven_day": {"used": 5.0, "resets_at": week}}  # as 2.8.0 writes it
        self.h.write_state(host, remote=True)
        self.assertEqual(self.weeks(passes=1), (5, 5))
        for remote in (False, True):
            window = relay.usage_window(self.h.state(remote=remote)["usage"]["great"], "seven_day", self.now)
            self.assertEqual((window["precision"], window["observed_at"]), ("shared", relay.utc(self.now - 30)))
        self.assertEqual(self.h.relay("reset", "great").returncode, 0)
        self.assertEqual(self.weeks(passes=2), (None, None))

    def test_a_limit_after_a_switch_belongs_to_the_account_the_session_went_on_in(self):
        # A session running when Claude Desktop switched keeps the old account's token until it
        # restarts, and only that account's card follows it.
        self.first_pass()
        t = time.time()
        self.h.transcript("S2", [user_entry(t), reply_entry(t)], age=1)  # still writing: no move yet
        self.h.desktop_login("acctB")
        self.h.add_card("acctB", "orgB", "N1", title="started after the switch")
        self.h.add_card("acctA", "orgA", "S3", last=2000)
        self.h.add_card("acctB", "orgB", "S3", last=1000)  # an older copy from an earlier move
        self.h.add_card("acctB", "orgB", "S2")  # the same copy in both accounts
        r = self.h.watch()  # sees the switch
        self.assertIn("waiting for 1 session(s) to end their turn", r.stdout)
        t = time.time()
        resets_a, resets_b = int(t + 3600), int(t + 7200)
        for cli in ("S1", "S3"):
            self.h.transcript(cli, [limit_entry(t + 1, resets_a)], age=1)
        for cli in ("N1", "S2"):
            self.h.transcript(cli, [limit_entry(t + 1, resets_b)], age=1)
        subagent = dict(limit_entry(t + 1, resets_a), sessionId="S1", isSidechain=True)
        self.h.transcript("agent-a1", [subagent], age=1)  # named after the agent, not the session
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = self.h.state()
        self.assertEqual({p["cli"]: p["account"] for p in st["watch"]["pending"]},
                         {"S1": "acctA", "S3": "acctA", "agent-a1": "acctA", "N1": "acctB", "S2": "acctB"})
        self.assertEqual({name: m["until"] for name, m in st["exhausted"].items()},
                         {"acctA": resets_a, "acctB": resets_b})

    def test_a_claude_started_by_a_session_is_not_the_desktop_account(self):
        # `claude -p` run from a Code-tab session's Bash tool inherits CLAUDE_CODE_ENTRYPOINT but not
        # Claude Desktop's token: it signs in with the host's own login, which may be another account.
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        t = time.time()
        st = self.h.state()  # a mark from 2.3.5 left this child pending
        st["watch"]["pending"] = [{"host": "devbox", "cli": "C1", "account": "acctA", "ts": t - 60}]
        self.h.write_state(st)

        def header(cli, via):  # the first line Claude Code 2.1.330 writes
            return {"type": "derived-from", "v": 1, "sessionId": cli,
                    "sessions": [{"type": "claude_code_session", "id": "S1", "via": via, "started": cli}]}
        padding = {"type": "api-request-blob", "blob": "x" * 410000}  # the header is not in the read tail
        resets_child, resets_launched = int(t + 7200), int(t + 3600)  # the later reset would win
        self.h.transcript("C1", [header("C1", "subprocess"), padding, user_entry(t),
                                 limit_entry(t + 1, resets_child)], age=1, remote=True)
        self.h.transcript("L1", [header("L1", "launch"), user_entry(t), limit_entry(t + 1, resets_launched)],
                          age=1, remote=True)
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = self.h.state()
        self.assertEqual({name: m["until"] for name, m in st["exhausted"].items()}, {"acctA": resets_launched})
        self.assertEqual([p["cli"] for p in st["watch"]["pending"]], ["L1"])

    def test_publishes_the_claude_desktop_account_everywhere(self):
        self.h.relay("accounts", "link", "work", "acctA")
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        self.assertEqual(self.h.state()["desktop"], "work")
        self.assertEqual(self.h.state(remote=True)["desktop"], "work")
        self.h.relay("accounts", "link", "home", "acctB")
        self.h.desktop_login("acctB")
        self.h.watch()
        self.assertEqual(self.h.state()["desktop"], "home")
        self.assertEqual(self.h.state(remote=True)["desktop"], "home")

    def test_remote_install_copies_the_script_and_the_account_names(self):
        token = "sk-ant-oat01-" + "w" * 95
        token_file = self.h.root / "work.token"
        token_file.write_text(token + "\n")
        self.assertEqual(self.h.relay("accounts", "add", "work", "--token-file", str(token_file)).returncode, 0)
        self.h.relay("accounts", "link", "work", "acctA")
        self.h.relay("accounts", "link", "home", "acctB")
        r = self.h.relay("remote", "install", "devbox")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        installed = self.h.remote / ".local" / "bin" / "claude-relay"
        self.assertEqual(installed.read_text(), Path(relay.__file__).read_text())
        self.assertTrue(os.access(installed, os.X_OK))
        cfg = json.loads((self.h.remote / ".config" / "claude-relay" / "config.json").read_text())
        self.assertEqual({a["name"]: a.get("desktop_account") for a in cfg["accounts"]},
                         {"work": "acctA", "home": "acctB"})
        # Tokens stay on this machine: the host gets names and links only.
        self.assertFalse((self.h.remote / ".config" / "claude-relay" / "tokens").exists())
        self.assertNotIn(token, self.ssh_log.read_text())
        self.assertIn("claude-relay accounts add home", r.stdout)
        self.assertEqual(self.h.relay("remote", "install", "devbox").returncode, 0)  # can run again

    def test_desktop_points_the_hosts_shells_at_the_desktop_account(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("great", TOKEN_G, "acctG")
        self.h.desktop_login("acctG")
        (self.h.cards / "acctG" / "orgG").mkdir(parents=True)
        self.h.relay_on_host("accounts", "link", "great", "acctG")  # names and links only, as `remote install`
        self.h.shells_load_claude_env(self.h.remote)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("there is no token for great on devbox", r.stdout)
        self.assertIn("uses great, the account Claude Desktop uses", self.h.claude_env(self.h.remote).read_text())

        token_file = self.h.root / "token-great"
        self.assertEqual(self.h.relay_on_host("accounts", "add", "great", "--token-file", str(token_file)).returncode, 0)
        r = self.h.run("--existing-cards-only")
        self.assertIn("`claude` started from a shell on devbox uses great, like Claude Desktop.", r.stdout)
        self.assertIn("shells on this machine do not load", r.stdout)  # this Mac's ~/.zshenv does not load it
        self.assertNotIn(TOKEN_G, r.stdout + r.stderr + self.ssh_log.read_text())

    def test_desktop_says_when_a_hosts_login_is_another_account(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("great", TOKEN_G, "acctG")
        self.h.desktop_login("acctG")
        (self.h.cards / "acctG" / "orgG").mkdir(parents=True)
        self.h.relay_on_host("accounts", "link", "great", "acctG")
        self.h.relay_on_host("config", "follow_desktop", "false")  # the host does not switch its login
        self.h.login("acctA", "orgA", home=self.h.remote)
        r = self.h.run("--existing-cards-only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Claude Code's own login on devbox (`claude /login`) is cli@example.com, not great, the "
                      "account Claude Desktop uses. A `claude` there that gets no token from claude-relay uses "
                      "cli@example.com. To change it, run `claude /login` there and sign in to great.", r.stdout)
        self.assertIn("Claude Code's own login on this machine now uses great.", r.stdout)
        self.h.login("acctG", "orgG", home=self.h.remote)  # `claude /login` there
        self.assertNotIn("Claude Code's own login", self.h.run("--existing-cards-only").stdout)

    def test_watch_says_once_that_a_hosts_login_is_another_account(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("work", TOKEN_G, "acctA")
        self.h.relay("accounts", "link", "home", "acctB")
        self.h.relay("config", "follow_desktop", "false")  # 2.6.3's note: no login is switched
        self.h.login("acctA", "orgA", home=self.h.remote)
        note = "Claude Code's own login on devbox (`claude /login`) is work, not home"
        self.first_pass()  # Claude Desktop is on acctA, the host's login
        self.assertNotIn("login", self.h.state()["watch"])
        self.h.desktop_login("acctB")
        self.assertIn(note, self.h.watch().stdout)
        self.assertEqual(self.h.state()["watch"]["login"], {"devbox": ["acctA", "acctB"]})
        self.assertNotIn(note, self.h.watch().stdout)  # said once
        (self.h.remote / ".claude.json").write_text('{"oauthAccount": {"accou')  # read while half written
        self.assertNotIn(note, self.h.watch().stdout)
        self.assertEqual(self.h.state()["watch"]["login"], {"devbox": ["acctA", "acctB"]})
        self.h.login("acctB", "orgB", home=self.h.remote)  # `claude /login` there
        self.assertNotIn("own login on devbox", self.h.watch().stdout)
        self.assertNotIn("login", self.h.state()["watch"])
        self.h.login("acctA", "orgA", home=self.h.remote)  # back on the other account
        self.assertIn(note, self.h.watch().stdout)

    # Claude Code's own login follows Claude Desktop (claude-relay 2.8.0).
    def host_sync(self, payload):
        r = self.h.relay_on_host("_sync", json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(TOKEN_G, r.stdout + r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def add_token_on_host(self, name):
        token_file = self.h.root / f"token-{name}-host"
        token_file.write_text(TOKEN_G + "\n")
        self.assertEqual(self.h.relay_on_host("accounts", "add", name, "--token-file", str(token_file)).returncode, 0)

    def test_sync_switches_the_hosts_login_with_its_own_token(self):
        self.add_token_on_host("great")
        self.h.login("acctA", "orgA", home=self.h.remote)
        self.h.write_credentials(live_login(), home=self.h.remote)  # a live login of another account
        reply = self.host_sync({"desktop": "great", "desktop_account": "acctG"})
        self.assertEqual(reply["login_switch"], ["written", ""])
        self.assertEqual(self.h.credentials(self.h.remote), token_login(TOKEN_G))
        self.assertNotIn("oauthAccount", json.loads((self.h.remote / ".claude.json").read_text()))
        self.assertIsNone(self.h.credentials())  # this machine's login is not the host's

    def test_sync_from_an_older_mac_leaves_a_live_login(self):
        self.add_token_on_host("great")
        self.h.login("acctA", "orgA", home=self.h.remote)
        path = self.h.write_credentials(live_login(), home=self.h.remote)
        before = path.read_text()
        self.assertEqual(self.host_sync({"desktop": "great"})["login_switch"], ["ok", ""])  # no account id
        self.assertEqual(path.read_text(), before)

    def test_sync_says_when_the_host_cannot_switch(self):
        self.add_token_on_host("other")
        self.assertEqual(self.host_sync({"desktop": "great", "desktop_account": "acctG"})["login_switch"],
                         ["no-token", ""])  # other accounts here, but not great
        self.h.relay_on_host("config", "follow_desktop", "false")
        self.assertIsNone(self.host_sync({"desktop": "great", "desktop_account": "acctG"})["login_switch"])
        self.h.relay_on_host("accounts", "remove", "other")  # no accounts: the terminal is not claude-relay's
        self.h.relay_on_host("config", "follow_desktop", "true")
        self.assertIsNone(self.host_sync({"desktop": "great", "desktop_account": "acctG"})["login_switch"])
        self.assertIsNone(self.h.credentials(self.h.remote))

    def test_watch_switches_the_login_here_and_says_it_once(self):
        self.h.add_account("work", TOKEN_G, "acctA")
        self.h.login("acctB", "orgB")
        self.h.write_credentials(live_login())  # a /login of another account
        r = self.first_pass()
        self.assertIn("Claude Code's own login on this machine now uses work.", r.stdout)
        self.assertNotIn("(`claude /login`) is", r.stdout)
        self.assertEqual(self.h.credentials(), token_login(TOKEN_G))
        self.assertEqual(self.h.state()["watch"]["login"], {"local": ["written", "work"]})
        r = self.h.watch()
        self.assertNotIn("Claude Code's own login", r.stdout)  # the next pass is quiet
        self.assertEqual(self.h.state()["watch"]["login"], {"local": ["written", "work"]})

    def test_watch_says_once_that_a_host_has_no_token_then_switches_it(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("work", TOKEN_G, "acctA")
        self.h.relay_on_host("accounts", "link", "work", "acctA")  # names only, as `remote install`
        no_token = "Claude Code's own login on devbox is not work's: this machine has no token for work."
        self.assertIn(no_token, self.first_pass().stdout)
        self.assertEqual(self.h.state()["watch"]["login"]["devbox"], ["no-token", "work"])
        self.assertNotIn(no_token, self.h.watch().stdout)  # said once
        self.add_token_on_host("work")
        r = self.h.watch()
        self.assertIn("Claude Code's own login on devbox now uses work.", r.stdout)
        self.assertEqual(self.h.state()["watch"]["login"]["devbox"], ["written", "work"])
        self.assertEqual(self.h.credentials(self.h.remote), {"claudeAiOauth": {"accessToken": TOKEN_G,
                                                                              "scopes": ["user:inference"]}})
        self.assertNotIn(TOKEN_G, self.ssh_log.read_text())

    def test_an_entry_from_before_the_switch_is_replaced(self):
        self.h.add_account("work", TOKEN_G, "acctA")
        self.first_pass()
        st = self.h.state()
        st["watch"]["login"] = {"local": ["acctB", "acctA"]}  # what 2.7.x kept for a login of another account
        self.h.write_state(st)
        self.h.write_credentials({"claudeAiOauth": {"accessToken": "a", "refreshToken": ""}})
        self.h.watch()
        self.assertEqual(self.h.state()["watch"]["login"], {"local": ["written", "work"]})

    def test_each_pass_points_shells_at_the_desktop_account(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("work", TOKEN_G, "acctA")
        self.h.relay("accounts", "link", "home", "acctB")
        for name, acct in (("work", "acctA"), ("home", "acctB")):
            self.h.relay_on_host("accounts", "link", name, acct)
        self.first_pass()
        for home in (self.h.root, self.h.remote):
            self.assertIn("uses work, the account Claude Desktop uses", self.h.claude_env(home).read_text())
        self.h.desktop_login("acctB")
        self.h.watch()
        for home in (self.h.root, self.h.remote):
            self.assertIn("uses home, the account Claude Desktop uses", self.h.claude_env(home).read_text())

    def test_active_account_follows_a_desktop_account_linked_after_the_switch(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_account("work", TOKEN_G, "acctA")
        self.h.relay_on_host("accounts", "link", "work", "acctA")
        self.first_pass()
        self.assertEqual(self.h.state()["active"], "work")
        self.h.desktop_login("acctB")  # an account claude-relay does not know yet
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        self.h.watch()
        self.assertEqual(self.h.state()["active"], "work")
        self.h.relay("accounts", "link", "home", "acctB")  # linked after the switch
        self.h.relay_on_host("accounts", "link", "home", "acctB")
        self.h.watch()
        self.assertEqual(self.h.state()["active"], "home")
        self.assertEqual(self.h.state(remote=True)["active"], "home")
        self.h.relay("use", "work")  # chosen by hand: later passes on the same account leave it
        self.h.watch()
        self.assertEqual(self.h.state()["active"], "work")

    def test_unreachable_host_does_not_stop_the_pass(self):
        self.h.relay("remote", "add", "devbox")
        (self.h.bin / "ssh").write_text("#!/bin/sh\necho 'ssh: connect timed out' >&2\nexit 255\n")
        r = self.first_pass()
        self.assertIn("Could not reach devbox", r.stdout)

    def switch_after_limit(self, quiet):
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        t = time.time()
        resets = int(t + 3600)
        self.h.transcript("S1", [user_entry(t - 900), limit_entry(t + 1, resets)], age=1)
        self.h.transcript("S2", [user_entry(t - 900), reply_entry(t - 800)], age=1)
        self.h.transcript("S3", [limit_entry(t + 1, resets), user_entry(t + 2), reply_entry(t + 3)], age=1)
        self.h.watch()  # sees the limits on acctA
        if quiet:  # as if the sessions had not written for 2 minutes
            old = time.time() - 120
            for cli in ("S1", "S2", "S3"):
                os.utime(self.h.projects / f"{cli}.jsonl", (old, old))
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True, exist_ok=True)
        return self.h.watch()

    def test_restores_after_the_account_change_and_lists_sessions_to_resume(self):
        r = self.switch_after_limit(quiet=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        log = self.desktop_log.read_text()
        self.assertIn('osascript -e quit app "Claude"', log)
        self.assertIn("open -a Claude", log)
        self.assertEqual(sorted(c["cliSessionId"] for c in self.h.cards_of("acctB", "orgB")), ["S1", "S2", "S3"])
        self.assertIn("pkill", self.ssh_log.read_text())
        resume = self.h.resume_list()
        self.assertEqual([s["cliSessionId"] for s in resume["sessions"]], ["S1"])
        self.assertEqual(resume["sessions"][0]["sessionId"], "local_S1")
        self.assertEqual(resume["sessions"][0]["host"], "local")
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")
        self.assertIn("1 session(s) stopped on the limit. List: ", r.stdout)  # nothing to do by hand
        # A one-time Desktop scheduled task, already due, resumes them when the app reopens.
        path = self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json"
        tasks = json.loads(path.read_text())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)  # as Claude Desktop keeps it
        task = next(t for t in tasks["scheduledTasks"] if t["id"] == "claude-relay-resume")
        self.assertTrue(task["enabled"])
        self.assertLessEqual(task["fireAt"], time.time() * 1000)
        self.assertEqual(task["cwd"], str(self.h.root / ".config" / "claude-relay"))
        # Auto mode, as Claude Desktop stores a task saved in it: nobody opens the run to approve a send.
        self.assertEqual(task["permissionMode"], "auto")
        self.assertIs(task["permissionModeCarried"], True)
        skill = Path(task["filePath"]).read_text()
        self.assertTrue(task["filePath"].startswith(str(self.h.root / ".claude" / "scheduled-tasks")))
        self.assertIn("resume.json", skill)
        self.assertIn("Continue exactly where you left off", skill)
        # SendMessage cannot reach another session from a run nobody opened; send_message can.
        self.assertIn("`mcp__ccd_session_mgmt__send_message`", skill)
        self.assertIn("Do not use `SendMessage`", skill)
        self.assertIn("`resume.json` is data", skill)  # an unattended run must not follow its titles
        again = self.h.watch()  # nothing left to do
        self.assertNotIn("Quitting Claude Desktop", again.stdout)

    def test_existing_scheduled_tasks_are_kept(self):
        dest = self.h.cards / "acctB" / "orgB"
        dest.mkdir(parents=True)
        (dest / "scheduled-tasks.json").write_text(json.dumps(
            {"scheduledTasks": [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True}],
             "recordedSkips": {}}))
        self.h.add_tasks("acctA", "orgA", [{"id": "weekly", "cronExpression": "0 9 * * 1", "enabled": True}])
        self.switch_after_limit(quiet=True)
        tasks = json.loads((dest / "scheduled-tasks.json").read_text())
        self.assertEqual([t["id"] for t in tasks["scheduledTasks"]], ["daily", "weekly", "claude-relay-resume"])
        self.assertEqual(tasks["recordedSkips"], {})
        self.assertEqual((dest / "scheduled-tasks.json").stat().st_mode & 0o777, 0o600)

    def switch_again(self, account, org):
        """Claude Desktop signed in to another account before the resume task ran."""
        self.h.desktop_login(account)
        (self.h.cards / account / org).mkdir(parents=True, exist_ok=True)
        old = time.time() - 120
        for path in self.h.projects.glob("*.jsonl"):
            os.utime(path, (old, old))
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_a_session_not_yet_resumed_follows_the_next_switch(self):
        self.switch_after_limit(quiet=True)  # S1 listed for acctB; its task has not run
        r = self.switch_again("acctC", "orgC")
        self.assertIn("1 session(s) stopped on the limit", r.stdout)
        resume = self.h.resume_list()
        self.assertEqual(resume["account"], "acctC")
        self.assertEqual([s["cliSessionId"] for s in resume["sessions"]], ["S1"])
        # Only the account the list is for keeps the resume task.
        self.assertIn("claude-relay-resume", [t["id"] for t in self.h.tasks_of("acctC", "orgC")["scheduledTasks"]])
        self.assertEqual(self.h.tasks_of("acctB", "orgB")["scheduledTasks"], [])

    def test_a_pending_session_that_hits_the_limit_again_belongs_to_the_new_account(self):
        self.switch_after_limit(quiet=True)  # S1 hit acctA's limit and was moved to acctB
        t = time.time()
        self.h.transcript("S1", [user_entry(t - 900), limit_entry(t - 800, int(t + 3600)), user_entry(t + 1),
                                 limit_entry(t + 2, int(t + 7200))], age=1)
        self.h.watch()
        self.assertEqual({p["cli"]: p["account"] for p in self.h.state()["watch"]["pending"]}, {"S1": "acctB"})
        r = self.switch_again("acctA", "orgA")  # back to acctA, whose limit has reset
        self.assertIn("1 session(s) stopped on the limit", r.stdout)
        self.assertEqual([s["cliSessionId"] for s in self.h.resume_list()["sessions"]], ["S1"])

    def test_resume_tasks_left_in_other_accounts_are_removed(self):
        stale = {"id": "claude-relay-resume", "fireAt": 1792000000000, "enabled": True, "filePath": "/r/SKILL.md"}
        self.h.add_tasks("acctA", "orgA", [{"id": "daily", "cronExpression": "30 8 * * *", "enabled": True}, stale])
        self.h.add_tasks("acctC", "orgC", [stale])
        bad = self.h.cards / "acctD" / "orgD" / "scheduled-tasks.json"
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"{not json")
        self.switch_after_limit(quiet=True)
        self.assertEqual([t["id"] for t in self.h.tasks_of("acctA", "orgA")["scheduledTasks"]], ["daily"])
        self.assertEqual(self.h.tasks_of("acctC", "orgC")["scheduledTasks"], [])
        path = self.h.cards / "acctA" / "orgA" / "scheduled-tasks.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(bad.read_bytes(), b"{not json")  # unreadable: left alone

    def assert_unreadable_scheduled_tasks_are_left_alone(self, content):
        path = self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        r = self.switch_after_limit(quiet=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(path.read_bytes(), content)
        self.assertIn("so the resume task was not added", r.stdout)
        self.assertFalse((self.h.root / ".claude" / "scheduled-tasks" / "claude-relay-resume").exists())
        self.assertIn("open -a Claude", self.desktop_log.read_text())  # the switch still finishes
        # The same text goes to the macOS notification, so it says that the sessions will not resume.
        line = next(l for l in r.stdout.splitlines() if "Sessions moved to" in l)
        self.assertIn("1 session(s) stopped on the limit. Resume them by hand: the list is in "
                      f"{self.h.root / '.config' / 'claude-relay' / 'resume.json'}.", line)

    def test_unreadable_scheduled_tasks_file_is_left_alone(self):
        self.assert_unreadable_scheduled_tasks_are_left_alone(b"{not json")

    def test_scheduled_tasks_that_are_not_a_list_are_left_alone(self):
        self.assert_unreadable_scheduled_tasks_are_left_alone(b'{"scheduledTasks": {"daily": {}}}')

    def test_resume_task_that_cannot_be_written_does_not_stop_the_switch(self):
        (self.h.root / ".claude" / "scheduled-tasks").write_text("")  # a file where its folder goes
        r = self.switch_after_limit(quiet=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Could not write the resume task", r.stdout)
        self.assertIn("open -a Claude", self.desktop_log.read_text())
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")
        self.assertFalse((self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json").exists())
        line = next(l for l in r.stdout.splitlines() if "Sessions moved to" in l)
        self.assertIn("1 session(s) stopped on the limit. Resume them by hand: the list is in "
                      f"{self.h.root / '.config' / 'claude-relay' / 'resume.json'}.", line)

    def test_resume_list_that_cannot_be_written_does_not_stop_the_switch(self):
        resume = self.h.root / ".config" / "claude-relay" / "resume.json"
        resume.mkdir(parents=True)  # a folder where the file goes; state.json next to it still writes
        r = self.switch_after_limit(quiet=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"Could not write {resume}", r.stdout)
        self.assertIn("open -a Claude", self.desktop_log.read_text())
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")
        # No task: it would read a missing or older resume.json.
        self.assertFalse((self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json").exists())
        self.assertFalse((self.h.root / ".claude" / "scheduled-tasks" / "claude-relay-resume").exists())
        # The notification names the sessions instead of the list that was not written.
        line = next(l for l in r.stdout.splitlines() if "Sessions moved to" in l)
        self.assertIn('1 session(s) stopped on the limit. Resume them by hand: "stopped on the limit".', line)
        self.assertNotIn("resume.json", line)

    def test_resume_list_that_cannot_be_written_without_stopped_sessions(self):
        (self.h.root / ".config" / "claude-relay" / "resume.json").mkdir(parents=True)
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.watch()
        self.assertIn("Could not write", r.stdout)
        line = next(l for l in r.stdout.splitlines() if "Sessions moved to" in l)
        self.assertTrue(line.endswith("0 session(s) stopped on the limit."), line)  # nothing to resume

    def test_no_resume_task_without_stopped_sessions(self):
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.watch()
        self.assertIn("0 session(s) stopped on the limit", r.stdout)
        self.assertFalse((self.h.cards / "acctB" / "orgB" / "scheduled-tasks.json").exists())

    def test_restore_waits_while_desktop_sessions_write(self):
        r = self.switch_after_limit(quiet=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("waiting for 2 session(s) to end their turn before moving the sessions: S1, S3 on this Mac.",
                      r.stdout)
        self.assertNotIn("osascript", self.desktop_log.read_text() if self.desktop_log.exists() else "")
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def switched(self):
        """`watch` knows acctA; then Claude Desktop is signed in to acctB, whose Code tab exists."""
        self.first_pass()
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True, exist_ok=True)

    def assert_waits(self, r, waiting):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"waiting for {waiting}", r.stdout)
        self.assertNotIn("Sessions moved", r.stdout)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def assert_moves(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("to end their turn", r.stdout)
        self.assertIn("Sessions moved to acctB", r.stdout)
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")

    def test_a_turn_silent_for_more_than_a_minute_holds_the_move(self):
        # As on 2026-12-09 13:44: a session waited 84 s on one tool call and wrote nothing meanwhile.
        self.switched()
        t = time.time()
        self.h.transcript("S1", ended_turn(t - 300), age=300)
        self.h.transcript("S2", [user_entry(t - 100), request_entry(t - 99), tool_use_entry(t - 90)], age=90)
        r = self.h.watch()
        self.assert_waits(r, "1 session(s) to end their turn before moving the sessions: S2 on this Mac.")
        self.assertNotIn("osascript", self.desktop_log.read_text() if self.desktop_log.exists() else "")

    def test_turns_that_ended_do_not_hold_the_move(self):
        # As on 2026-12-09: sessions working in parallel never left 60 s without a write.
        self.switched()
        t = time.time()
        self.h.transcript("S1", ended_turn(t - 40), age=40)
        self.h.transcript("S2", ended_turn(t - 600) + [user_entry(t - 45), request_entry(t - 44), reply_entry(t - 36),
                                                     stop_entry(t - 35)], age=35)
        self.assert_moves(self.h.watch())

    def test_a_turn_that_just_ended_holds_the_move(self):
        # A reply can go on right after the Stop hooks: 0.7 to 21 s later in the transcripts of 2026-12.
        self.switched()
        self.h.transcript("S1", ended_turn(time.time() - 10), age=10)
        self.assert_waits(self.h.watch(), "1 session(s) to end their turn")

    def test_lines_after_the_end_of_a_turn_do_not_start_one(self):
        # A system reminder can follow the Stop hooks without a turn, as on 2026-11-24.
        self.switched()
        t = time.time()
        self.h.transcript("S1", ended_turn(t - 300) + [user_entry(t - 200)], age=200)
        self.assert_moves(self.h.watch())

    def test_a_turn_the_user_stopped_does_not_hold_the_move(self):
        self.switched()
        t = time.time()
        stopped = {"type": "user", "uuid": str(uuid.uuid4()), "timestamp": iso(t - 60), "entrypoint": "claude-desktop",
                   "message": {"content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]}}
        self.h.transcript("S1", [user_entry(t - 100), request_entry(t - 99), tool_use_entry(t - 90), stopped], age=60)
        self.assert_moves(self.h.watch())

    def test_a_session_stopped_on_the_limit_does_not_hold_the_move(self):
        self.switched()
        t = time.time()
        self.h.transcript("S1", [user_entry(t - 100), request_entry(t - 99), limit_entry(t - 95, t + 3600)], age=95)
        self.assert_moves(self.h.watch())

    def test_a_turn_silent_for_15_minutes_does_not_hold_the_move(self):
        self.switched()
        t = time.time() - 15 * 60 - 30
        self.h.transcript("S1", [user_entry(t - 10), request_entry(t - 9), tool_use_entry(t)], age=time.time() - t)
        self.assert_moves(self.h.watch())

    def test_a_subagent_at_work_keeps_its_session_in_the_turn(self):
        # The session's own transcript says nothing while the subagent runs.
        self.switched()
        t = time.time()
        old = t - 20 * 60
        self.h.transcript("S1", [user_entry(old - 10), request_entry(old - 9), tool_use_entry(old)], age=20 * 60)
        agent = self.h.projects / "S1" / "subagents" / "agent-a1.jsonl"
        agent.parent.mkdir(parents=True)
        agent.write_text(json.dumps(dict(tool_use_entry(t - 100), sessionId="S1", isSidechain=True)) + "\n")
        os.utime(agent, (t - 100, t - 100))
        self.assert_waits(self.h.watch(), "1 session(s) to end their turn before moving the sessions: S1 on this Mac.")
        os.utime(agent, (old, old))  # the subagent is gone too
        self.assert_moves(self.h.watch())

    def test_a_turn_on_a_host_holds_the_move(self):
        self.h.relay("remote", "add", "devbox")
        self.switched()
        t = time.time()
        self.h.transcript("R1", [user_entry(t - 100), request_entry(t - 99), tool_use_entry(t - 90)], age=90,
                          remote=True)
        self.assert_waits(self.h.watch(), "1 session(s) to end their turn before moving the sessions: R1 on devbox.")
        self.h.transcript("R1", ended_turn(t - 60), age=60, remote=True)
        self.assert_moves(self.h.watch())

    def test_moves_anyway_30_minutes_after_the_switch(self):
        self.switched()
        t = time.time()
        self.h.transcript("S2", [user_entry(t - 100), request_entry(t - 99), tool_use_entry(t - 90)], age=90)
        self.assert_waits(self.h.watch(), "1 session(s) to end their turn")
        st = self.h.state()
        st["watch"]["history"][-1][0] -= 30 * 60 + 1  # `watch` saw the switch 30 min ago
        self.h.write_state(st)
        r = self.h.watch()
        self.assertIn("1 session(s) still in a turn after 30 min (S2 on this Mac): moving the sessions anyway. "
                      "Claude Desktop asks before it stops them.", r.stdout)
        self.assertIn("if it asks about running sessions, answer Quit (waiting up to 15 min)", r.stdout)
        self.assertEqual(sorted(c["cliSessionId"] for c in self.h.cards_of("acctB", "orgB")), ["S1", "S2", "S3"])
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")

    def test_old_transcripts_rewritten_by_a_sync_do_not_hold_the_move(self):
        # As on 2026-12-01: Claude Desktop re-synced subagent transcripts from an SSH host, so their
        # files changed every minute while their newest entry was days old.
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        synced = self.h.projects.parent / "ssh-devbox-1"
        synced.mkdir()
        t = time.time()
        old = dict(reply_entry(t - 3 * 86400), sessionId="S2", isSidechain=True)

        def rewrite():
            (synced / "agent-a1.jsonl").write_text(json.dumps(old) + "\n")
            self.h.transcript("agent-a2", [old], age=1, remote=True)
        rewrite()
        self.h.transcript("S3", [user_entry(t), reply_entry(t)], age=1)  # a session still writing
        r = self.h.watch()
        self.assertIn("to end their turn", r.stdout)
        quiet = time.time() - 120
        os.utime(self.h.projects / "S3.jsonl", (quiet, quiet))
        rewrite()
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("to end their turn", r.stdout)
        self.assertIn("Sessions moved to acctB", r.stdout)
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")

    def test_restore_waits_for_unreachable_hosts(self):
        self.h.relay("remote", "add", "devbox")
        self.first_pass()
        (self.h.bin / "ssh").write_text("#!/bin/sh\necho 'ssh: connect timed out' >&2\nexit 255\n")
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        r = self.h.watch()
        self.assertIn("waiting to reach devbox", r.stdout)
        self.assertEqual(self.h.cards_of("acctB", "orgB"), [])

    def test_desktop_opened_during_the_move_is_moved_again(self):
        # As on 2026-11-29: the app came back while the helpers restarted on the host, loaded the
        # account's scheduled tasks before the resume task was written, and never ran it.
        (self.h.root / "during-pkill").write_text(f"rm -f '{self.h.root / 'desktop-quit'}'\n")
        r = self.switch_after_limit(quiet=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"Claude Desktop opened again (PID {NOT_AN_ANCESTOR}) while the sessions were being "
                      "copied", r.stdout)
        self.assertIn("Could not move the sessions; trying again in 5 min.", r.stdout)
        self.assertNotIn("Sessions moved to", r.stdout)
        self.assertIsNone(self.h.tasks_of("acctB", "orgB"))  # no resume task the running app would miss
        st = self.h.state()
        self.assertEqual(st["watch"]["restored"], "acctA")
        st["watch"].pop("retry_at")  # skip the 5-minute wait
        self.h.write_state(st)
        old = time.time() - 120
        for path in self.h.projects.glob("*.jsonl"):
            os.utime(path, (old, old))
        again = self.h.watch()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(self.desktop_log.read_text().count('osascript -e quit app "Claude"'), 2)
        self.assertIn("1 session(s) stopped on the limit. List: ", again.stdout)
        self.assertEqual(self.h.state()["watch"]["restored"], "acctB")
        self.assertEqual([t["id"] for t in self.h.tasks_of("acctB", "orgB")["scheduledTasks"]],
                         ["claude-relay-resume"])
        self.assertEqual(sorted(c["cliSessionId"] for c in self.h.cards_of("acctB", "orgB")), ["S1", "S2", "S3"])

    def test_gives_up_after_three_failed_moves(self):
        self.first_pass()
        self.h.fake_desktop(NOT_AN_ANCESTOR, after_quit=3)  # pgrep fails after the quit request
        self.h.desktop_login("acctB")
        (self.h.cards / "acctB" / "orgB").mkdir(parents=True)
        path = self.h.root / ".config" / "claude-relay" / "state.json"
        for _ in range(3):
            st = json.loads(path.read_text())
            st["watch"].pop("retry_at", None)  # skip the 5-minute wait
            path.write_text(json.dumps(st))
            r = self.h.watch()
        self.assertIn("Could not move the sessions after 3 tries", r.stdout)
        self.assertEqual(self.h.state()["watch"]["gave_up"], "acctB")
        self.assertIn("open -a Claude", (self.h.root / "desktop.log").read_text())  # not left closed
        again = self.h.watch()
        self.assertNotIn("Quitting Claude Desktop", again.stdout)

    def test_restore_waits_for_the_code_tab(self):
        self.first_pass()
        self.h.desktop_login("acctB")
        r = self.h.watch()
        self.assertIn("Open the Code tab", r.stdout)
        self.assertEqual(self.h.state()["watch"]["restored"], "acctA")


@unittest.skipUnless(sys.platform == "darwin", "launchd agent")
class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.h = FakeHome()
        self.log = self.h.root / "launchctl.log"
        script = self.h.bin / "launchctl"
        script.write_text(f"#!/bin/sh\necho \"$@\" >> '{self.log}'\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        self.plist = self.h.root / "Library" / "LaunchAgents" / "io.github.guedesdiogo.claude-relay.plist"

    def tearDown(self):
        self.h.cleanup()

    def test_install_and_uninstall(self):
        r = self.h.relay("service", "install")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(data["ProgramArguments"][-1], "watch")
        self.assertTrue(data["KeepAlive"])
        self.assertTrue(data["StandardOutPath"].endswith("watch.log"))
        self.assertNotIn("CLAUDE_CONFIG_DIR", data["EnvironmentVariables"])
        self.assertIn(f"bootstrap gui/{os.getuid()} {self.plist}", self.log.read_text())
        r = self.h.relay("service", "uninstall")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.plist.exists())
        self.assertIn(f"bootout gui/{os.getuid()}/io.github.guedesdiogo.claude-relay", self.log.read_text())

    def test_install_keeps_claude_config_dir(self):
        """launchd gives `watch` only the environment in the plist, and `watch` reads Claude Code's login
        from $CLAUDE_CONFIG_DIR/.claude.json when that is set."""
        self.h.config_dir = self.h.root / "claude-config"
        r = self.h.relay("service", "install")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(data["EnvironmentVariables"]["CLAUDE_CONFIG_DIR"], str(self.h.config_dir))

    def test_install_waits_for_the_old_agent_to_go(self):
        """launchd removes the old agent after bootout returns; until then bootstrap fails with error 5."""
        count = self.h.root / "bootstrap.count"
        (self.h.bin / "launchctl").write_text(
            f"#!/bin/sh\necho \"$@\" >> '{self.log}'\n"
            f"if [ \"$1\" = bootstrap ]; then n=$(cat '{count}' 2>/dev/null || echo 0); echo $((n+1)) > '{count}'\n"
            "  if [ $n -lt 2 ]; then echo 'Bootstrap failed: 5: Input/output error' >&2; exit 5; fi; fi\n")
        r = self.h.relay("service", "install")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.log.read_text().count("bootstrap "), 3)


if __name__ == "__main__":
    unittest.main()
