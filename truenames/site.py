"""Render site/ from config + data/. Pure: no network."""

import csv
import datetime as dt
import hashlib
import json
import re
import shutil
from html import escape
from pathlib import Path
from xml.sax.saxutils import escape as xesc, quoteattr

from .config import RELATIONS, Config

HF = "https://huggingface.co"
REPO = "https://github.com/true-names-space/truenames"
SITE = "https://truenames.space/"
CONTENT = Path(__file__).resolve().parent.parent / "content"
KIND_CLASS = {"appeared": "up", "deleted": "down", "unlinked": "down", "renamed": "mid", "gated": "mid", "ungated": "mid"}
GONE = ("deleted", "unlinked")
DATA_FILES = [
    ("data/bases.json", "每个基座的最新数据。JSON 数组，每项字段：id, origin（国家代码）, downloads（30 天）, downloads_all_time, likes, gated, license, created_at, counts{finetune,adapter,quantized,merge}, derivative_downloads{同上，30 天}, uploaders（衍生上传者去重数）。"),
    ("data/history.csv", "每次运行每个基座一行。列：run_ts, base, downloads, n_finetune, n_adapter, n_quantized, n_merge, derivative_downloads。"),
    ("data/run.json", "最近一次成功运行：ts, bases, derivatives, uploaders（全部衍生的上传者去重数）, changes, requests, seconds。"),
]


