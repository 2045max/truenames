"""One snapshot run: fetch everything, diff against stored state, then write all files at once."""

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from .config import RELATIONS, Config
from .hf import BaseInfo, Derivative, Probe

# Token prefixes that push protection and secret scanners flag; a repo id containing one is never stored.
CREDENTIALS = [re.compile(p) for p in (
    r"(?<![A-Za-z0-9])(?:hf_|api_org_|gh[pousr]_|github_pat_|glpat-|sk-|sk_live_|xox[bpar]-)[A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}",
    r"(?<![A-Za-z0-9])AIza[A-Za-z0-9_-]{20,}",
)]
REDACTED = "redacted:"

HISTORY_FIELDS = ["run_ts", "base", "downloads", "n_finetune", "n_adapter", "n_quantized", "n_merge", "derivative_downloads"]


@dataclass(frozen=True)
class Row:
    """One line of data/derivatives/<org>__<name>.tsv."""

    id: str
    relation: str
    gated: bool
    created_at: str


def redact(rid: str) -> str:
    """Replace a credential-like repo id with a stable stand-in, so runs still match it."""
    if any(p.search(rid) for p in CREDENTIALS):
        return REDACTED + hashlib.sha256(rid.encode()).hexdigest()[:16]
    return rid


def tsv_name(base: str) -> str:
    return base.replace("/", "__") + ".tsv"


def read_tsv(path: Path) -> dict[str, Row] | None:
    if not path.exists():
        return None
    rows = {}
    for line in path.read_text().splitlines():
        rid, rel, gated, created = line.split("\t")
        rows[rid] = Row(rid, rel, gated == "true", created)
    return rows


def format_tsv(rows: dict[str, Row]) -> str:
    return "".join(f"{r.id}\t{r.relation}\t{'true' if r.gated else 'false'}\t{r.created_at}\n" for r in sorted(rows.values(), key=lambda r: r.id))


def diff(base: str, old: dict[str, Row] | None, new: list[Derivative], probe: Callable[[str], Probe | None]):
    """Return (state, [(repo, kind)]). `old is None` means first run for this base: a baseline, no events."""
    state = {d.id: Row(d.id, d.relation, d.gated, d.created_at) for d in new}
    if old is None:
        return state, []
    changes = []
    renamed_to = set()
    for rid in sorted(old.keys() - state.keys()):
        p = None if rid.startswith(REDACTED) else probe(rid)  # a redacted id cannot be looked up
        if p is None:
            kind = "deleted"
        elif p.id != rid:
            kind = "renamed"
            renamed_to.add(p.id)
        elif base in p.bases:
            state[rid] = old[rid]  # the list missed it but the repo still points here
            continue
        else:
            kind = "unlinked"
        changes.append((rid, kind))
    for rid in sorted(state.keys() - old.keys() - renamed_to):
        changes.append((rid, "appeared"))
    for rid in sorted(state.keys() & old.keys()):
        if state[rid].gated != old[rid].gated:
            changes.append((rid, "gated" if state[rid].gated else "ungated"))
    return state, sorted(changes)


def summarize(model, info: BaseInfo, state: dict[str, Row], listed: list[Derivative]) -> dict:
    downloads = {d.id: d.downloads for d in listed}
    counts = {r: 0 for r in RELATIONS}
    dl = {r: 0 for r in RELATIONS}
    for row in state.values():
        counts[row.relation] += 1
        dl[row.relation] += downloads.get(row.id, 0)
    return {
        "id": info.id,
        "origin": model.origin,
        "downloads": info.downloads,
        "downloads_all_time": info.downloads_all_time,
        "likes": info.likes,
        "gated": info.gated,
        "license": info.license,
        "created_at": info.created_at,
        "counts": counts,
        "derivative_downloads": dl,
        "uploaders": len({rid.split("/")[0] for rid in state}),  # a redacted id has no "/" and counts as its own uploader
    }


def _history(path: Path, rows: list[dict]) -> str:
    keys = {(r["run_ts"], r["base"]) for r in rows}
    old = []
    if path.exists():
        old = [r for r in csv.DictReader(path.read_text().splitlines()) if (r["run_ts"], r["base"]) not in keys]
    buf = io.StringIO()
    w = csv.DictWriter(buf, HISTORY_FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(old + rows)
    return buf.getvalue()


def run(cfg: Config, data: Path, hub, now: dt.datetime | None = None) -> dict:
    """Fetch all bases, then write. Raises on any fetch failure before touching data/."""
    t0 = time.monotonic()
    ts = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    deriv_dir = data / "derivatives"
    writes: dict[Path, str] = {}
    bases, history, changes, owners = [], [], [], set()
    for model in cfg.models:
        info = hub.base(model.id)
        listed = [replace(d, id=redact(d.id)) for d in hub.derivatives(model.id)]
        state, found = diff(model.id, read_tsv(deriv_dir / tsv_name(model.id)), listed, hub.probe)
        changes += [{"ts": ts, "base": model.id, "repo": repo, "kind": kind} for repo, kind in found]
        s = summarize(model, info, state, listed)
        bases.append(s)
        history.append({"run_ts": ts, "base": model.id, "downloads": info.downloads,
                        **{f"n_{r}": s["counts"][r] for r in RELATIONS},
                        "derivative_downloads": sum(s["derivative_downloads"].values())})
        owners |= {rid.split("/")[0] for rid in state}
        writes[deriv_dir / tsv_name(model.id)] = format_tsv(state)
        print(f"{model.id}: {len(state)} derivatives, {len(found)} changes", flush=True)

    # Appends first: a crash between renames repeats events rather than losing them.
    log = data / "changes.ndjson"
    old_log = log.read_text() if log.exists() else ""
    ordered = {
        log: old_log + "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in changes),
        data / "history.csv": _history(data / "history.csv", history),
        **writes,
        data / "bases.json": json.dumps(bases, ensure_ascii=False, indent=1) + "\n",
    }
    summary = {
        "ts": ts,
        "bases": len(bases),
        "derivatives": sum(sum(b["counts"].values()) for b in bases),
        "uploaders": len(owners),
        "changes": len(changes),
        "requests": hub.requests,
        "seconds": round(time.monotonic() - t0, 1),
    }
    ordered[data / "run.json"] = json.dumps(summary, indent=1) + "\n"

    deriv_dir.mkdir(parents=True, exist_ok=True)
    tmp = []
    for path, text in ordered.items():
        t = path.with_name(path.name + ".tmp")
        t.write_text(text)
        tmp.append((t, path))
    for t, path in tmp:
        os.replace(t, path)
    keep = {p.name for p in writes}
    for stale in deriv_dir.glob("*.tsv"):
        if stale.name not in keep:
            stale.unlink()
    return summary
