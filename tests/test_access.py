"""Tests for `claude-relay artifacts access` and `artifacts pending`: what each destination account was given."""
import json
import re
import shutil
import unittest

from test_artifacts import art
from test_dashboard import DAY, DashHome, relay

HOUR = 3600


def url(name):
    return f"https://claude.ai/artifact/{name}"


class AccessCase(unittest.TestCase):
    def setUp(self):
        self.h = DashHome()
        self.now = self.h.now
        self.h.config("work", "home", "lab", "studio")
        self.h.watch_state("home")
        self.items = {}

    def tearDown(self):
        self.h.cleanup()

    def artifact(self, name, age=HOUR, owner="work", session_age=HOUR, card=True, **extra):
        """An artifact in the index, listed by its session's card."""
        at = int((self.now - age) * 1000)
        self.items[url(name)] = dict({"owner": owner, "account": f"acct-{owner}", "title": name.title(),
                                      "session": name, "sessionId": f"local_{name}", "updatedAt": at}, **extra)
        self.items[url(name)] = {k: v for k, v in self.items[url(name)].items() if v is not None}
        if card:
            self.h.session(owner, name, age=session_age, publishedArtifacts=[art(name, at)])
        self.index()

    def index(self, shared=()):
        self.h.write("artifacts.json", {"items": self.items, "shared": {url(n): self.now for n in shared},
                                        "emails": {"home": "home@example.com"}})

    def access(self, *names, to="home", state="sent"):
        return self.h.relay("artifacts", "access", *[url(n) for n in names], "--to", to, "--state", state)

    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def refused(self, r, text):
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(text, r.stderr)

    def file(self):
        return self.h.relay_home / "artifact-access.json"

    def states(self, name):
        snap = self.h.snapshot()
        return next(a["access"] for a in snap["artifacts"] if a["url"] == url(name))

    def pending(self, to="home", *extra):
        return re.findall(r"claude\.ai/artifact/(\w+)", self.ok(self.h.relay("artifacts", "pending", "--to", to, *extra)))


class RecordTests(AccessCase):
    def test_three_destinations_are_independent(self):
        self.artifact("one")
        self.assertEqual(self.states("one"), {"work": "owner", "home": "pending", "lab": "pending", "studio": "pending"})
        self.ok(self.access("one", to="home", state="sent"))
        self.ok(self.access("one", to="lab", state="confirmed"))
        self.assertEqual(self.states("one"), {"work": "owner", "home": "sent", "lab": "confirmed", "studio": "pending"})
        self.ok(self.access("one", to="home", state="pending"))
        self.assertEqual(self.states("one"), {"work": "owner", "home": "pending", "lab": "confirmed", "studio": "pending"})
        self.assertEqual(self.file().stat().st_mode & 0o777, 0o600)
        record = json.loads(self.file().read_text())["destinations"]["acct-home"][url("one")]
        self.assertEqual([h[0] for h in record["history"]], ["sent", "pending"])

    def test_an_update_or_a_new_owner_asks_for_another_look(self):
        self.artifact("one")
        self.artifact("two")
        self.ok(self.access("one", state="confirmed"))
        self.ok(self.access("two", state="sent"))
        for name in ("one", "two"):
            self.items[url(name)]["updatedAt"] += 1000
        self.index()
        self.assertEqual((self.states("one")["home"], self.states("two")["home"]), ("recheck", "sent"))
        self.ok(self.access("one", state="confirmed"))
        self.assertEqual(self.states("one")["home"], "confirmed")
        self.items[url("one")]["account"] = "acct-lab"
        self.index()
        self.assertEqual((self.states("one")["home"], self.states("one")["lab"]), ("recheck", "owner"))

    def test_the_old_mark_never_said_for_whom(self):
        self.artifact("one")
        self.index(shared=["one"])
        self.assertEqual(self.states("one"), {"work": "owner", "home": "legacy", "lab": "legacy", "studio": "legacy"})
        self.ok(self.access("one", to="lab", state="pending"))  # what was recorded wins over it
        self.assertEqual((self.states("one")["home"], self.states("one")["lab"]), ("legacy", "pending"))
        self.assertEqual(self.pending("home"), ["one"])

    def test_records_follow_the_account_and_not_its_name(self):
        self.artifact("one", owner="work")
        self.ok(self.access("one", to="home", state="confirmed"))
        cfg = json.loads((self.h.relay_home / "config.json").read_text())
        by = {a["name"]: a for a in cfg["accounts"]}
        by["home"]["name"], by["lab"]["name"] = "main", "home"  # renamed, and the old name given to another
        by["work"]["name"], by["studio"]["name"] = "office", "work"
        self.h.write("config.json", cfg)
        self.assertEqual(self.states("one"), {"office": "owner", "main": "confirmed", "home": "pending", "work": "pending"})

    def test_an_older_item_has_only_the_owner_name(self):
        self.artifact("one", account=None, sessionId=None)
        self.artifact("two", owner="acct-gone", account=None)  # never linked: the name is the id
        self.assertEqual(self.states("one")["work"], "owner")
        self.assertNotIn("owner", self.states("two").values())
        self.refused(self.access("one", to="work"), "already belongs")

    def test_every_link_or_none(self):
        self.artifact("one")
        self.artifact("mine", owner="home")
        for r, text in ((self.access("one", "nope"), url("nope")), (self.access("one", "mine"), "already belongs"),
                        (self.access("one", to="nobody"), "nobody"), (self.access("one", state="maybe"), "maybe"),
                        (self.h.relay("artifacts", "access", "--to", "home", "--state", "sent"), "Usage"),
                        (self.h.relay("artifacts", "access", url("one"), "--to", "home"), "Usage"),
                        (self.h.relay("artifacts", "pending"), "Usage")):
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(text, r.stderr)
        cfg = json.loads((self.h.relay_home / "config.json").read_text())
        del cfg["accounts"][1]["desktop_account"]
        self.h.write("config.json", cfg)
        self.refused(self.access("one", to="home"), "claude-relay accounts link home")
        self.assertFalse(self.file().exists())

    def test_a_file_it_does_not_understand_is_left_alone(self):
        self.artifact("one")
        for text in ('{"version": 1, "destin', '{"version": 2, "destinations": {}}', "[]",
                     '{"version": 1, "destinations": {"acct-home": []}}'):
            self.file().write_text(text)
            self.refused(self.access("one"), "artifact-access.json")
            self.refused(self.h.relay("artifacts", "pending", "--to", "home"), "artifact-access.json")
            self.assertEqual(self.file().read_text(), text)
            snap = self.h.snapshot()
            self.assertIn("access_unreadable", [w["code"] for w in snap["warnings"]])
            self.assertIsNone(snap["artifacts"][0]["access"])
            self.assertIsNone(snap["artifact_counts"]["by_destination"])

    def test_only_where_claude_desktop_is(self):
        self.artifact("one", card=False)
        shutil.rmtree(self.h.cards)
        self.refused(self.access("one"), "Claude Desktop")
        self.assertIsNone(self.h.snapshot()["artifacts"][0]["access"])