# Every user-facing string, per language. "dir" is where the language's pages live in site/.
# Countdown templates are shared by the Python render and the in-page JS.
T = {
    "zh": {
        "dir": "", "hreflang": "zh-CN", "name": "中文", "about_src": "about.html",
        "rel": {"finetune": "微调", "adapter": "适配器", "quantized": "量化", "merge": "合并"},
        "kind": {"appeared": "新增", "deleted": "删除或转私有", "renamed": "改名", "unlinked": "解除关联", "gated": "加访问门槛", "ungated": "取消访问门槛"},
        "status": {"confirmed": "事实", "reported": "报道", "rumor": "传言"},
        "not_started": "观察尚未开始，距开始 {n} 天", "running": "第 {d} 天 / {total}，剩余 {left} 天", "ended": "观察已结束（共 {total} 天）",
        "intro": "记录 Hugging Face 上一组开源权重基座模型和它们的直接衍生仓库（微调、适配器、量化、合并），每 8 小时一次，从 {start} 到 {end}。",
        "about": "名字与背景", "back": "返回 {title}",
        "waiting": '<div class="card"><h2>等待首次快照</h2><p>还没有数据。第一次定时运行后这里会显示数字。</p></div>',
        "kpis": ("观察基座数", "衍生仓库总数", "衍生 30 天下载", "本次更新 新增 / 消失", "7 天 新增 / 消失", "衍生上传者数 *"),
        "kpi_note": "更新于 {ts}（UTC）。* 上传者数是所有衍生仓库所属账号的去重总数。页面、订阅和网站上的数据文件只有基座和数字，不出现任何衍生仓库名或账号。",
        "board": "基座排行", "board_note": "按衍生总数排序。点合计数可在 Hugging Face 上看完整衍生列表。“需申请”表示下载基座前要在 Hugging Face 上申请访问。",
        "gated": "需申请", "th_base": "基座", "th_origin": "来源", "th_dl": "30 天下载", "th_total": "合计", "th_week": "7 天变化",
        "changes": "最近变化", "changes_empty": "基线已建立，还没有记录到变化。", "changes_note": "每次更新每个基座一行，只给各类变化的数量，最近 50 行，时间为 UTC。", "th_time": "时间",
        "events": "事件", "events_note": "事实：至少两个独立来源。报道：有媒体报道。传言：未经证实。", "source": "来源 {i}",
        "method": """<div class="card" id="method"><h2>方法说明</h2>
<p>只统计直接衍生：仓库元数据里把某个基座写成 base_model 的仓库。衍生的衍生不算。</p>
<p>每 8 小时抓一次 Hugging Face 公开 API。下载数是 Hugging Face 给出的估计值，统计口径由平台决定。</p>
<p>一个衍生仓库从列表里消失时，会单独查一次：查不到记为“删除或转私有”，跳转到新名字记为“改名”，还在但不再指向这个基座记为“解除关联”，仍然指向这个基座则视为列表误差，不记录。</p>
<p>页面、订阅和网站上的数据文件只有基座和数字，不出现任何衍生仓库名或账号。仓库里的 data/ 保存 Hugging Face 公开的衍生仓库 id，只用来比对变化。</p>
<p>观察名单按各机构 30 天下载量选出，欢迎通过 PR 补充。数据以 CC BY 4.0 许可发布。</p></div>""",
        "contributing": "参与贡献", "license": "代码 MIT · 数据 CC BY 4.0",
    },
    "en": {
        "dir": "en/", "hreflang": "en", "name": "English", "about_src": "about.en.html",
        "rel": {"finetune": "Fine-tunes", "adapter": "Adapters", "quantized": "Quantized", "merge": "Merges"},
        "kind": {"appeared": "New", "deleted": "Deleted or private", "renamed": "Renamed", "unlinked": "Unlinked", "gated": "Gated", "ungated": "Ungated"},
        "status": {"confirmed": "Confirmed", "reported": "Reported", "rumor": "Rumor"},
        "not_started": "Not started yet. Days until start: {n}", "running": "Day {d} of {total}. Days left: {left}", "ended": "Observation over ({total} days)",
        "intro": "Tracks a set of open-weight base models on Hugging Face and their direct derivative repos (fine-tunes, adapters, quantized, merges) every 8 hours, from {start} to {end}. ",
        "about": "Name and background", "back": "Back to {title}",
        "waiting": '<div class="card"><h2>Waiting for the first snapshot</h2><p>No data yet. Numbers show up here after the first scheduled run.</p></div>',
        "kpis": ("Base models watched", "Derivative repos", "Derivative downloads, 30 days", "Last update: new / gone", "7 days: new / gone", "Derivative uploaders *"),
        "kpi_note": "Updated {ts} (UTC). * Uploaders is the number of distinct accounts that own a derivative repo. The pages, the feed and the data files on this site hold only base models and numbers, never a derivative repo name or account.",
        "board": "Base models", "board_note": "Sorted by number of derivatives. Click a total to see the full derivative list on Hugging Face. “Gated” means you have to request access on Hugging Face before downloading the base model.",
        "gated": "Gated", "th_base": "Base model", "th_origin": "Origin", "th_dl": "Downloads, 30 days", "th_total": "Total", "th_week": "7-day change",
        "changes": "Recent changes", "changes_empty": "Baseline recorded. No changes yet.", "changes_note": "One row per base model per update, with counts for each kind of change. Latest 50 rows, times in UTC.", "th_time": "Time",
        "events": "Events", "events_note": "Confirmed: at least two independent sources. Reported: covered by the press. Rumor: unconfirmed.", "source": "Source {i}",
        "method": """<div class="card" id="method"><h2>Method</h2>
<p>Only direct derivatives count: repos whose metadata names a base model as base_model. Derivatives of derivatives are not counted.</p>
<p>The public Hugging Face API is read every 8 hours. Download counts are Hugging Face estimates, counted the way the platform counts them.</p>
<p>When a derivative repo drops out of the list, it is looked up once more. If it can't be found, it is recorded as “deleted or private”. If it redirects to a new name, “renamed”. If it still exists but no longer points to the base model, “unlinked”. If it still points to the base model, the gap is treated as a listing glitch and not recorded.</p>
<p>The pages, the feed and the data files on this site hold only base models and numbers, never a derivative repo name or account. The repository's data/ folder keeps the public derivative repo ids from Hugging Face, only to detect changes.</p>
<p>The watchlist was picked by each organisation's 30-day downloads. Additions are welcome by PR. The data is published under CC BY 4.0.</p></div>""",
        "contributing": "Contributing", "license": "Code MIT · Data CC BY 4.0",
        "about_missing": '<div class="card"><p>This page has not been translated yet. <a href="../about.html" hreflang="zh-CN" lang="zh-CN">Read it in Chinese</a>.</p></div>\n',
    },
}


def _tr(obj, field: str, lang: str) -> str:
    """obj.<field>_<lang> when set, else the Chinese obj.<field>."""
    return getattr(obj, f"{field}_{lang}", None) or getattr(obj, field)


def _up(lang: str) -> str:
    return "../" * T[lang]["dir"].count("/")


