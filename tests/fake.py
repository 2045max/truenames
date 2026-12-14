from truenames.config import parse_config
from truenames.hf import BaseInfo, Derivative, FetchError, Probe

WATCH = {"watch": {"title": "T", "start": "2026-12-14", "end": "2027-03-24"}}
EVENT = {"event": [{"date": "2026-12-14", "title": "观察开始", "summary": "s", "status": "confirmed",
                    "sources": ["https://example.org/a", "https://example.org/b"]}]}


def config(*models):
    return parse_config({**WATCH, "model": [{"id": m, "origin": "CN"} for m in models]}, EVENT)


def d(repo, relation="finetune", gated=False, downloads=1):
    return Derivative(repo, relation, gated, "2026-01-01T00:00:00.000Z", downloads)


class FakeHub:
    """Serves a fixed view of the Hub. `probes` maps repo -> Probe or None; `fail` names a base that errors."""

    def __init__(self, listing, probes=None, fail=None):
        self.listing, self.probes, self.fail = listing, probes or {}, fail
        self.requests = 0

    def base(self, base):
        self.requests += 1
        return BaseInfo(base, 100, 1000, 5, False, "apache-2.0", "2025-01-01T00:00:00.000Z")

    def derivatives(self, base):
        self.requests += 1
        if base == self.fail:
            raise FetchError("boom")
        return self.listing[base]

    def probe(self, repo):
        self.requests += 1
        return self.probes[repo]


__all__ = ["FakeHub", "Probe", "config", "d"]
