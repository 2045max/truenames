import datetime as dt
import json
import re
import string
import tempfile
import unittest
from pathlib import Path

from truenames.hf import FetchError
from truenames.snapshot import run

from .fake import FakeHub, Probe, config, d

B = "org/base"
T1 = dt.datetime(2026, 12, 14, 0, tzinfo=dt.timezone.utc)
T2 = dt.datetime(2026, 12, 14, 8, tzinfo=dt.timezone.utc)
T3 = dt.datetime(2026, 12, 14, 16, tzinfo=dt.timezone.utc)
# Built at runtime so the source itself never holds a token-shaped string.
HF_ID = "someone/" + "hf_" + string.ascii_letters[:34]
GH_ID = "x/" + "ghp_" + (string.ascii_letters + string.digits)[:36]


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.cfg = config(B)

    def tearDown(self):
        self.tmp.cleanup()

    def snap(self, listing, probes=None, now=T2):
        return run(self.cfg, self.data, FakeHub({B: listing}, probes), now)

    def changes(self):
        p = self.data / "changes.ndjson"
        return [(c["repo"], c["kind"]) for c in map(json.loads, p.read_text().splitlines())] if p.exists() else []

    def tsv(self):
        return (self.data / "derivatives" / "org__base.tsv").read_text()

    def test_first_run_is_a_baseline_without_appeared_events(self):
        self.snap([d("u/b"), d("u/a", "quantized", gated=True)], now=T1)
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.tsv(), "u/a\tquantized\ttrue\t2026-01-01T00:00:00.000Z\n"
                                     "u/b\tfinetune\tfalse\t2026-01-01T00:00:00.000Z\n")

    def test_new_repo_appears(self):
        self.snap([d("u/a")], now=T1)
        self.snap([d("u/a"), d("u/new", "merge")])
        self.assertEqual(self.changes(), [("u/new", "appeared")])
        bases = json.loads((self.data / "bases.json").read_text())
        self.assertEqual(bases[0]["counts"], {"finetune": 1, "adapter": 0, "quantized": 0, "merge": 1})

    def test_missing_repos_are_classified_by_probe(self):
        self.snap([d("u/gone"), d("u/old"), d("u/cut"), d("u/glitch")], now=T1)
        probes = {
            "u/gone": None,
            "u/old": Probe("u/renamed", frozenset({B})),
            "u/cut": Probe("u/cut", frozenset({"other/base"})),
            "u/glitch": Probe("u/glitch", frozenset({B})),
        }
        self.snap([d("u/renamed")], probes)
        self.assertEqual(sorted(self.changes()), [("u/cut", "unlinked"), ("u/gone", "deleted"), ("u/old", "renamed")])
        self.assertIn("u/glitch\t", self.tsv())
        self.assertNotIn("u/gone", self.tsv())

    def test_gated_flip(self):
        self.snap([d("u/a"), d("u/b", gated=True)], now=T1)
        self.snap([d("u/a", gated=True), d("u/b")])
        self.assertEqual(self.changes(), [("u/a", "gated"), ("u/b", "ungated")])

    def test_rerun_converges(self):
        self.snap([d("u/a")], now=T1)
        self.snap([d("u/a"), d("u/b")])
        self.snap([d("u/a"), d("u/b")])
        self.assertEqual(self.changes(), [("u/b", "appeared")])
        history = (self.data / "history.csv").read_text().splitlines()
        self.assertEqual(len(history), 1 + 2)  # header + one row per run_ts

    def test_fetch_failure_writes_nothing(self):
        cfg = config(B, "org/second")
        run(cfg, self.data, FakeHub({B: [d("u/a")], "org/second": []}), T1)
        before = {p: p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        with self.assertRaises(FetchError):
            run(cfg, self.data, FakeHub({B: [d("u/a"), d("u/b")]}, fail="org/second"), T2)
        after = {p: p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_credential_like_ids_are_never_stored(self):
        listing = [d("u/a"), d(HF_ID), d(GH_ID)]
        self.snap(listing, now=T1)
        self.snap(listing, now=T2)
        leak = re.compile("hf_[A-Za-z]{20,}|ghp_[A-Za-z0-9]{20,}")
        for path in self.data.rglob("*"):
            if path.is_file():
                text = path.read_text()
                self.assertNotIn(HF_ID, text, path)
                self.assertNotIn(GH_ID, text, path)
                self.assertIsNone(leak.search(text), path)
        redacted = [line for line in self.tsv().splitlines() if line.startswith("redacted:")]
        self.assertEqual(len(redacted), 2)
        self.assertEqual(json.loads((self.data / "run.json").read_text())["changes"], 0)
        self.assertEqual(json.loads((self.data / "bases.json").read_text())[0]["uploaders"], 3)

    def test_missing_redacted_id_is_deleted_without_probe(self):
        self.snap([d("u/a"), d(HF_ID), d(GH_ID)], now=T1)
        self.snap([d("u/a"), d(GH_ID)], probes={}, now=T3)  # FakeHub.probe raises KeyError if called
        [(repo, kind)] = self.changes()
        self.assertEqual(kind, "deleted")
        self.assertTrue(repo.startswith("redacted:"))
        self.assertNotIn(repo, self.tsv())
