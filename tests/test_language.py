"""Tests for the dashboard's two languages: the table of texts, what the script asks of it, and the setting."""
import base64
import copy
import hashlib
import json
import re
import sqlite3
import unittest
from unittest import mock

import test_dashboard
from test_dashboard import DAY, DashboardCase, relay

TEXTS = relay.DASHBOARD_TEXTS
ICONS = re.search(r"^const ICONS = \{\n(.*?)^\};\n", relay.DASHBOARD_JS, re.S | re.M)
JS = re.sub(r"/\*.*?\*/", "", relay.DASHBOARD_JS.replace(ICONS.group(), ""), flags=re.S)  # its comments show how to use t()
FORMS = {"zero", "one", "other"}

# The keys that end in a value: t(`state.${s.state}`). Each prefix with every value the program can give it.
VALUES = {
    "language.": relay.LANGUAGES,
    "view.": ("overview", "sessions", "artifacts", "usage"),
    "alias.": ("Project", "Host", "Artifact"),
    "state.": relay.SESSION_STATES,
    "tally.": relay.SESSION_STATES,
    "why.": ("no_transcript", "copy_behind", "listed", "limit", "turn", "ended", "silent"),
    "confidence.": ("observed", "inferred", "unassigned"),
    "handoff.": ("waiting", "scheduled", "resumed"),
    "status.": ("available", "unknown"),
    "access.": tuple(dict.fromkeys(relay.ACCESS_STATES + relay.TO_SHARE)) + ("shared",),
    "window.": tuple(key for key, _ in relay.WINDOWS),
    "source.": ("config", "state", "resume list", "artifacts index", "Claude Desktop cards", "transcripts"),
    "read.": ("ok", "missing", "unreadable"),
    "place.": ("pinned", "waiting", "running"),
    "list.": ("account", "project", "host"),
    "measure.": relay.COUNTS,
    "total.": relay.COUNTS,
    "group.": ("account", "project", "model", "host", "activity", "origin"),
    "origin.": ("session", "subagent"),
    "activity.": relay.ACTIVITIES + ("reply",),
}
SAID = ("block.", "detail.", "note.")  # the keys page_data gives, which the script shows with said()

# Every literal of the script that has a space or starts with a capital letter and is no text to translate.
NOT_TEXTS = {
    "<commands>": {"claude-relay service status", "claude-relay accounts add <name>", "claude-relay accounts add ",
                   "claude-relay reset ", "claude-relay run", "claude-relay observe refresh", "claude-relay dashboard --open",
                   "claude-relay artifacts access ", " --to ", " --state "},
    "<product names>": {"Claude Desktop", " · claude-relay"},
    "<what a control is, in data-key>": {"all ", "any day", "block ", "day ", "from ", "group ", "more ", "open ", "pick ", "pin ",
                                         "record it", "see ", "to ", "[data-key]:enabled, a[data-key]"},
    "<class names, attributes and forms>": {
        "use strict", "NFD", "noopener noreferrer", "back ", "badge ", "block before", "board days", "board give", "board lanes",
        "board parts", "btn ", "btn ghost", "btn main", "btn more", "found sub", "icon ", "key ", "panel batch",
        "panel batch still", "part ticks", "part whole"},
}


def literals(js):
    """The text of each string and of each piece of a template in `js`, without the expressions in it."""
    out, i, templates = [], 0, []  # templates: how deep in braces each open `${` is
    piece = None

    def template(i):
        """Reads a template from `i`: up to its end, or to the next `${`."""
        text = ""
        while js[i] != "`":
            if js.startswith("${", i):
                out.append(text)
                templates.append(0)
                return i + 2
            text, i = text + js[i], i + 1
        out.append(text)
        return i + 1

    while i < len(js):
        c = js[i]
        if js.startswith("//", i):
            i = js.index("\n", i)
        elif c == "/" and re.match(r"/(?![ /*]).*?[^\\]/[.,)]", js[i:]):  # a regular expression, used at once
            i += re.match(r"/(?![ /*])(?:\\.|\[[^\]]*\]|[^/\\\[])+/", js[i:]).end()
        elif c in "\"'":
            piece = re.match(r"(['\"])((?:\\.|(?!\1).)*)\1", js[i:])
            out.append(piece.group(2))
            i += piece.end()
        elif c == "`":
            i = template(i + 1)
        elif templates and c == "}" and not templates[-1]:
            templates.pop()
            i = template(i + 1)
        else:
            if templates and c in "{}":
                templates[-1] += 1 if c == "{" else -1
            i += 1
    return out


