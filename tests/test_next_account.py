"""The next account: `watch`'s notification, the dashboard and `claude-relay run` name the same one, in the same home,
and `run` on an SSH host too."""
import json
import re
import subprocess
import sys
import time
import unittest

from test_relay import CLI, FAKE, TOKEN_A, Env, load_module
from test_watch import WatchHome, limit_entry

relay = load_module()
DAY = 86400
NO_NAME = "0123456789ab"
NONE = "no account"
# `notify` is silent in the tests and on Linux, so this one prints.
WATCH_ONCE = """import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("claude_relay", sys.argv[1])
relay = importlib.util.module_from_spec(importlib.util.spec_from_loader("claude_relay", loader))
loader.exec_module(relay)
relay.notify = lambda cfg, title, text: print("NOTICE", text)
sys.exit(relay.main(["watch", "--once"]))
"""


class ThreeAccounts(WatchHome):
    """`work`, `home` and `lab`, in this order. Claude Desktop is on `work`, or on `desktop`, and a session just
    stopped there on the weekly limit; `watch` has not seen it yet."""

    def __init__(self, active="work", desktop="acct-work", not_linked=()):
        super().__init__()
        self.now = time.time()
        self.extra_env.update(CLAUDE_RELAY_CLAUDE_BIN=str(FAKE), FAKE_SCENARIO="exit")
        accounts = [{"name": n, "store": "file"} for n in ("work", "home", "lab")]
        for a in accounts:
            if a["name"] not in not_linked:
                a["desktop_account"] = f"acct-{a['name']}"
        self.config = {"accounts": accounts}
        self.configure(self.root, self.config)
        self.host = None
        self.desktop_login(desktop)
        self.add_card(desktop, "org", "S1", last=int(self.now * 1000))
        self.transcript("S1", [limit_entry(self.now - 5, int(self.now + 2 * DAY))], age=1)
        self.data = {"active": active, "usage": {}, "exhausted": {}, "cleared": {}, "desktop_at": self.now - 20,
                     "desktop": relay.desktop_key(self.config, desktop),
                     "watch": {"history": [[self.now - 3600, desktop]], "since": {"local": self.now - 60},
                               "restored": desktop}}

    def configure(self, machine, config):
        folder = machine / ".config" / "claude-relay"
        (folder / "tokens").mkdir(parents=True, exist_ok=True)
        for a in config["accounts"]:
            (folder / "tokens" / a["name"]).write_text(TOKEN_A)
        (folder / "config.json").write_text(json.dumps(config))

    def add_host(self):
        """An SSH host with the same accounts, tokens and active account, and no usage yet."""
        self.fake_remote_ssh()
        self.configure(self.remote, self.config)
        self.configure(self.root, dict(self.config, remotes=["devbox"]))
        self.host = {"active": self.data["active"], "usage": {}, "exhausted": {}, "cleared": {}}

    def week(self, name, used, resets_in=3 * DAY, **where):
        self.window(name, "seven_day", used, resets_in, **where)

    def window(self, name, key, used, resets_in, on_host=False, age=60):
        usage = (self.host if on_host else self.data)["usage"]
        usage.setdefault(name, {"updated": self.now - age})[key] = {
            "used": used, "resets_at": int(self.now + resets_in), "at": self.now - age}

    def mark(self, name, reason="hit its weekly limit"):
        self.data["exhausted"][name] = {"until": self.now + DAY, "reason": reason, "since": self.now - 600}

    def ok(self, r):
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)
        return r.stdout

    def notified(self):
        self.write_state(self.data)
        if self.host:
            self.write_state(self.host, remote=True)
        out = self.ok(subprocess.run([sys.executable, "-c", WATCH_ONCE, str(CLI)], capture_output=True, text=True,
                                     env=self.env()))
        notice = next(line for line in out.splitlines() if line.startswith("NOTICE") and "weekly limit until" in line)
        if "No other Claude Desktop account is free." in notice:
            return NONE
        return re.search(r"Sign Claude Desktop in to (.+); claude-relay will move your sessions\.", notice).group(1)

    def snapshot(self):
        return json.loads(self.ok(self.relay("dashboard", "--json")))

    def ranks(self):
        return {a["name"]: a["next_rank"] for a in self.snapshot()["accounts"]}

    def on_the_page(self):
        return next((name for name, rank in self.ranks().items() if rank == 1), NONE)

    def started(self, on_host=False):
        log = self.root / ("host.log" if on_host else "fake.log")
        log.write_text("")
        self.extra_env["FAKE_LOG"] = str(log)
        r = self.relay_on_host("run") if on_host else self.relay("run")
        if r.returncode == 2 and "no account is available right now" in r.stderr:
            return NONE
        self.ok(r)
        return next(json.loads(line)["account"] for line in log.read_text().splitlines() if '"argv"' in line)


