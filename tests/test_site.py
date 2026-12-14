import datetime as dt
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

from unittest import mock

from truenames.config import parse_config
from truenames.site import SITE, build

from .fake import EVENT, WATCH, config

FIXTURE = Path(__file__).resolve().parent / "fixture" / "data"
NOW = dt.datetime(2026, 12, 22, 9, tzinfo=dt.timezone.utc)
ATOM = "{http://www.w3.org/2005/Atom}"


def headings(html: str) -> list[str]:
    """h1/h2 texts in page order, as a screen reader reads them."""
    out, depth, hidden, stack = [], 0, 0, []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            nonlocal depth, hidden
            if tag in ("meta", "link", "br", "wbr", "img"):
                return
            if tag in ("h1", "h2"):
                depth += 1
                out.append("")
            hide = ("aria-hidden", "true") in attrs
            stack.append((tag, hide))
            hidden += hide

        def handle_endtag(self, tag):
            nonlocal depth, hidden
            t, hide = stack.pop()
            hidden -= hide
            if t in ("h1", "h2"):
                depth -= 1

        def handle_data(self, data):
            if depth and not hidden:
                out[-1] += data

    P().feed(html)
    return [" ".join(h.split()) for h in out]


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
        self.assertTrue({self.out / "en" / "index.html", self.out / "en" / "about.html"} <= set(files))
        for f in files:
            text = f.read_text()
            for repo in repos:
                self.assertNotIn(repo, text, f"{repo} in {f.relative_to(self.out)}")

    def test_about_page(self):
        build(config("acme/Base-7B"), FIXTURE, self.out, NOW)
        about = (self.out / "about.html").read_text()
        self.assertEqual(headings(about)[0], "名字与背景")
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

    def test_english_pages(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        index = (self.out / "en" / "index.html").read_text()
        self.assertIn('<html lang="en">', index)
        for text in ("Day 9 of 100", "Days left: 92", "Deleted or private", "acme/Base-7B"):
            self.assertIn(text, index)
        self.assertIn("Days left: '+left", index)  # in-page countdown speaks English too
        self.assertNotIn("剩余", index)
        about = (self.out / "en" / "about.html").read_text()
        self.assertEqual(headings(about)[:2], ["Name and background", "Where the name comes from"])  # content/about.en.html
        self.assertNotIn("Read it in Chinese", about)
        llms = (self.out / "llms.txt").read_text()
        for page in ("en/index.html", "en/about.html"):
            self.assertIn(f"({page})", llms)

    def test_languages_cross_link(self):
        build(config("acme/Base-7B"), FIXTURE, self.out, NOW)
        for page, url in (("index.html", ""), ("about.html", "about.html")):
            zh, en = (self.out / page).read_text(), (self.out / "en" / page).read_text()
            self.assertIn('<html lang="zh-CN">', zh)
            for html in (zh, en):
                self.assertIn(f'<link rel="alternate" hreflang="zh-CN" href="{SITE}{url}">', html)
                self.assertIn(f'<link rel="alternate" hreflang="en" href="{SITE}en/{url}">', html)
                self.assertIn(f'<link rel="alternate" hreflang="x-default" href="{SITE}{url}">', html)
            self.assertIn(f'<p class="mute">中文 / <a href="en/{page}" hreflang="en" lang="en">English</a></p>', zh)
            self.assertIn(f'<p class="mute"><a href="../{page}" hreflang="zh-CN" lang="zh-CN">中文</a> / English</p>', en)

    def test_links_resolve_in_both_languages(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        pages = list(self.out.rglob("*.html"))
        self.assertEqual(len(pages), 4)
        checked = 0
        for page in pages:
            for href in re.findall(r'href="([^"#]*)', page.read_text()):
                if href.startswith(SITE):
                    target = self.out / href.removeprefix(SITE)
                elif re.match(r"[a-z]+:", href) or not href:
                    continue
                else:
                    target = page.parent / href
                if target.is_dir():
                    target /= "index.html"
                self.assertTrue(target.resolve().is_file(), f"{href} in {page.relative_to(self.out)}")
                self.assertTrue(target.resolve().is_relative_to(self.out.resolve()), href)
                checked += 1
        self.assertGreater(checked, 40)

    def test_english_event_text_falls_back_to_chinese(self):
        src = ["https://example.org/a", "https://example.org/b"]
        events = {"event": [
            {"date": "2026-12-14", "title": "观察开始", "summary": "开始记录", "status": "reported", "sources": src,
             "title_en": "Watch begins", "summary_en": "Recording starts"},
            {"date": "2026-12-15", "title": "只有中文", "summary": "中文摘要", "status": "rumor", "sources": src},
        ]}
        cfg = parse_config({**WATCH, "model": [{"id": "acme/Base-7B", "origin": "CN"}]}, events)
        build(cfg, FIXTURE, self.out, NOW)
        zh, en = (self.out / "index.html").read_text(), (self.out / "en" / "index.html").read_text()
        self.assertIn("观察开始", zh)
        self.assertNotIn("Watch begins", zh)
        for text in ("Watch begins", "Recording starts", "只有中文", "中文摘要", "Rumor"):
            self.assertIn(text, en)
        self.assertNotIn("观察开始", en)

    def test_english_about_prose_when_present(self):
        content = Path(self.tmp.name) / "content"
        content.mkdir()
        (content / "about.html").write_text("<p>中文正文</p>\n")
        (content / "about.en.html").write_text("<!-- note -->\n<p>English prose</p>\n")
        with mock.patch("truenames.site.CONTENT", content):
            build(config("acme/Base-7B"), FIXTURE, self.out, NOW)
        about = (self.out / "en" / "about.html").read_text()
        self.assertIn("<p>English prose</p>", about)
        self.assertNotIn("note", about)
        self.assertNotIn("Read it in Chinese", about)

    def test_every_page_has_nav_and_countdown(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        for page, day in (("index.html", "第 9 天 / 100"), ("about.html", "第 9 天 / 100"),
                          ("en/index.html", "Day 9 of 100"), ("en/about.html", "Day 9 of 100")):
            html = (self.out / page).read_text()
            index = (self.out / page).with_name("index.html").read_text()
            anchors = set(re.findall(r'href="index.html#(\w+)"', html))
            self.assertEqual(anchors, {"bases", "changes", "events", "method"}, page)
            for anchor in anchors:
                self.assertIn(f'id="{anchor}"', index, f"#{anchor} from {page}")
            self.assertIn(day, html, page)
            for link in ("about.html", "feed.xml", "llms.txt", "data/bases.json", "CONTRIBUTING.md"):
                self.assertIn(link, html, f"{link} in {page}")

    def test_home_explains_the_name_in_both_languages(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        for page, heading, words in (("index.html", "名字与背景", ("弗诺·文奇", "1981", "密码朋克", "加密战争", "TRACE")),
                                     ("en/index.html", "Name and background", ("Vernor Vinge", "1981", "cypherpunks", "crypto wars", "TRACE"))):
            html = (self.out / page).read_text()
            self.assertIn(heading, headings(html), page)
            teaser = html[html.index('class="card teaser"'):]
            teaser = teaser[:teaser.index("</div>")]
            for word in words:
                self.assertIn(word, teaser, page)
            self.assertIn('<a href="about.html">', teaser, page)

    def test_english_calls_changes_trends(self):
        build(config("acme/Base-7B", "lab/Vision-2B"), FIXTURE, self.out, NOW)
        en, zh = (self.out / "en" / "index.html").read_text(), (self.out / "index.html").read_text()
        self.assertIn('<a href="index.html#changes">Trends</a>', en)
        self.assertIn("Trends", headings(en))
        self.assertNotIn("Recent changes", en)
        self.assertIn('<a href="index.html#changes">变化</a>', zh)
        self.assertIn("最近变化", headings(zh))

    def test_hero_shows_title_and_latest_run(self):
        watch = {**WATCH["watch"], "title": "True Names · 开源模型 100 天观察"}
        models = [{"id": m, "origin": "CN"} for m in ("acme/Base-7B", "lab/Vision-2B")]
        build(parse_config({"watch": watch, "model": models}, EVENT), FIXTURE, self.out, NOW)
        html = (self.out / "index.html").read_text()
        self.assertEqual(headings(html)[0], "True Names · 开源模型 100 天观察")
        term = html[html.index('class="term"'):]
        term = term[:term.index("</section>")]
        # fixture: 2 bases, 4 + 1 derivatives, 4 uploaders, last run adds 1 and loses 1
        for k, v in (("bases", "2"), ("derivatives", "5"), ("uploaders", "4")):
            self.assertIn(f'<span class="k">{k}</span><span class="v">{v}</span>', term)
        self.assertIn('<span class="up">+1</span> / <span class="down">-1</span>', term)
        self.assertLess(term.index("acme/Base-7B"), term.index("lab/Vision-2B"))
        self.assertEqual(html.count('<i class="on"></i>'), 9)  # day 9 of 100

    def test_about_timeline_only_lists_years_from_the_prose(self):
        build(config("acme/Base-7B"), FIXTURE, self.out, NOW)
        content = Path(__file__).resolve().parent.parent / "content"
        for page, src, first in (("about.html", "about.html", "《真名实姓》"), ("en/about.html", "about.en.html", "True Names · Vernor Vinge")):
            html = (self.out / page).read_text()
            hero = html[html.index('<section class="hero">'):html.index("</section>")]
            self.assertIn('<a href="index.html">', hero, page)
            years = re.findall(r'<span class="k">(\w+)</span>', hero)
            self.assertEqual(years[-1], "now")
            self.assertGreater(len(years), 5)
            prose = (content / src).read_text()
            for year in years[:-1]:
                self.assertIn(year, prose, f"{year} on {page}")
            self.assertIn(first, hero)