class ListTests(AccessCase):
    def setUp(self):
        super().setUp()
        self.artifact("open")
        self.artifact("old", session_age=20 * DAY)
        self.artifact("mine", owner="home")
        self.artifact("lost", card=False)  # its session is gone from every account

    def test_the_list_has_the_open_sessions_first(self):
        self.assertEqual(self.pending("home"), ["open"])
        self.assertEqual(sorted(self.pending("home", "--closed")), ["lost", "old", "open"])
        out = self.ok(self.h.relay("artifacts", "pending", "--to", "home"))
        self.assertIn("home@example.com", out)
        self.assertIn("2 more", out)
        self.ok(self.access("open", state="sent"))
        out = self.ok(self.h.relay("artifacts", "pending", "--to", "home"))
        self.assertIn("1 marked sent", out)
        self.assertEqual(self.pending("home"), [])
        counts = self.h.snapshot()["artifact_counts"]["by_destination"]
        self.assertEqual((counts["home"], counts["lab"]), ({"open": 0, "all": 2}, {"open": 2, "all": 4}))

    def test_an_archived_session_is_closed(self):
        self.artifact("shut")
        self.h.session("work", "shut", isArchived=True, publishedArtifacts=[art("shut", 1)])
        self.assertEqual(self.pending("home"), ["open"])

    def test_the_other_actions_work_as_before(self):
        self.ok(self.h.relay("artifacts", "shared", url("open")))
        self.ok(self.h.relay("artifacts", "email", "lab", "lab@example.com"))
        data = json.loads((self.h.relay_home / "artifacts.json").read_text())
        self.assertEqual((list(data["shared"]), data["emails"]["lab"]), ([url("open")], "lab@example.com"))
        out = self.ok(self.h.relay("artifacts"))
        self.assertIn(url("old"), out)
        self.assertNotIn(url("open"), out)
        self.assertFalse(self.file().exists())

    def test_nothing_is_called(self):
        self.access("open")
        self.pending("home", "--closed")
        self.assertEqual(self.h.called(), [])


class IndexTests(AccessCase):
    def scan(self, known=None, names=None):
        cards = self.h.cards
        cfg = {"accounts": [{"name": n, "desktop_account": a} for n, a in (names or {"work": "acct-work"}).items()]}
        return relay.scan_artifacts(cfg, cards, [[self.now - 20 * DAY, "acct-work"]], known)

    def test_the_index_says_whose_and_from_which_session(self):
        at = int((self.now - HOUR) * 1000)
        self.h.session("work", "one", publishedArtifacts=[art("one", at)])
        item = self.scan()[url("one")]
        self.assertEqual((item["owner"], item["account"], item["sessionId"]), ("work", "acct-work", "local_one"))
        # The owner stays the account it was first seen in, whatever its name is now.
        again = self.scan({url("one"): item}, {"office": "acct-work", "work": "acct-lab"})[url("one")]
        self.assertEqual((again["owner"], again["account"]), ("work", "acct-work"))
        old = {k: v for k, v in item.items() if k not in ("account", "sessionId")}
        self.assertEqual(self.scan({url("one"): old})[url("one")]["account"], "acct-work")


if __name__ == "__main__":
    unittest.main()