def load_data(data: Path) -> dict:
    def j(name, default):
        p = data / name
        return json.loads(p.read_text()) if p.exists() else default

    hist = data / "history.csv"
    log = data / "changes.ndjson"
    return {
        "bases": j("bases.json", []),
        "run": j("run.json", None),
        "history": list(csv.DictReader(hist.read_text().splitlines())) if hist.exists() else [],
        "changes": [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else [],
    }


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _n(x) -> str:
    return f"{int(x):,}"


def _total(row: dict) -> int:
    return sum(int(row[f"n_{r}"]) for r in RELATIONS)


def week_delta(history: list[dict]) -> dict[str, int]:
    """Change in derivative count per base over the last 7 days of history."""
    by_base: dict[str, list[dict]] = {}
    for r in history:
        by_base.setdefault(r["base"], []).append(r)
    out = {}
    for base, rows in by_base.items():
        rows.sort(key=lambda r: r["run_ts"])
        cutoff = _ts(rows[-1]["run_ts"]) - dt.timedelta(days=7)
        older = [r for r in rows if _ts(r["run_ts"]) <= cutoff]
        if older:
            out[base] = _total(rows[-1]) - _total(older[-1])
    return out


def day_of(watch, today: dt.date) -> tuple[int, int, int]:
    """(day number, days left, total days); day 0 means not started."""
    total = (watch.end - watch.start).days
    if today < watch.start:
        return 0, total, total
    return min((today - watch.start).days + 1, total), max((watch.end - today).days, 0), total


def _hf(repo: str) -> str:
    return f'<a href="{HF}/{escape(repo)}">{escape(repo)}</a>'


def _signed(n: int) -> str:
    return f"+{n:,}" if n > 0 else f"{n:,}"


CSS = """
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--fg:#222;--mute:#666;--line:#eee;--link:#1a56db;--up:#178038;--down:#c0392b;--mid:#8a6d00;--tag:#eef}
@media(prefers-color-scheme:dark){:root{--bg:#111418;--card:#1b1f24;--fg:#e6e6e6;--mute:#9aa0a6;--line:#2c3138;--link:#7aa7ff;--up:#4cc26b;--down:#ff6b5b;--mid:#e0b84a;--tag:#262c40}}
body{font:14px/1.6 system-ui,sans-serif;margin:0;padding:20px;background:var(--bg);color:var(--fg)}
main{max-width:1100px;margin:0 auto}
h1{font-size:22px;margin:0 0 6px}h2{font-size:16px;margin:0 0 10px}
p{margin:4px 0}.mute,small{color:var(--mute)}small{font-size:12px}
.card{background:var(--card);border-radius:8px;padding:16px;box-shadow:0 1px 3px #0002;margin-bottom:16px;overflow-x:auto}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px}
.kpi{background:var(--card);border-radius:8px;padding:12px 16px;box-shadow:0 1px 3px #0002}
.kpi b{display:block;font-size:22px}.kpi span{color:var(--mute);font-size:12px}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;white-space:nowrap}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}td.repo{white-space:normal;word-break:break-all}
.tag{display:inline-block;background:var(--tag);border-radius:4px;padding:1px 6px;font-size:12px}
.up{color:var(--up)}.down{color:var(--down)}.mid{color:var(--mid)}
ol.events{padding-left:20px}ol.events li{margin-bottom:12px}
footer{text-align:center;font-size:12px;color:var(--mute);margin:24px 0}
"""

JS_VARS = {"n": "Math.round((s-today)/D)", "d": "d", "total": "total", "left": "left"}


def _js_text(template: str) -> str:
    """'第 {d} 天' -> '第 '+d+' 天': a JS expression for a countdown template."""
    parts = re.split(r"\{(\w+)\}", template)
    return "+".join(JS_VARS[p] if i % 2 else "'" + p.replace("\\", "\\\\").replace("'", "\\'") + "'" for i, p in enumerate(parts) if p)


def _js(t: dict) -> str:
    return f"""
(function(){{var e=document.getElementById('day');if(!e)return;
var s=Date.parse(e.dataset.start+'T00:00:00Z'),n=Date.parse(e.dataset.end+'T00:00:00Z'),t=Date.now(),D=864e5,total=Math.round((n-s)/D);
var today=Math.floor(t/D)*D;
if(today<s){{e.textContent={_js_text(t["not_started"])};return;}}
var d=Math.min(Math.round((today-s)/D)+1,total),left=Math.max(Math.round((n-today)/D),0);
e.textContent=left?({_js_text(t["running"])}):({_js_text(t["ended"])});}})();
"""


def _countdown(watch, today, t: dict) -> str:
    d, left, total = day_of(watch, today)
    if d == 0:
        text = t["not_started"].format(n=(watch.start - today).days)
    elif left == 0:
        text = t["ended"].format(total=total)
    else:
        text = t["running"].format(d=d, total=total, left=left)
    return f'<p id="day" data-start="{watch.start}" data-end="{watch.end}"><b>{text}</b></p>'


def _head(lang: str, page: str, site_title: str, title: str) -> str:
    """page is "index.html" or "about.html"; hreflang alternates point at the same page in every language."""
    alts = "".join(f'<link rel="alternate" hreflang="{o["hreflang"]}" href="{SITE}{o["dir"]}{"" if page == "index.html" else page}">' for o in T.values())
    alts += f'<link rel="alternate" hreflang="x-default" href="{SITE}{"" if page == "index.html" else page}">'
    return f"""<!DOCTYPE html>
<html lang="{T[lang]["hreflang"]}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><link rel="alternate" type="application/atom+xml" href="{_up(lang)}feed.xml" title="{escape(site_title)}">
{alts}
<style>{CSS}</style></head><body><main>
"""


def _switch(lang: str, page: str) -> str:
    """中文 / English, the current language as plain text, the others linking to this page in that language."""
    links = [o["name"] if code == lang else f'<a href="{_up(lang)}{o["dir"]}{page}" hreflang="{o["hreflang"]}" lang="{o["hreflang"]}">{o["name"]}</a>'
             for code, o in T.items()]
    return f'<p class="mute">{" / ".join(links)}</p>\n'


def render_index(cfg: Config, data: dict, today: dt.date, lang: str) -> str:
    t, w = T[lang], cfg.watch
    title = _tr(w, "title", lang)
    bases, run, changes = data["bases"], data["run"], data["changes"]
    head = _head(lang, "index.html", title, title) + f"""<h1>{escape(title)}</h1>
{_switch(lang, "index.html")}<p class="mute">{t["intro"].format(start=w.start, end=w.end)}<a href="about.html">{t["about"]}</a></p>
{_countdown(w, today, t)}
"""
    parts = [head]
    if not run:
        parts.append(t["waiting"])
    else:
        parts.append(_kpis(bases, run, changes, t))
        parts.append(_board(bases, week_delta(data["history"]), t))
        parts.append(_changes(changes, t))
    parts.append(_events(cfg, lang))
    parts.append(t["method"])
    parts.append(_footer(run, lang))
    parts.append(f"<script>{_js(t)}</script></main></body></html>\n")
    return "\n".join(parts)


def _kpis(bases, run, changes, t) -> str:
    last = [c for c in changes if c["ts"] == run["ts"]]
    cutoff = _ts(run["ts"]) - dt.timedelta(days=7)
    week = [c for c in changes if _ts(c["ts"]) > cutoff]

    def updown(cs):
        up = sum(c["kind"] == "appeared" for c in cs)
        down = sum(c["kind"] in GONE for c in cs)
        return f'<span class="up">+{up:,}</span> / <span class="down">-{down:,}</span>'

    total = sum(sum(b["counts"].values()) for b in bases)
    dl = sum(sum(b["derivative_downloads"].values()) for b in bases)
    values = (_n(len(bases)), _n(total), _n(dl), updown(last), updown(week), _n(run["uploaders"]))
    items = "".join(f'<div class="kpi"><b>{v}</b><span>{escape(k)}</span></div>' for k, v in zip(t["kpis"], values, strict=True))
    return (f'<div class="kpis">{items}</div>'
            f'<p><small>{t["kpi_note"].format(ts=escape(run["ts"]))}</small></p>')


def _board(bases, delta, t) -> str:
    rows = []
    for b in sorted(bases, key=lambda b: -sum(b["counts"].values())):
        total = sum(b["counts"].values())
        d = delta.get(b["id"])
        dcell = "—" if d is None else f'<span class="{"up" if d > 0 else "down" if d < 0 else ""}">{_signed(d)}</span>'
        rels = "".join(f'<td class="num">{_n(b["counts"][r])}</td>' for r in RELATIONS)
        rows.append(f'<tr><td class="repo">{_hf(b["id"])}{f" <span class=\"tag\">{t['gated']}</span>" if b["gated"] else ""}</td><td>{escape(b["origin"])}</td>'
                    f'<td class="num">{_n(b["downloads"])}</td>{rels}<td class="num"><a href="{HF}/models?other=base_model:{escape(b["id"])}">{_n(total)}</a></td>'
                    f'<td class="num">{dcell}</td></tr>')
    rel_th = "".join(f'<th class="num">{t["rel"][r]}</th>' for r in RELATIONS)
    return (f'<div class="card"><h2>{t["board"]}</h2><p class="mute">{t["board_note"]}</p>'
            f'<table><tr><th>{t["th_base"]}</th><th>{t["th_origin"]}</th><th class="num">{t["th_dl"]}</th>{rel_th}<th class="num">{t["th_total"]}</th><th class="num">{t["th_week"]}</th></tr>'
            f'{"".join(rows)}</table></div>')


def count_changes(changes) -> dict[tuple[str, str], dict[str, int]]:
    """(run ts, base) -> {kind: count}. Derivative repo ids stop here."""
    out: dict[tuple[str, str], dict[str, int]] = {}
    for c in changes:
        kinds = out.setdefault((c["ts"], c["base"]), {})
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    return out


def _changes(changes, t) -> str:
    recent = sorted(count_changes(changes).items(), reverse=True)[:50]
    if not recent:
        return f'<div class="card"><h2>{t["changes"]}</h2><p class="mute">{t["changes_empty"]}</p></div>'
    rows = "".join(
        f'<tr><td>{escape(ts[:16].replace("T", " "))}</td><td class="repo">{_hf(base)}</td>'
        + "".join(f'<td class="num {KIND_CLASS[k]}">{_n(kinds[k]) if k in kinds else ""}</td>' for k in t["kind"])
        + "</tr>"
        for (ts, base), kinds in recent)
    kind_th = "".join(f'<th class="num">{v}</th>' for v in t["kind"].values())
    return (f'<div class="card" id="changes"><h2>{t["changes"]}</h2><p class="mute">{t["changes_note"]}</p>'
            f'<table><tr><th>{t["th_time"]}</th><th>{t["th_base"]}</th>{kind_th}</tr>{rows}</table></div>')


def _events(cfg: Config, lang: str) -> str:
    t = T[lang]
    items = []
    for e in sorted(cfg.events, key=lambda e: e.date, reverse=True):
        src = " · ".join(f'<a href="{escape(s)}">{t["source"].format(i=i)}</a>' for i, s in enumerate(e.sources, 1))
        items.append(f'<li><b>{e.date}</b> <span class="tag">{t["status"][e.status]}</span> {escape(_tr(e, "title", lang))}<br>'
                     f'<span class="mute">{escape(_tr(e, "summary", lang))}</span><br><small>{src}</small></li>')
    return (f'<div class="card"><h2>{t["events"]}</h2><p class="mute">{t["events_note"]}</p>'
            f'<ol class="events">{"".join(items)}</ol></div>')


def _footer(run, lang: str) -> str:
    t, up = T[lang], _up(lang)
    links = [f'<a href="{up}{p}">{p.split("/")[-1]}</a>' for p, _ in DATA_FILES] if run else []
    links += [f'<a href="about.html">{t["about"]}</a>', f'<a href="{up}feed.xml">feed.xml</a>', f'<a href="{up}llms.txt">llms.txt</a>', f'<a href="{REPO}">GitHub</a>',
              f'<a href="{REPO}/blob/main/CONTRIBUTING.md">{t["contributing"]}</a>']
    return f'<footer>{" · ".join(links)}<br>{t["license"]}</footer>'


def render_about(cfg: Config, run, lang: str) -> str:
    t = T[lang]
    title = _tr(cfg.watch, "title", lang)
    src = CONTENT / t["about_src"]
    body = re.sub(r"<!--.*?-->\s*", "", src.read_text(), flags=re.S) if src.is_file() else t["about_missing"]
    return (_head(lang, "about.html", title, f"{t['about']} · {title}")
            + f'<h1>{t["about"]}</h1>\n{_switch(lang, "about.html")}<p class="mute"><a href="index.html">{t["back"].format(title=escape(title))}</a></p>\n'
            + body + _footer(run, lang) + "\n</main></body></html>\n")


def render_feed(cfg: Config, data: dict, now: dt.datetime) -> str:
    entries = []
    by_run: dict[str, list[tuple[str, dict[str, int]]]] = {}
    for (ts, base), kinds in sorted(count_changes(data["changes"]).items()):
        by_run.setdefault(ts, []).append((base, kinds))
    for ts, rows in by_run.items():
        up = sum(k.get("appeared", 0) for _, k in rows)
        down = sum(k.get(g, 0) for _, k in rows for g in GONE)
        n = sum(sum(k.values()) for _, k in rows)
        lines = "\n".join(f'{base}: ' + "，".join(f"{v} {k[kind]}" for kind, v in T["zh"]["kind"].items() if kind in k) for base, k in rows)
        entries.append((ts, f"urn:truenames:run:{ts}", f"{ts[:16].replace('T', ' ')} UTC 更新：新增 {up}，消失 {down}，共 {n} 条变化", lines, "./#changes"))
    for e in cfg.events:
        key = hashlib.sha1(e.title.encode()).hexdigest()[:12]
        body = e.summary + "\n" + "\n".join(e.sources)
        entries.append((f"{e.date}T00:00:00Z", f"urn:truenames:event:{e.date}:{key}", f"[{T['zh']['status'][e.status]}] {e.title}", body, e.sources[0]))
    entries.sort(key=lambda x: x[0], reverse=True)
    entries = entries[:50]
    updated = entries[0][0] if entries else now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
           f"<title>{xesc(cfg.watch.title)}</title>", "<id>urn:truenames:feed</id>",
           f"<updated>{updated}</updated>", '<link rel="alternate" href="./"/>', '<link rel="self" href="feed.xml"/>',
           "<author><name>True Names</name></author>"]
    for ts, eid, title, body, link in entries:
        out.append(f'<entry><id>{xesc(eid)}</id><title>{xesc(title)}</title><updated>{ts}</updated>'
                   f'<link href={quoteattr(link)}/><content type="text">{xesc(body)}</content></entry>')
    out.append("</feed>\n")
    return "\n".join(out)


