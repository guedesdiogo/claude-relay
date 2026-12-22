"""End-to-end tests for the artifacts index that `watch` keeps, and `claude-relay artifacts`."""
import json
import time
import unittest

from test_desktop import NOT_AN_ANCESTOR
from test_watch import WatchHome


def art(name, at_ms):
    return {"url": f"https://claude.ai/artifact/{name}", "title": name.title(), "updatedAt": at_ms}


class ArtifactsTests(unittest.TestCase):
    def setUp(self):
        self.h = WatchHome()
        self.h.desktop_login("acctA")
        self.h.fake_desktop(NOT_AN_ANCESTOR)
        self.ssh_log = self.h.fake_remote_ssh()
        self.assertEqual(self.h.relay("accounts", "link", "genesis", "acctA").returncode, 0)
        self.watch()  # starts watch's history: genesis from now on
        self.t = int(time.time() * 1000) + 1000

    def tearDown(self):
        self.h.cleanup()

    def watch(self):
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def files(self, remote=False):
        d = (self.h.remote if remote else self.h.root) / ".config" / "claude-relay"
        return json.loads((d / "artifacts.json").read_text()), (d / "artifacts.html").read_text()

    def test_index_follows_the_cards(self):
        self.h.add_card("acctA", "orgA", "S1", title="report", publishedArtifacts=[art("one", self.t), art("old", 1000)])
        self.h.add_card("acctA", "orgA", "S2", title="gone", publishedArtifacts=[art("two", self.t)])
        self.h.add_card("acctB", "orgB", "S1", title="report", publishedArtifacts=[art("one", self.t - 1)])
        self.watch()
        data, page = self.files()
        self.assertEqual(sorted(data["items"]), ["https://claude.ai/artifact/one", "https://claude.ai/artifact/two"])
        self.assertEqual(data["items"]["https://claude.ai/artifact/one"]["owner"], "genesis")
        self.assertIn("claude-relay artifacts shared https://claude.ai/artifact/one", page)
        # The row's copy button copies the link alone; the command is shown next to it.
        self.assertIn('data-copy="https://claude.ai/artifact/one"', page)
        self.assertNotIn('data-copy="claude-relay artifacts shared https://claude.ai/artifact/one"', page)
        self.assertNotIn("artifact/old", page)  # before watch's history: owner unknown
        # The session is deleted, and the artifact leaves the index.
        (self.h.cards / "acctA" / "orgA" / "deleted_S2").write_text("")
        self.watch()
        self.assertEqual(list(self.files()[0]["items"]), ["https://claude.ai/artifact/one"])

    def test_shared_marks_and_emails(self):
        self.h.add_card("acctA", "orgA", "S1", publishedArtifacts=[art("one", self.t), art("two", self.t)])
        self.watch()
        self.assertEqual(self.h.relay("artifacts", "email", "great", "great@example.com").returncode, 0)
        r = self.h.relay("artifacts", "email", "great", "EMAIL")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is not an email address", r.stderr)
        r = self.h.relay("artifacts", "shared", "https://claude.ai/artifact/one")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.h.relay("artifacts").stdout
        self.assertIn("artifacts.html", out)
        self.assertIn("genesis: Two · https://claude.ai/artifact/two", out)
        self.assertNotIn("artifact/one", out)
        page = self.files()[1]
        self.assertIn("great@example.com", page)
        self.assertNotIn("chip copy all", page)  # one email: nothing more to copy at once
        self.assertIn("Open 1 pending", page)
        self.assertEqual(self.h.relay("artifacts", "email", "usebyia", "usebyia@example.com").returncode, 0)
        self.assertEqual(self.h.relay("artifacts", "email", "genesis", "genesis@example.com").returncode, 0)
        page = self.files()[1]
        # genesis's tab: every other account's email, comma-separated, in one button; not genesis's own.
        self.assertIn('data-copy="great@example.com, usebyia@example.com"', page)
        self.assertEqual(self.h.relay("artifacts", "shared", "--all", "genesis").returncode, 0)
        self.assertIn("No artifact is pending.", self.h.relay("artifacts").stdout)
        self.assertNotEqual(self.h.relay("artifacts", "shared", "https://claude.ai/artifact/nope").returncode, 0)

    def test_host_gets_the_index_and_its_marks_come_back(self):
        self.h.relay("remote", "add", "devbox")
        self.h.add_card("acctA", "orgA", "S1", publishedArtifacts=[art("one", self.t), art("two", self.t)])
        self.watch()
        data, page = self.files(remote=True)
        self.assertEqual(len(data["items"]), 2)
        self.assertIn("artifact/two", page)
        # The whole index goes in one ssh argument: what only the Mac uses stays here.
        self.assertEqual({k for i in data["items"].values() for k in i}, {"owner", "title", "session", "updatedAt"})
        self.assertIn("account", next(iter(self.files()[0]["items"].values())))
        r = self.h.relay_on_host("artifacts", "shared", "https://claude.ai/artifact/two")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.watch()
        self.assertEqual(list(self.files()[0]["shared"]), ["https://claude.ai/artifact/two"])
        # The host's page has the mark too after the next pass; only the "Updated" line may differ.
        self.watch()
        strip = lambda page: [l for l in page.splitlines() if not l.startswith("<p>Updated")]
        self.assertEqual(strip(self.files()[1]), strip(self.files(remote=True)[1]))
        self.assertIn('<span class="pill ok">shared</span>', self.files()[1])

    def test_marks_and_owners_outlive_the_scan(self):
        self.h.add_card("acctA", "orgA", "S1", publishedArtifacts=[art("one", self.t), art("two", self.t)])
        self.watch()
        self.h.relay("artifacts", "shared", "https://claude.ai/artifact/one")
        # Gone from its card: it leaves the list, and its mark stays for when it comes back.
        self.h.add_card("acctA", "orgA", "S1", publishedArtifacts=[art("two", self.t)])
        self.watch()
        data = self.files()[0]
        self.assertEqual(list(data["items"]), ["https://claude.ai/artifact/two"])
        self.assertIn("https://claude.ai/artifact/one", data["shared"])
        # watch's history no longer reaches back to the artifact: it keeps its owner.
        st = self.h.state()
        st["watch"]["history"] = [[time.time() + 3600, "acctA"]]
        self.h.write_state(st)
        self.watch()
        self.assertEqual(self.files()[0]["items"]["https://claude.ai/artifact/two"]["owner"], "genesis")

    def test_a_failed_index_sync_does_not_stop_the_marks(self):
        self.h.relay("remote", "add", "devbox")
        real = self.h.bin / "ssh"
        backup = self.h.bin / "ssh-real"
        real.rename(backup)
        real.write_text('#!/bin/sh\ncase "$*" in *artifacts*) echo "Argument list too long" >&2; exit 1 ;; esac\n'
                        f'exec "{backup}" "$@"\n')
        real.chmod(0o755)
        self.h.add_card("acctA", "orgA", "S1", publishedArtifacts=[art("one", self.t)])
        self.h.write_state(dict(self.h.state(), exhausted={"genesis": {"until": time.time() + 900,
                                                                       "reason": "hit its usage limit",
                                                                       "since": time.time()}}))
        r = self.h.watch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Could not send the artifacts index to devbox", r.stdout)
        self.assertIn("genesis", self.h.state(remote=True)["exhausted"])


if __name__ == "__main__":
    unittest.main()
