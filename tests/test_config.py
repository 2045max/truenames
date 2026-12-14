import unittest
from pathlib import Path

from truenames.config import ConfigError, load_config, parse_config

from .fake import WATCH

ROOT = Path(__file__).resolve().parent.parent


def event(**over):
    e = {"date": "2026-12-20", "title": "t", "summary": "s", "status": "reported", "sources": ["https://example.org"]}
    e.update(over)
    return {"event": [{k: v for k, v in e.items() if v is not None}]}


class ConfigTest(unittest.TestCase):
    def assertRejects(self, watch, events):
        with self.assertRaises(ConfigError):
            parse_config(watch, events)

    def test_repo_config_is_valid(self):
        self.assertGreater(len(load_config(ROOT).models), 0)

    def test_valid_event(self):
        self.assertEqual(parse_config(WATCH, event()).events[0].status, "reported")

    def test_rejects_bad_status(self):
        self.assertRejects(WATCH, event(status="likely"))

    def test_rejects_missing_sources(self):
        self.assertRejects(WATCH, event(sources=None))
        self.assertRejects(WATCH, event(sources=[]))

    def test_confirmed_needs_two_sources(self):
        self.assertRejects(WATCH, event(status="confirmed"))

    def test_rejects_bad_dates(self):
        self.assertRejects(WATCH, event(date="2026-13-01"))
        self.assertRejects({"watch": {**WATCH["watch"], "end": "2026-01-01"}}, event())

    def test_optional_english_text(self):
        cfg = parse_config({"watch": {**WATCH["watch"], "title_en": "T en"}}, event(title_en="t en", summary_en="s en"))
        self.assertEqual((cfg.watch.title_en, cfg.events[0].title_en, cfg.events[0].summary_en), ("T en", "t en", "s en"))
        self.assertIsNone(parse_config(WATCH, event()).events[0].title_en)
        self.assertRejects(WATCH, event(title_en=""))
        self.assertRejects(WATCH, event(summary_en=3))
        self.assertRejects({"watch": {**WATCH["watch"], "title_en": " "}}, event())

    def test_rejects_bad_model(self):
        self.assertRejects({**WATCH, "model": [{"id": "no-slash", "origin": "CN"}]}, event())
        self.assertRejects({**WATCH, "model": [{"id": "a/b", "origin": "China"}]}, event())