class TableTests(unittest.TestCase):
    def test_both_languages_take_the_same_values_in_the_same_forms(self):
        names = re.compile(r"\{(\w+)\}")
        for key, versions in TEXTS.items():
            with self.subTest(key):
                self.assertEqual(len(versions), len(relay.LANGUAGES))
                forms = [v if isinstance(v, dict) else {"other": v} for v in versions]
                self.assertEqual(*[set(f) - {"zero"} for f in forms])
                self.assertLessEqual(set(forms[0]) | set(forms[1]), FORMS)
                wanted = set(names.findall(forms[0]["other"]))
                for form in forms:
                    for name, text in form.items():
                        self.assertTrue(text.strip())
                        found = set(names.findall(text))
                        self.assertEqual(found | ({"n"} if name == "zero" else set()), wanted)
                    if len(form) > 1:
                        self.assertIn("n", wanted)

    def used(self):
        """(the keys written whole in the script, the prefixes it completes with a value)"""
        return set(re.findall(r'\bt\("([^"]+)"', JS)), set(re.findall(r"\bt\(`([^`$]+)\$\{[^`]+?\}`", JS))

    def test_the_script_asks_for_its_keys_in_the_two_forms_a_test_can_read(self):
        whole = re.findall(r'\bt\((?:"[^"]+"|`[^`$]+\$\{\w+(?:\.\w+|\[\d\])*\}`)[,)]', JS)
        calls = re.findall(r"\bt\((?!key, values = )", JS)
        self.assertEqual(len(whole) + 1, len(calls))  # the one left is said(), which gets keys from page_data

    def test_every_key_used_exists_and_every_key_is_used(self):
        whole, prefixes = self.used()
        self.assertEqual(prefixes, set(VALUES))
        ended = {prefix + value for prefix, values in VALUES.items() for value in values}
        python = {"page.title", "page.noscript"}
        said = {key for key in TEXTS if key.startswith(SAID)}
        self.assertEqual((whole | ended | python | said) - set(TEXTS), set())
        self.assertEqual(set(TEXTS) - (whole | ended | python | said), set())

    def test_no_text_is_loose_in_the_script(self):
        known = set().union(*NOT_TEXTS.values())
        found = {text for text in literals(JS) if re.search(r"[A-Za-z]", text) and (" " in text or text[0].isupper())}
        self.assertEqual(found - known, set())
        self.assertEqual(known - found, set())  # the list has nothing that is gone

    def test_the_drawings_hold_only_paths(self):
        drawings = re.findall(r'(\w+): "([^"]+)"', ICONS.group(1))
        self.assertGreater(len(drawings), 10)
        self.assertEqual(re.sub(r'\w+: "[^"]+",?', "", ICONS.group(1)).strip(), "")
        for name, path in drawings:
            self.assertRegex(path, r"^M[MmLlHhVvAaCcSsZz0-9 .-]+$", name)