class SameAccountTests(unittest.TestCase):
    def home(self, **about):
        h = ThreeAccounts(**about)
        self.addCleanup(h.cleanup)
        return h

    def assertNamed(self, h, name, run=None):
        """The three commands, one after the other. `run`: what `claude-relay run` does instead."""
        self.assertEqual({"watch": h.notified(), "page": h.on_the_page(), "run": h.started()},
                         {"watch": name, "page": name, "run": run or name})

    def test_the_least_used_week_wins_over_the_order(self):
        h = self.home()
        h.week("home", 82)
        h.week("lab", 12)
        self.assertNamed(h, "lab")

    def test_the_order_breaks_a_tie(self):
        h = self.home()
        h.week("home", 30)
        h.week("lab", 30)
        self.assertNamed(h, "home")

    def test_the_order_decides_when_nothing_is_measured(self):
        self.assertNamed(self.home(), "home")

    def test_a_measured_week_comes_before_one_that_is_not(self):
        h = self.home()
        h.week("lab", 60)
        self.assertNamed(h, "lab")

    def test_a_week_that_has_reset_counts_as_unused(self):
        h = self.home()
        h.week("home", 94)
        h.week("lab", 97, resets_in=-DAY)
        self.assertNamed(h, "lab")

    def test_an_account_at_the_threshold_is_not_named(self):
        h = self.home()
        h.week("home", 20)
        h.window("home", "five_hour", 96, 3600)
        h.week("lab", 60)
        self.assertNamed(h, "lab")

    def test_the_active_account_comes_before_a_less_used_one(self):
        h = self.home(active="lab")
        h.week("home", 20)
        h.week("lab", 45)
        self.assertNamed(h, "lab")

    def test_an_active_account_that_is_blocked_is_not_named(self):
        h = self.home(active="lab")
        h.week("home", 20)
        h.mark("lab")
        self.assertNamed(h, "home")

    def test_a_refused_token_stops_only_run(self):
        h = self.home()
        h.mark("home")
        h.mark("lab", relay.TOKEN_REJECTED)
        self.assertNamed(h, "lab", run=NONE)

    def test_a_refused_token_comes_last(self):
        h = self.home(active="lab")
        h.week("home", 90)
        h.mark("lab", relay.TOKEN_REJECTED)
        self.assertNamed(h, "home")

    def test_a_refused_token_does_not_hide_the_threshold(self):
        h = self.home()
        h.mark("home")
        h.mark("lab", relay.TOKEN_REJECTED)
        h.week("lab", 97)
        self.assertNamed(h, NONE)

    def test_no_account_is_named_when_every_one_is_blocked(self):
        h = self.home()
        h.mark("home")
        h.mark("lab")
        self.assertNamed(h, NONE)

    def test_an_account_with_no_name_is_the_last_resort(self):
        h = self.home()
        h.add_card(NO_NAME, "org", "S2", last=int((h.now - 90 * DAY) * 1000))  # no recent session: no row of its own
        h.mark("home")
        self.assertEqual(h.notified(), "lab")
        self.assertNotIn("unlinked 01234567", h.ranks())
        h = self.home()
        h.add_card(NO_NAME, "org", "S2", last=int((h.now - 90 * DAY) * 1000))
        h.mark("home")
        h.mark("lab")
        self.assertNamed(h, "unlinked 01234567", run=NONE)

    def test_an_account_with_no_name_that_is_blocked_is_not_named(self):
        h = self.home()
        h.add_card(NO_NAME, "org", "S2", last=int(h.now * 1000))
        for name in ("home", "lab", NO_NAME):
            h.mark(name)
        self.assertNamed(h, NONE)

    def test_an_account_that_is_not_linked_may_be_the_one_that_stopped(self):
        h = self.home(active="work", desktop=NO_NAME, not_linked=("work", "home"))
        h.week("home", 10)
        h.week("lab", 50)
        self.assertEqual((h.notified(), h.on_the_page()), ("lab", "lab"))

    def test_an_account_that_is_not_linked_is_named_when_claude_desktop_has_a_name(self):
        h = self.home(not_linked=("lab",))
        h.week("home", 50)
        h.week("lab", 10)
        self.assertNamed(h, "lab")


