import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from truenames.hf import FetchError
from truenames.snapshot import run

from .fake import FakeHub, Probe, config, d

B = "org/base"
T1 = dt.datetime(2026, 12, 14, 0, tzinfo=dt.timezone.utc)
T2 = dt.datetime(2026, 12, 14, 8, tzinfo=dt.timezone.utc)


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
