"""Hugging Face Hub API client. Raw JSON is parsed into records here and nowhere else."""

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .config import RELATIONS

API = "https://huggingface.co/api"
RETRIES = 6
REPACKAGED = {"quantized", "adapter"}  # a quantized or LoRA copy is not a base model
# Some first-party quant copies carry no base_model tag, so their name is the only signal.
QUANT_SUFFIX = re.compile(r"[-_](awq|gptq|gguf|fp8|nvfp4|mlx|bnb-4bit|int4|int8)$", re.IGNORECASE)


class FetchError(Exception):
    pass


@dataclass(frozen=True)
class Derivative:
    id: str
    relation: str
    gated: bool
    created_at: str
    downloads: int


@dataclass(frozen=True)
class BaseInfo:
    id: str
    downloads: int
    downloads_all_time: int
    likes: int
    gated: bool
    license: str
    created_at: str


@dataclass(frozen=True)
class Probe:
    """What GET /api/models/<id> says about a repo that still exists."""

    id: str
    bases: frozenset[str]


def _gated(value) -> bool:
    return value not in (False, None)


def base_links(tags) -> dict[str, str | None]:
    """Map each base repo named in `base_model:` tags to its relation (None if untagged)."""
    out: dict[str, str | None] = {}
    for t in tags or ():
        if not t.startswith("base_model:"):
            continue
        rest = t[len("base_model:"):]
        rel, _, rid = rest.partition(":")
        if rid and rel in RELATIONS:
            out[rid] = rel
        else:
            out.setdefault(rest, None)
    return out


def parse_derivative(item: dict, base: str) -> Derivative | None:
    relation = base_links(item.get("tags")).get(base)
    if relation is None:
        return None
    return Derivative(item["id"], relation, _gated(item.get("gated")), item.get("createdAt", ""), int(item.get("downloads") or 0))


def parse_base(item: dict) -> BaseInfo:
    card = item.get("cardData") or {}
    lic = card.get("license") or ""
    return BaseInfo(
        item["id"],
        int(item.get("downloads") or 0),
        int(item.get("downloadsAllTime") or 0),
        int(item.get("likes") or 0),
        _gated(item.get("gated")),
        ", ".join(lic) if isinstance(lic, list) else str(lic),
        item.get("createdAt", ""),
    )


def _q(params) -> str:
    return urllib.parse.urlencode(params, safe="/:[]")


class Hub:
    def __init__(self, token: str | None = None, sleep=time.sleep):
        self.token = token
        self.sleep = sleep
        self.requests = 0
        self.unrelated = 0

    def _get(self, url: str, missing_ok: bool = False):
        """Return (json, headers). With missing_ok, 401/404 return (None, headers)."""
        headers = {"User-Agent": "truenames-watch", "Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        for attempt in range(RETRIES):
            self.requests += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                    body, hdrs = json.load(r), r.headers
                self._pace(hdrs)
                return body, hdrs
            except urllib.error.HTTPError as e:
                if missing_ok and e.code in (401, 404):
                    return None, e.headers
                if e.code != 429 and e.code < 500:
                    raise FetchError(f"{e.code} {url}") from e
                wait = self._reset(e.headers) if e.code == 429 else 2 ** attempt
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
                wait = 2 ** attempt
            print(f"retry {attempt + 1} in {wait}s: {url}", file=sys.stderr)
            self.sleep(wait)
        raise FetchError(f"gave up after {RETRIES} tries: {url}")

    @staticmethod
    def _reset(hdrs) -> int:
        m = re.search(r"t=(\d+)", hdrs.get("ratelimit", "") or "")
        return int(m.group(1)) + 1 if m else 30

    def _pace(self, hdrs):
        m = re.search(r"r=(\d+)", hdrs.get("ratelimit", "") or "")
        if m and int(m.group(1)) < 3:
            self.sleep(self._reset(hdrs))

    def derivatives(self, base: str) -> list[Derivative]:
        fields = ["downloads", "gated", "tags", "createdAt"]
        params = [("filter", f"base_model:{base}"), ("limit", 1000), ("sort", "createdAt"), ("direction", -1)]
        url = f"{API}/models?{_q(params + [('expand[]', f) for f in fields])}"
        out: dict[str, Derivative] = {}
        while url:
            items, hdrs = self._get(url)
            for item in items:
                d = parse_derivative(item, base)
                if d is None:
                    self.unrelated += 1
                else:
                    out[d.id] = d
            m = re.search(r'<([^>]+)>;\s*rel="next"', hdrs.get("Link", "") or "")
            url = m.group(1) if m else None
        return sorted(out.values(), key=lambda d: d.id)

    def base(self, base: str) -> BaseInfo:
        fields = ["downloads", "downloadsAllTime", "createdAt", "cardData", "gated", "likes"]
        item, _ = self._get(f"{API}/models/{base}?{_q([('expand[]', f) for f in fields])}")
        return parse_base(item)

    def probe(self, repo: str) -> Probe | None:
        """None means 401/404: deleted or made private. A redirect shows up as a different id."""
        item, _ = self._get(f"{API}/models/{repo}?{_q([('expand[]', 'tags')])}", missing_ok=True)
        if item is None:
            return None
        return Probe(item["id"], frozenset(b for b, rel in base_links(item.get("tags")).items() if rel))

    def top_models(self, org: str, pipelines: set[str], n: int) -> list[tuple[str, int]]:
        params = [("author", org), ("sort", "downloads"), ("direction", -1), ("limit", 100),
                  ("expand[]", "downloads"), ("expand[]", "pipeline_tag"), ("expand[]", "tags")]
        items, _ = self._get(f"{API}/models?{_q(params)}")
        hits = [(i["id"], int(i.get("downloads") or 0)) for i in items
                if i.get("pipeline_tag") in pipelines
                and not set(base_links(i.get("tags")).values()) & REPACKAGED
                and not QUANT_SUFFIX.search(i["id"])]
        return hits[:n]