class HostTests(unittest.TestCase):
    """`run` on an SSH host ranks by what every machine measured, so it starts where the Mac says."""

    def setUp(self):
        self.h = ThreeAccounts()
        self.addCleanup(self.h.cleanup)
        self.h.add_host()

    def assertNamed(self, name):
        named = {"watch": self.h.notified(), "page": self.h.on_the_page(), "run on the host": self.h.started(on_host=True)}
        self.assertEqual(named, dict.fromkeys(named, name))

    def test_measured_only_on_the_mac(self):
        self.h.week("home", 82)
        self.h.week("lab", 12)
        self.assertNamed("lab")

    def test_measured_only_on_the_host(self):
        self.h.week("home", 82, on_host=True)
        self.h.week("lab", 12, on_host=True)
        self.assertNamed("lab")

    def test_the_host_used_an_account_further(self):
        self.h.week("home", 30)
        self.h.week("home", 90, on_host=True)
        self.h.week("lab", 60, on_host=True)
        self.assertNamed("lab")

    def test_at_the_threshold_on_the_mac(self):
        self.h.week("home", 97)
        self.assertNamed("lab")

    def test_an_old_value_seen_again_later_does_not_win(self):
        self.h.week("home", 60, age=3600)
        self.h.week("lab", 40)
        self.h.week("home", 20, on_host=True, age=30)
        self.assertNamed("lab")


class RankTests(unittest.TestCase):
    def setUp(self):
        self.h = ThreeAccounts()
        self.addCleanup(self.h.cleanup)
        self.h.week("home", 40)
        self.h.mark("lab", relay.TOKEN_REJECTED)

    def ranks(self, **state):
        self.h.write_state(dict(self.h.data, **state))
        return self.h.ranks()

    def test_the_account_in_use_has_no_rank(self):
        expected = {"work": None, "home": 1, "lab": 2}
        self.assertEqual(self.ranks(), expected)
        self.assertEqual(self.ranks(desktop_at=self.h.now - 3 * 3600), expected)  # `watch` stopped: the last one seen

    def test_without_a_claude_desktop_account_it_is_the_order_of_run(self):
        self.assertEqual(self.ranks(desktop=None, desktop_at=None), {"work": 1, "home": 2, "lab": None})
        self.assertEqual([a["name"] for a in self.h.snapshot()["accounts"] if a["is_next_run"]], ["work"])

    def test_the_export_has_it(self):
        self.ranks()
        path = self.h.root / "export.html"
        self.h.ok(self.h.relay("dashboard", "--export", str(path)))
        data = json.loads(re.search(r'id="data">(.*?)</script>', path.read_text(), re.S).group(1))
        self.assertEqual({a["name"]: a["next_rank"] for a in data["accounts"]}, {"work": None, "home": 1, "lab": 2})


class RunningTests(unittest.TestCase):
    """`run` in the middle of a session, on `a`, which reaches the threshold."""

    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.cleanup)
        for name in ("a", "b", "c"):
            self.e.add(name, TOKEN_A)
        week = {"resets_at": time.time() + DAY}
        self.e.write_state({"active": "a", "exhausted": {}, "usage": {
            "b": {"seven_day": dict(week, used=70)}, "c": {"seven_day": dict(week, used=10)}}})

    def accounts(self):
        r = self.e.relay("run", "fix the bug", FAKE_SCENARIO="threshold")
        self.assertEqual(r.returncode, 0, r.stderr)
        return [c["account"] for c in self.e.calls()], r.stderr

    def test_it_moves_to_the_least_used_week(self):
        accounts, said = self.accounts()
        self.assertEqual(accounts, ["a", "c"])
        self.assertIn("switching to 'c'", said)

    def test_it_goes_on_to_the_next_one_when_there_is_no_token(self):
        (self.e.home_cfg / "tokens" / "c").unlink()
        accounts, said = self.accounts()
        self.assertEqual(accounts, ["a", "b"])
        self.assertIn("no token stored for 'c'", said)


if __name__ == "__main__":
    unittest.main()
