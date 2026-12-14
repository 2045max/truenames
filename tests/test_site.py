import datetime as dt
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from truenames.site import build

from .fake import config

FIXTURE = Path(__file__).resolve().parent / "fixture" / "data"
NOW = dt.datetime(2026, 12, 22, 9, tzinfo=dt.timezone.utc)
ATOM = "{http://www.w3.org/2005/Atom}"


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "site"

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_from_fixture(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        html = (self.out / "index.html").read_text()
        for text in ("acme/Base-7B", "lab/Vision-2B", "第 9 天 / 100", "剩余 92 天", "删除或转私有"):
            self.assertIn(text, html)
        self.assertIn('<span class="up">+1</span>', html)  # 7-day change for acme/Base-7B: 3 -> 4
        self.assertNotIn('href="/', html)  # links stay relative
        feed = ET.parse(self.out / "feed.xml").getroot()
        ids = [e.find(f"{ATOM}id").text for e in feed.findall(f"{ATOM}entry")]
        self.assertEqual(ids[0], "urn:truenames:run:2026-12-22T08:00:00Z")
        self.assertEqual(len(ids), 2)  # one run with changes + one event
        for f in ("llms.txt", "robots.txt", "data/bases.json", "data/derivatives/acme__Base-7B.tsv"):
            self.assertTrue((self.out / f).is_file(), f)

    def test_build_without_data(self):
        build(config("acme/Base-7B"), Path(self.tmp.name) / "missing", self.out, NOW)
        self.assertIn("等待首次快照", (self.out / "index.html").read_text())
        ET.parse(self.out / "feed.xml")