def render_llms(cfg: Config) -> str:
    w = cfg.watch
    files = "\n".join(f"- [{p}]({p}): {desc}" for p, desc in DATA_FILES)
    return f"""# {w.title}

> 观察 Hugging Face 上一组开源权重基座模型及其直接衍生仓库（finetune / adapter / quantized / merge）的数量、下载量与增减。观察期 {w.start} 到 {w.end}，每 8 小时更新一次（UTC 0、8、16 点）。只收数据和有来源的事件，不做评论。

A neutral tracker of open-weight base models on Hugging Face and their direct derivatives, refreshed every 8 hours from {w.start} to {w.end}. All URLs below are relative to this file.

## Data files

{files}

## Other

- [feed.xml](feed.xml): Atom feed, one entry per run with changes and one per event.
- [index.html](index.html): human-readable page.
- [about.html](about.html): 名字与背景. Where the name comes from (Vernor Vinge's True Names), the cypherpunks, the 1990s crypto wars, and what the TRACE bill text says about agentic attack tools. Sourced prose, no data.
- [en/index.html](en/index.html): the human-readable page in English.
- [en/about.html](en/about.html): the name-and-background page in English.
- Source and contribution guide: {REPO}

## Notes

- Published files hold base model ids and numbers only; no derivative repo id or uploader account appears on this site.
- Direct derivatives only (repos whose metadata names the base as base_model).
- Download counts are Hugging Face estimates; `downloads` is the last 30 days.
- Watchlist seeded by 30-day downloads per organisation; edit via PR to config/watchlist.toml.
- Licence: data CC BY 4.0, code MIT.
"""


def build(cfg: Config, data_dir: Path, out: Path, now: dt.datetime | None = None) -> None:
    now = now or dt.datetime.now(dt.timezone.utc)
    data = load_data(data_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "data").mkdir()
    for p, _ in DATA_FILES:
        src = data_dir / p.removeprefix("data/")
        if src.is_file():
            shutil.copyfile(src, out / p)
    for lang, t in T.items():
        (out / t["dir"]).mkdir(exist_ok=True)
        (out / t["dir"] / "index.html").write_text(render_index(cfg, data, now.date(), lang))
        (out / t["dir"] / "about.html").write_text(render_about(cfg, data["run"], lang))
    (out / "feed.xml").write_text(render_feed(cfg, data, now))
    (out / "llms.txt").write_text(render_llms(cfg))
    (out / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    (out / ".nojekyll").write_text("")