class SentenceTests(DashboardCase):
    """What Python writes in English reaches the page as a key. Each sentence here is written by the code that writes
    it in use, so a change of its words fails until DASHBOARD_TEXTS follows."""

    def page(self, *args):
        r = self.h.relay("dashboard", *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (self.h.relay_home / "dashboard.html").read_text()
        return text, json.loads(re.search(r'id="data">(.*?)</script>', text, re.S).group(1))

    def test_why_an_account_is_blocked(self):
        now = self.now
        until = {"until": now + DAY, "since": now - 60}
        reasons = {"a": relay.limit_reason("seven_day"), "b": relay.limit_reason("five_hour"), "c": relay.limit_reason(None),
                   "d": relay.TOKEN_REJECTED, "e": "billing problem", "h": "from a later version"}
        self.h.config("a", "b", "c", "d", "e", "f", "g", "h", "i")
        self.h.watch_state("a", exhausted=dict({k: dict(until, reason=v) for k, v in reasons.items()}, f=now + DAY), usage={
            "g": {"five_hour": {"used": 97.4, "resets_at": now + DAY}}, "i": {"seven_day": {"used": 100, "resets_at": now + DAY}}})
        said = {a["name"]: a["reason"] for a in self.page()[1]["accounts"]}
        self.assertEqual({k: v["key"] for k, v in said.items() if k != "h"}, {
            "a": "block.weekly", "b": "block.five_hour", "c": "block.usage", "d": "block.token", "e": "block.billing",
            "f": "block.limit", "g": "block.window_5h", "i": "block.window_7d"})
        self.assertEqual((said["g"]["values"], said["i"]["values"]), ({"used": "97"}, {"used": "100"}))
        self.assertEqual(said["h"], "from a later version")
        in_json = {a["name"]: a["reason"] for a in self.h.snapshot()["accounts"]}
        self.assertEqual(in_json, dict(reasons, f="hit its limit", g="5h window at 97%", i="7d window at 100%"))

    def test_the_reasons_run_records_are_in_the_table(self):
        state = {}
        with mock.patch.multiple(relay, load_config=lambda: {}, load_state=dict, update_run=lambda *a: None,
                                          update_state=lambda fn: fn(state)):
            for error in relay.SWITCH_ERRORS:
                state["exhausted"] = {}
                self.assertTrue(relay.handle_failure("r", "work", None, error, "usage limit"))
                self.assertIsInstance(relay.sentence(state["exhausted"]["work"]["reason"], "block."), dict)

    def test_why_a_file_was_not_read(self):
        self.h.config("work")
        self.h.watch_state("work")
        self.h.session("work", "s1")
        history = self.h.relay_home / "history.sqlite3"
        db = sqlite3.connect(str(history))
        db.execute("PRAGMA user_version = 99")
        db.close()
        for access, key in (("{", "detail.unreadable"), ('{"version": 9}', "detail.version"), ('{"version": 1}', "detail.format")):
            self.h.write("artifact-access.json", access)
            details = {w["code"]: w["detail"] for w in self.page()[1]["warnings"]}
            self.assertEqual(details["access_unreadable"]["key"], key)
            self.assertIn("artifact-access.json", details["access_unreadable"]["values"]["path"])
            self.assertEqual((details["history_unavailable"]["key"], details["history_unavailable"]["values"]["version"]),
                             ("detail.version", "99"))
        history.write_bytes(b"not a database" * 100)
        details = {w["code"]: w["detail"] for w in self.page()[1]["warnings"]}
        self.assertEqual(details["history_unavailable"]["key"], "detail.unusable")
        self.assertNotIn('"key"', json.dumps(self.h.snapshot()["warnings"]))
        with mock.patch.dict("sys.modules", sqlite3=None):
            self.assertEqual(relay.sentence(relay.open_history()[1], "detail."), {"key": "detail.sqlite", "values": {}})

    def test_the_notes_and_what_is_left_as_it_is(self):
        notes = [relay.sentence(n, "note.") for n in relay.HISTORY_NOTES]
        self.assertEqual({n["key"] for n in notes}, {k for k in TEXTS if k.startswith("note.")})
        self.assertEqual(relay.sentence("two\nlines cannot be used: a\nb", "detail.")["values"], {"path": "two\nlines", "error": "a\nb"})
        for other in ("Two words", "", None, 5):
            self.assertEqual(relay.sentence(other, "detail."), other)

    def test_page_data_leaves_the_snapshot_alone(self):
        self.h.config("work")
        self.h.watch_state("work", exhausted={"work": {"until": self.now + DAY, "reason": "billing problem"}})
        snap = self.h.snapshot()
        coverage = {"files": 1, "notes": list(relay.HISTORY_NOTES)}
        snap["usage"] = [{"days": 1, "coverage": coverage}]
        before = copy.deepcopy(snap)
        out = relay.page_data(snap)
        self.assertEqual(snap, before)
        self.assertEqual(out["accounts"][0]["reason"]["key"], "block.billing")
        self.assertEqual([n["key"] for n in out["usage"][0]["coverage"]["notes"]], ["note.account", "note.terminal", "note.tokens"])


class SettingTests(DashboardCase):
    def setting(self):
        return json.loads((self.h.relay_home / "config.json").read_text()).get("language")

    def test_config_language(self):
        self.assertEqual(self.h.relay("config", "language").stdout.strip(), "auto")
        for given, kept in (("pt-br", "pt-BR"), ("EN", "en"), ("pt-BR", "pt-BR"), ("Auto", "auto")):
            r = self.h.relay("config", "language", given)
            self.assertEqual((r.returncode, self.setting()), (0, kept), r.stderr)
            self.assertIn(f"language = {kept}", r.stdout)
        self.h.relay("config", "language", "pt-BR")
        for bad in ("pt", "eng", "fr", ""):
            r = self.h.relay("config", "language", bad)
            self.assertEqual((r.returncode, self.setting()), (1, "pt-BR"))
            self.assertIn("language must be auto, en or pt-BR", r.stderr)

    def test_the_page_starts_in_the_setting_s_language(self):
        out = self.h.root / "copy.html"
        for setting, data_language, lang, title in (
                ("auto", "auto", "en", "Dashboard"), ("en", "en", "en", "Dashboard"), ("pt-BR", "pt-BR", "pt-BR", "Painel"),
                ("fr", "auto", "en", "Dashboard"), (["x"], "auto", "en", "Dashboard")):  # the last two by hand
            self.h.config("work", language=setting)
            for args, path in (((), self.h.relay_home / "dashboard.html"), (("--export", str(out)), out)):
                with self.subTest(setting=setting, args=args):
                    self.assertEqual(self.h.relay("dashboard", *args).returncode, 0)
                    page = path.read_text(encoding="utf-8")
                    self.assertIn(f'<html lang="{lang}" data-language="{data_language}">', page)
                    self.assertIn(f"<title>{title} · claude-relay</title>", page)
                    noscript = re.search(r"<noscript>(.*?)</noscript>", page, re.S).group(1)
                    for language, text in zip(relay.LANGUAGES, TEXTS["page.noscript"]):
                        self.assertIn(f'<p lang="{language}">{text}</p>', noscript)
                    script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
                    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
                    self.assertIn(f"script-src 'sha256-{digest}'", page)
                    texts = json.loads(re.search(r'id="texts">(.*?)</script>', page, re.S).group(1))
                    self.assertEqual(texts, {"languages": list(relay.LANGUAGES), "texts": {k: list(v) for k, v in TEXTS.items()}})


class ExportTests(DashboardCase):
    fill = test_dashboard.PassiveTests.fill

    def test_the_export_leaks_nothing_in_either_language(self):
        self.fill()
        self.h.write("artifact-access.json", "{")  # a warning whose detail has a path
        out = self.h.root / "phone.html"
        for language in relay.LANGUAGES:
            self.assertEqual(self.h.relay("config", "language", language).returncode, 0)
            self.assertEqual(self.h.relay("dashboard", "--export", str(out)).returncode, 0)
            page = out.read_text(encoding="utf-8")
            for secret in ("example.com", "claude.ai/", "Quarter", "onerror", "devbox", "acme", str(self.h.root), "/Users/",
                           "artifact-access.json"):
                self.assertNotIn(secret, page)
            data = re.search(r'id="data">(.*?)</script>', page, re.S).group(1)
            for secret in ("claude.ai", "https:"):  # the texts name the site, and the script knows a link
                self.assertNotIn(secret, data)


if __name__ == "__main__":
    unittest.main()
