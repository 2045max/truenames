import datetime as dt
import json
import re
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
        for f in ("llms.txt", "robots.txt", "data/bases.json", "data/history.csv", "data/run.json"):
            self.assertTrue((self.out / f).is_file(), f)

    def test_changes_render_as_counts_per_base(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        html = (self.out / "index.html").read_text()
        table = html[html.index('id="changes"'):]
        table = table[:table.index("</table>")]
        rows = [r for r in table.split("<tr>")[2:]]
        self.assertEqual(len(rows), 2)  # one row per (run, base)
        self.assertIn("acme/Base-7B", rows[1])
        self.assertIn('<td class="num up">1</td><td class="num down">1</td>', rows[1])  # 新增 1, 删除或转私有 1
        self.assertIn("lab/Vision-2B", rows[0])
        self.assertIn('<td class="num mid">1</td>', rows[0])  # 加访问门槛 1
        feed = (self.out / "feed.xml").read_text()
        self.assertIn("acme/Base-7B: 新增 1，删除或转私有 1", feed)
        self.assertIn("lab/Vision-2B: 加访问门槛 1", feed)

    def test_site_names_no_derivative_repo(self):
        repos = {line.split("\t")[0] for f in (FIXTURE / "derivatives").glob("*.tsv") for line in f.read_text().splitlines() if line}
        repos |= {json.loads(line)["repo"] for line in (FIXTURE / "changes.ndjson").read_text().splitlines() if line.strip()}
        self.assertGreater(len(repos), 3)
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        files = [f for f in self.out.rglob("*") if f.is_file()]
        self.assertGreater(len(files), 5)
        for f in files:
            text = f.read_text()
            for repo in repos:
                self.assertNotIn(repo, text, f"{repo} in {f.relative_to(self.out)}")

    def test_about_page(self):
        build(config("acme/Base-7B"), FIXTURE, self.out, NOW)
        about = (self.out / "about.html").read_text()
        self.assertIn("<h1>名字与背景</h1>", about)
        for f in ("index.html", "llms.txt"):
            self.assertIn("about.html", (self.out / f).read_text(), f)
        self.assertIn('id="method"', (self.out / "index.html").read_text())  # about.html links index.html#method
        hrefs = re.findall(r'href="([^"]*)"', about)
        self.assertGreater(len(hrefs), 10)
        for href in hrefs:
            self.assertTrue(href.startswith("https://") or not re.match(r"[a-z]+:|/", href), href)

    def test_build_without_data(self):
        build(config("acme/Base-7B"), Path(self.tmp.name) / "missing", self.out, NOW)
        self.assertIn("等待首次快照", (self.out / "index.html").read_text())
        ET.parse(self.out / "feed.xml")
