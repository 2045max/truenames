"""Watchlist and events: parsed and validated once, at the TOML boundary."""

import datetime as dt
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

RELATIONS = ("finetune", "adapter", "quantized", "merge")
STATUSES = ("confirmed", "reported", "rumor")
KINDS = ("appeared", "deleted", "renamed", "unlinked", "gated", "ungated")

REPO_ID = re.compile(r"^[\w.-]+/[\w.-]+$")
ORIGIN = re.compile(r"^[A-Z]{2}$")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Watch:
    title: str
    start: dt.date
    end: dt.date
    title_en: str | None = None


@dataclass(frozen=True)
class Model:
    id: str
    origin: str


@dataclass(frozen=True)
class Event:
    date: dt.date
    title: str
    summary: str
    status: str
    sources: tuple[str, ...]
    title_en: str | None = None
    summary_en: str | None = None


@dataclass(frozen=True)
class Config:
    watch: Watch
    models: tuple[Model, ...]
    events: tuple[Event, ...]


def _date(value, where, errors):
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{where}: bad date {value!r}")
        return None


def _optional_text(doc, key, where, errors):
    value = doc.get(key)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        errors.append(f"{where}: {key} must be non-empty text when given")
    return value


def parse_config(watch_doc: dict, events_doc: dict) -> Config:
    errors: list[str] = []

    w = watch_doc.get("watch", {})
    start = _date(w.get("start"), "watch.start", errors)
    end = _date(w.get("end"), "watch.end", errors)
    if start and end and start >= end:
        errors.append("watch: start must be before end")
    if not w.get("title"):
        errors.append("watch.title is required")
    watch_title_en = _optional_text(w, "title_en", "watch", errors)

    models = []
    seen = set()
    for i, m in enumerate(watch_doc.get("model", [])):
        mid, origin = m.get("id", ""), m.get("origin", "")
        if not REPO_ID.match(mid):
            errors.append(f"model[{i}]: bad id {mid!r}")
        if not ORIGIN.match(origin):
            errors.append(f"model[{i}] {mid}: origin must be a 2-letter ISO code, got {origin!r}")
        if mid in seen:
            errors.append(f"model[{i}]: duplicate id {mid}")
        seen.add(mid)
        models.append(Model(mid, origin))

    events = []
    for i, e in enumerate(events_doc.get("event", [])):
        where = f"event[{i}] {e.get('title', '')!r}"
        date = _date(e.get("date"), where, errors)
        status = e.get("status")
        sources = tuple(e.get("sources", []))
        if status not in STATUSES:
            errors.append(f"{where}: status must be one of {', '.join(STATUSES)}, got {status!r}")
        if not e.get("title") or not e.get("summary"):
            errors.append(f"{where}: title and summary are required")
        if len(sources) < 1:
            errors.append(f"{where}: at least one source is required")
        if status == "confirmed" and len(sources) < 2:
            errors.append(f"{where}: confirmed needs at least two sources")
        for s in sources:
            if not str(s).startswith(("https://", "http://")):
                errors.append(f"{where}: source is not a URL: {s!r}")
        events.append(Event(date, e.get("title", ""), e.get("summary", ""), status, sources,
                            _optional_text(e, "title_en", where, errors), _optional_text(e, "summary_en", where, errors)))

    if errors:
        raise ConfigError("\n".join(errors))
    return Config(Watch(w["title"], start, end, watch_title_en), tuple(models), tuple(sorted(events, key=lambda e: e.date)))


def load_config(root: Path) -> Config:
    with open(root / "config" / "watchlist.toml", "rb") as f:
        watch_doc = tomllib.load(f)
    with open(root / "config" / "events.toml", "rb") as f:
        events_doc = tomllib.load(f)
    return parse_config(watch_doc, events_doc)
