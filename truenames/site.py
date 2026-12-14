"""Render site/ from config + data/. Pure: no network."""

import csv
import datetime as dt
import hashlib
import json
import math
import random
import re
import shutil
from html import escape, unescape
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
        "nav": ("基座", "变化", "事件", "方法"),
        "top5": "衍生最多的 5 个基座",
        "teaser": "站名取自弗诺·文奇 1981 年的中篇小说《真名实姓》（True Names）。小说里的黑客彼此只用化名，谁知道了一个巫师的真名，谁就能逼他替自己做事。九十年代的加密战争里，密码朋克主张广泛使用强加密，美国政府则把加密技术列入军需品清单，出口要事先获批。如今 TRACE 法案草案要求平台在用户下载或上传“受管辖模型”之前收集身份信息，并把微调、合并、量化算作衍生；本站统计的正是这一衍生生态的数量。",
        "teaser_link": "读全文：名字与背景 →",
        "about_lead": "站名取自弗诺·文奇 1981 年的中篇小说《真名实姓》。这一页讲名字的来历，以及它和九十年代加密战争、TRACE 法案草案的关系。",
        "timeline": (("1981", "《真名实姓》· 弗诺·文奇"), ("1988", "《加密无政府主义宣言》"), ("1991", "齐默曼发布 PGP"),
                     ("1992", "密码朋克成立"), ("1993", "Clipper 芯片 ·《密码朋克宣言》"), ("1999", "伯恩斯坦诉合众国案"),
                     ("2001", "文集重印《真名实姓》"), ("2024", "文奇去世"), ("now", "TRACE 法案草案 · H.R. 11301")),
        "privacy": "页面、订阅和数据文件只有基座和数字，不出现任何衍生仓库名或账号。",
        "method_title": "方法说明",
        "method": (
            ("范围", "只统计直接衍生：仓库元数据里把某个基座写成 base_model 的仓库。衍生的衍生不算。"),
            ("频率", "每 8 小时抓一次 Hugging Face 公开 API。下载数是 Hugging Face 给出的估计值，统计口径由平台决定。"),
            ("消失", "一个衍生仓库从列表里消失时，会单独查一次：查不到记为“删除或转私有”，跳转到新名字记为“改名”，还在但不再指向这个基座记为“解除关联”，仍然指向这个基座则视为列表误差，不记录。"),
            ("隐私", "页面、订阅和网站上的数据文件只有基座和数字，不出现任何衍生仓库名或账号。仓库里的 data/ 保存 Hugging Face 公开的衍生仓库 id，只用来比对变化。"),
            ("名单", "观察名单按各机构 30 天下载量选出，欢迎通过 PR 补充。数据以 CC BY 4.0 许可发布。"),
        ),
        "f_data": "数据", "f_sub": "订阅", "f_proj": "项目",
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
        "changes": "Trends", "changes_empty": "Baseline recorded. No changes yet.", "changes_note": "One row per base model per update, with counts for each kind of change. Latest 50 rows, times in UTC.", "th_time": "Time",
        "events": "Events", "events_note": "Confirmed: at least two independent sources. Reported: covered by the press. Rumor: unconfirmed.", "source": "Source {i}",
        "nav": ("Bases", "Trends", "Events", "Method"),
        "top5": "top 5 bases by derivatives",
        "teaser": "The site is named after True Names, Vernor Vinge's 1981 novella, in which hackers know each other only by pseudonyms and whoever learns a warlock's true name can force him to do their bidding. In the crypto wars of the 1990s the cypherpunks advocated widespread use of strong cryptography, while the US government listed encryption on the munitions list and required approval to export it. Today the TRACE bill would require platforms to collect identity information before a user downloads or uploads a “covered model”, and counts fine-tuning, merging and quantization as modifications that make a model derived. This site counts exactly that derivative ecosystem.",
        "teaser_link": "Read the full background →",
        "about_lead": "The site is named after Vernor Vinge's 1981 novella True Names. This page covers where the name comes from, and how it connects to the crypto wars of the 1990s and the TRACE bill.",
        "timeline": (("1981", "True Names · Vernor Vinge"), ("1988", "Crypto Anarchist Manifesto"), ("1991", "Zimmermann releases PGP"),
                     ("1992", "cypherpunks founded"), ("1993", "Clipper chip · A Cypherpunk's Manifesto"), ("1999", "Bernstein v. United States"),
                     ("2001", "True Names anthology"), ("2024", "Vinge dies"), ("now", "TRACE bill · H.R. 11301")),
        "privacy": "The pages, the feed and the data files hold only base models and numbers, never a derivative repo name or account.",
        "method_title": "Method",
        "method": (
            ("Scope", "Only direct derivatives count: repos whose metadata names a base model as base_model. Derivatives of derivatives are not counted."),
            ("Cadence", "The public Hugging Face API is read every 8 hours. Download counts are Hugging Face estimates, counted the way the platform counts them."),
            ("Gone", "When a derivative repo drops out of the list, it is looked up once more. If it can't be found, it is recorded as “deleted or private”. If it redirects to a new name, “renamed”. If it still exists but no longer points to the base model, “unlinked”. If it still points to the base model, the gap is treated as a listing glitch and not recorded."),
            ("Privacy", "The pages, the feed and the data files on this site hold only base models and numbers, never a derivative repo name or account. The repository's data/ folder keeps the public derivative repo ids from Hugging Face, only to detect changes."),
            ("Watchlist", "The watchlist was picked by each organisation's 30-day downloads. Additions are welcome by PR. The data is published under CC BY 4.0."),
        ),
        "f_data": "Data", "f_sub": "Subscribe", "f_proj": "Project",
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
    org, _, name = repo.rpartition("/")
    label = f'<span class="org">{escape(org)}/</span><wbr>{escape(name)}' if org else escape(repo)
    return f'<a href="{HF}/{escape(repo)}">{label}</a>'


def _signed(n: int) -> str:
    return f"+{n:,}" if n > 0 else f"{n:,}"


# Dark is the default look; prefers-color-scheme: light swaps the tokens for a pale paper terminal.
CSS = """
:root{color-scheme:dark light;--sans:system-ui,-apple-system,"Segoe UI","PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Microsoft YaHei",sans-serif;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"DejaVu Sans Mono","Noto Sans Mono CJK SC",monospace;--lime:#c8ff3d;
--bg:#070a08;--fg:#d6f5c4;--hi:#eaffd9;--mute:#8fae82;--link:var(--lime);--nav:#070a08ee;--line:#1c2a1b;--line2:#22361f;--card:#0b0f0b;--hover:#121c11;
--cell:#0d1a0b;--cellfg:var(--lime);--cellline:#2c4a22;--strip:var(--lime);--stripfg:#0b1206;--btn:var(--lime);--btnfg:#070a08;
--tag:#1b3311;--tagfg:var(--lime);--dot:var(--lime);--num:var(--lime);--th:var(--lime);--up:#7dff7a;--down:#ff6b5b;--mid:#ffd34d}
@media(prefers-color-scheme:light){:root{--bg:#f3f6ee;--fg:#1a2e12;--hi:#0f1d09;--mute:#52654a;--link:#2a6b00;--nav:#f3f6eeee;--line:#dde5d3;--line2:#cfd9c4;--card:#fff;--hover:#f2f8ea;
--cell:#1a2e12;--cellline:#1a2e12;--strip:#1a2e12;--stripfg:var(--lime);--btn:#1a2e12;--btnfg:var(--lime);
--tag:#e5f7c4;--tagfg:#2a4a00;--dot:#4a8a00;--num:#1a2e12;--th:#2a6b00;--up:#1e7a1a;--down:#b8321f;--mid:#8a6d00}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.65 var(--sans);background:var(--bg);color:var(--fg);-webkit-text-size-adjust:100%}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
main{max-width:1240px;margin:0 auto;padding:28px 24px 40px}
h1{font-size:30px;line-height:1.2;margin:8px 0 12px;color:var(--hi)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.top{position:sticky;top:0;z-index:5}
.navi{display:flex;align-items:center;gap:22px;padding:0 24px;height:60px;background:var(--nav);border-bottom:1px solid var(--line2);backdrop-filter:blur(10px);font-family:var(--mono)}
.logo{display:flex;align-items:center;gap:10px;font-weight:800;font-size:17px;color:var(--hi);white-space:nowrap}
.mk{display:inline-flex;gap:2px}.mk i{font:700 13px/1 var(--mono);font-style:normal;width:20px;height:20px;display:grid;place-items:center;background:var(--lime);color:#070a08;border-radius:3px}
.navi nav{display:flex;gap:18px;flex:1;overflow-x:auto;scrollbar-width:none;font-size:14px}
.navi nav a{color:var(--fg);white-space:nowrap}
.act{display:flex;gap:14px;align-items:center;font-size:13px;white-space:nowrap}.act p{margin:0;color:var(--mute)}
.gh{font-weight:700;font-size:14px;background:var(--btn);color:var(--btnfg)!important;border-radius:6px;padding:5px 14px}
.strip{background:var(--strip);color:var(--stripfg);font-size:13px;padding:9px 24px;line-height:1.5}
.strip b{font-family:var(--mono)}.strip a{color:inherit;text-decoration:underline;white-space:nowrap}
.lead{max-width:62ch;font-size:16px;color:var(--mute);margin:0 0 14px}
.sec{display:flex;align-items:center;gap:18px;margin:56px 0 18px;scroll-margin-top:110px}
.sec::before,.sec::after{content:"";height:1px;background:var(--line2)}.sec::before{flex:0 0 18px}.sec::after{flex:1}
.cells-t{display:flex;flex-wrap:wrap;gap:4px 0;font:700 20px/1 var(--mono)}
.cells-t .w{display:inline-flex;gap:3px;white-space:nowrap}
.cells-t i{font-style:normal;min-width:1.32em;height:1.32em;padding:0 .1em;display:grid;place-items:center;background:var(--cell);color:var(--cellfg);border:1px solid var(--cellline)}
.cells-t i.sp{min-width:.7em;background:none;border:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:22px 24px}
.card h2{font-size:17px;margin:0 0 10px;color:var(--hi)}
.cap{font-size:13.5px;color:var(--mute);margin:0 0 12px}
.tw{overflow-x:auto;margin:0 -24px;padding:0 24px}
table{border-collapse:collapse;width:100%;font-size:14px}
th{font:600 12px var(--mono);color:var(--th);text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:6px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
tr:last-child td{border-bottom:0}tr:hover td{background:var(--hover)}
td.num,th.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}
td.repo{font:13px var(--mono);white-space:normal;word-break:break-all;min-width:16ch}
td.repo a{color:var(--hi)}td.repo .org{color:var(--mute)}
.tag{display:inline-block;background:var(--tag);color:var(--tagfg);border-radius:3px;padding:0 6px;font:600 11.5px/1.7 var(--sans);vertical-align:1px}
.up{color:var(--up)}.down{color:var(--down)}.mid{color:var(--mid)}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:14px 16px}
.kpi b{display:block;font:700 24px/1.2 var(--mono);font-variant-numeric:tabular-nums;color:var(--num)}.kpi>span{display:block;margin-top:4px;font-size:12.5px;line-height:1.4;color:var(--mute)}
.fine{font-size:12.5px;color:var(--mute);margin:10px 2px 0}
ol.events{list-style:none;padding:0;margin:0 0 0 6px;border-left:2px dashed var(--line2)}
ol.events li{position:relative;padding:0 0 20px 22px}
ol.events li::before{content:"";position:absolute;left:-7px;top:6px;width:12px;height:12px;border-radius:2px;background:var(--dot);border:2px solid var(--card)}
ol.events li>b{font:700 13px var(--mono)}ol.events .mute{color:var(--mute)}ol.events small{font-size:12.5px}
.mgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.mc{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:20px 22px}
.mc .n{font:700 12px var(--mono);background:var(--cell);color:var(--cellfg);border:1px solid var(--cellline);padding:2px 6px;border-radius:3px}
.mc h3{font:700 15px var(--mono);margin:12px 0 6px;color:var(--hi)}.mc p{margin:0;font-size:14.5px}
.prose{font-size:16px;line-height:1.85;padding:30px 36px}.prose>*{max-width:72ch}.prose p{margin:0 0 14px}.prose ul{padding-left:20px}.prose li{margin-bottom:6px}
.narrow{max-width:860px;margin-left:auto;margin-right:auto}
.foot{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:70px;padding-top:28px;border-top:1px solid var(--line2)}
.foot h3{font:700 12px var(--mono);text-transform:uppercase;letter-spacing:.08em;margin:0 0 8px;color:var(--mute)}
.foot a{display:block;color:var(--fg);font-size:14px;padding:2px 0}
.lic{grid-column:1/-1;font-size:12.5px;color:var(--mute);margin:8px 0 0}
.hero{position:relative;display:grid;grid-template-columns:1.15fr .85fr;gap:40px;align-items:end;padding:150px 56px 48px;border-radius:4px;overflow:hidden;min-height:480px;margin-bottom:22px;
background:radial-gradient(120% 120% at 80% 0%,#0f2a1a 0%,#070a08 60%);border:1px solid #1e2b1e;color:var(--fg);
--fg:#d6f5c4;--hi:#eaffd9;--mute:#a9c79a;--link:var(--lime);--cell:#0d1a0b;--cellfg:var(--lime);--cellline:#2c4a22;--up:#7dff7a;--down:#ff6b5b}
.meshwrap{position:absolute;inset:0 14% auto 30%;height:112%;pointer-events:none;-webkit-mask-image:linear-gradient(#000 62%,transparent 96%);mask-image:linear-gradient(#000 62%,transparent 96%)}
.mesh{width:100%;height:100%}.mesh path{fill:none;vector-effect:non-scaling-stroke}
.mesh .mf{stroke:var(--lime);stroke-width:.9;opacity:.32}.mesh .mb{stroke:var(--lime);stroke-width:.6;opacity:.14}.mesh .mn{stroke:#7dffb0;stroke-width:.8;opacity:.35}.mesh .md{fill:#7dffb0;opacity:.9}
.hl,.hr{position:relative}
.hero h1{margin:0 0 18px;line-height:1}
.big{display:block;font:800 clamp(46px,7.4vw,100px)/.95 var(--sans);letter-spacing:-.035em;color:var(--hi);margin-bottom:16px;text-shadow:0 0 24px #c8ff3d33}
.hsub{font-size:clamp(15px,1.9vw,24px)}
.hero .lead{font-size:16.5px}
.day{margin-top:22px}.day b{display:block;font:700 14px var(--mono);color:var(--hi);margin-bottom:8px}
.dcells{display:grid;grid-template-columns:repeat(50,1fr);gap:2px;max-width:520px}
.dcells i{aspect-ratio:1;background:#1a2a17;border-radius:1px}.dcells i.on{background:var(--lime);box-shadow:0 0 8px var(--lime)}
.term{background:#020402;color:#cfeebe;border:1px solid #22361f;border-radius:10px;padding:0 0 12px;font:13.5px/1.55 var(--mono);box-shadow:0 20px 50px -20px #0009;max-width:440px;margin-left:auto}
.term .bar{display:flex;gap:6px;align-items:center;padding:10px 14px;border-bottom:1px solid #22361f;margin-bottom:10px}
.term .bar i{width:10px;height:10px;border-radius:50%;background:#22361f}.term .bar span{margin-left:8px;opacity:.6;font-size:12px}
.term pre{margin:2px 16px;font:inherit;white-space:pre-wrap}.term .dim{opacity:.6;margin-top:10px}.term .pr{color:var(--lime)}
.cur{display:inline-block;width:.6em;height:1.1em;background:var(--lime);vertical-align:-2px;animation:blink 1.1s steps(1) infinite}@keyframes blink{50%{opacity:0}}
@media(prefers-reduced-motion:reduce){.cur{animation:none}}
.kv{margin:4px 16px}.kv div{display:flex;justify-content:space-between;gap:16px;border-bottom:1px dashed #22361f;padding:2px 0}
.kv.tl .v{white-space:normal;text-align:right}.kv .k{flex:none;max-width:60%;opacity:.75;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.kv .v{font-variant-numeric:tabular-nums;color:var(--lime);white-space:nowrap}
.teaser{font-size:16px;line-height:1.85}.teaser p{max-width:80ch;margin:0 0 10px}.teaser p:last-child{margin:0}
@media(max-width:860px){
.navi{gap:12px;padding:10px 14px 0;height:auto;flex-wrap:wrap}.navi nav{order:3;flex-basis:100%;padding:4px 0 10px;gap:16px}
.act{margin-left:auto}.gh{display:none}
.strip{padding:8px 14px;font-size:12.5px}
main{padding:16px 12px 32px}
.kpis{grid-template-columns:repeat(2,1fr)}.kpi b{font-size:20px}
.sec{margin:40px 0 14px;gap:12px}.cells-t{font-size:15px}
.card{padding:16px 14px}.tw{margin:0 -14px;padding:0 14px}
td.repo{position:sticky;left:0;z-index:1;background:var(--card);min-width:19ch;max-width:21ch;word-break:normal;overflow-wrap:anywhere;box-shadow:1px 0 0 var(--line)}
.mgrid{grid-template-columns:1fr}
.prose{padding:20px 18px;font-size:15.5px}
.foot{grid-template-columns:1fr 1fr}
.hero{grid-template-columns:1fr;padding:44px 22px 24px;min-height:0;gap:26px}
.meshwrap{inset:-10px -28% auto 38%;height:330px;opacity:.5}
.term{margin-left:0;max-width:none}.term .dim,.term .dim+.kv{display:none}
.dcells{grid-template-columns:repeat(25,1fr)}}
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
var today=Math.floor(t/D)*D,d=0,left,text;
if(today<s){{text={_js_text(t["not_started"])};}}else{{
d=Math.min(Math.round((today-s)/D)+1,total);left=Math.max(Math.round((n-today)/D),0);
text=left?({_js_text(t["running"])}):({_js_text(t["ended"])});}}
document.querySelectorAll('.daytext').forEach(function(x){{x.textContent=text}});
var b=document.getElementById('days');if(b)[].forEach.call(b.children,function(c,i){{c.className=i<d?'on':''}});}})();
"""


def _countdown_text(watch, today, t: dict) -> str:
    d, left, total = day_of(watch, today)
    if d == 0:
        return t["not_started"].format(n=(watch.start - today).days)
    if left == 0:
        return t["ended"].format(total=total)
    return t["running"].format(d=d, total=total, left=left)


def _countdown(watch, today, t: dict) -> str:
    return f'<b id="day" class="daytext" data-start="{watch.start}" data-end="{watch.end}">{_countdown_text(watch, today, t)}</b>'


def _cells(text: str, cls: str = "cells-t") -> str:
    """text drawn one character per cell, hidden from screen readers (pair it with the plain text)."""
    words = ['<span class="w">' + "".join(f"<i>{escape(c)}</i>" for c in w) + "</span>" for w in text.split(" ")]
    return f'<span class="{cls}" aria-hidden="true">{"<i class=\"sp\"></i>".join(words)}</span>'


def _sec(title: str, anchor: str = "") -> str:
    """A section title drawn as cells; the plain text stays for screen readers and search."""
    a = f' id="{anchor}"' if anchor else ""
    return f'<h2 class="sec"{a}><span class="sr">{escape(title)}</span>{_cells(title)}</h2>'


def _mesh() -> str:
    """A generated wireframe bust (a surface of revolution with a face bump) plus a scatter of linked nodes."""
    rnd = random.Random(7)

    def radius(y):
        if y < 0.68:  # head, narrower at the chin
            t = (y - 0.33) / 0.35
            r = 0.24 * math.sqrt(max(0, 1 - t * t)) * (1 - 0.22 * max(0, t))
            if y > 0.5:
                r = max(r, 0.15 * min(1, (y - 0.5) / 0.12) ** 0.5)
            return r, r * 1.12
        if y < 0.84:  # neck
            return 0.15, 0.16
        t = min(1, (y - 0.84) / 0.34)  # shoulders
        return 0.15 + 0.6 * math.sin(t * math.pi / 2) ** 0.6, 0.16 + 0.17 * t

    ry, rx = math.radians(-42), math.radians(12)

    def point(y, a):
        r1, r2 = radius(y)
        bump = (0.1 * math.exp(-((y - 0.42) ** 2) / 0.002) + 0.025 * (0.2 < y < 0.6)) * math.exp(-(a ** 2) / 0.05)
        x, z = r1 * math.sin(a), (r2 + bump) * math.cos(a)
        x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
        return 300 + x * 330, 30 + (y * math.cos(rx) - z * math.sin(rx)) * 330, y * math.sin(rx) + z * math.cos(rx)

    paths = {True: [], False: []}  # front-facing?, polyline runs

    def trace(pts):
        run, front = [], None
        for p0, p1 in zip(pts, pts[1:]):
            f = p0[2] + p1[2] > 0
            if f != front and run:
                paths[front].append(run)
                run = []
            run = run or [p0]
            run.append(p1)
            front = f
        if run:
            paths[front].append(run)

    ys = [i * 0.05 for i in range(33)]
    for y in ys:
        trace([point(y, 2 * math.pi * k / 32) for k in range(33)])
    for k in range(0, 32, 2):
        trace([point(y, 2 * math.pi * k / 32) for y in ys])
    nodes = [point(rnd.uniform(0.05, 1.6), rnd.uniform(0, 2 * math.pi)) for _ in range(70)]
    net = []
    for i, p in enumerate(nodes):
        near = sorted(range(len(nodes)), key=lambda j: (nodes[j][0] - p[0]) ** 2 + (nodes[j][1] - p[1]) ** 2)[1:4]
        net += [[p, nodes[j]] for j in near if j > i]

    def d(runs):
        return "".join(f"M{r[0][0]:.0f} {r[0][1]:.0f}L" + " ".join(f"{x:.0f} {y:.0f}" for x, y, _ in r[1:]) for r in runs)

    dots = "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{2 if z > 0 else 1.3}"/>' for x, y, z in nodes)
    return ('<svg class="mesh" viewBox="0 0 600 600" preserveAspectRatio="xMidYMin meet" aria-hidden="true">'
            f'<path class="mb" d="{d(paths[False])}"/><path class="mf" d="{d(paths[True])}"/><path class="mn" d="{d(net)}"/><g class="md">{dots}</g></svg>')


MESH = _mesh()


def _page(cfg: Config, run, lang: str, page: str, title: str, today: dt.date, body: str) -> str:
    """The shared shell: head, nav, strip with the countdown, body, three-column footer, countdown script."""
    t, w = T[lang], cfg.watch
    site_title = _tr(w, "title", lang)
    alts = "".join(f'<link rel="alternate" hreflang="{o["hreflang"]}" href="{SITE}{o["dir"]}{"" if page == "index.html" else page}">' for o in T.values())
    alts += f'<link rel="alternate" hreflang="x-default" href="{SITE}{"" if page == "index.html" else page}">'
    nav = "".join(f'<a href="index.html#{a}">{n}</a>' for a, n in zip(("bases", "changes", "events", "method"), t["nav"], strict=True))
    return f"""<!DOCTYPE html>
<html lang="{t["hreflang"]}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><link rel="alternate" type="application/atom+xml" href="{_up(lang)}feed.xml" title="{escape(site_title)}">
{alts}
<style>{CSS}</style></head><body>
<header class="top"><div class="navi"><a class="logo" href="index.html"><span class="mk" aria-hidden="true"><i>T</i><i>N</i></span>{escape(site_title.split(" · ")[0])}</a>
<nav>{nav}<a href="about.html">{t["about"]}</a></nav>
<div class="act">{_switch(lang, page)}<a class="gh" href="{REPO}">GitHub</a></div></div>
<div class="strip">{_countdown(w, today, t)} {t["privacy"]} <a href="index.html#method">{t["method_title"]} →</a></div></header>
<main>
{body}
{_footer(run, lang)}
</main><script>{_js(t)}</script></body></html>
"""


def _switch(lang: str, page: str) -> str:
    """中文 / English, the current language as plain text, the others linking to this page in that language."""
    links = [o["name"] if code == lang else f'<a href="{_up(lang)}{o["dir"]}{page}" hreflang="{o["hreflang"]}" lang="{o["hreflang"]}">{o["name"]}</a>'
             for code, o in T.items()]
    return f'<p class="mute">{" / ".join(links)}</p>'


def render_index(cfg: Config, data: dict, today: dt.date, lang: str) -> str:
    t, w = T[lang], cfg.watch
    title = _tr(w, "title", lang)
    bases, run, changes = data["bases"], data["run"], data["changes"]
    parts = [_hero(_title_h1(title), t["intro"].format(start=w.start, end=w.end), _daybar(w, today, t), _term(bases, run, changes, t) if run else "")]
    if not run:
        parts.append(t["waiting"])
    else:
        parts.append(_kpis(bases, run, changes, t))
    parts.append(f'{_sec(t["about"])}<div class="card teaser"><p>{t["teaser"]}</p><p><a href="about.html">{t["teaser_link"]}</a></p></div>')
    if run:
        parts.append(_board(bases, week_delta(data["history"]), t))
        parts.append(_changes(changes, t))
    parts.append(_events(cfg, lang))
    parts.append(_method(t))
    return _page(cfg, run, lang, "index.html", title, today, "\n".join(parts))


def _hero(h1: str, lead: str, extra: str, side: str) -> str:
    """A big heading, a lead paragraph and a side box over the mesh bust."""
    return (f'<section class="hero"><div class="meshwrap">{MESH}</div>'
            f'<div class="hl"><h1>{h1}</h1><p class="lead">{lead}</p>{extra}</div>'
            f'<div class="hr">{side}</div></section>')


def _title_h1(title: str) -> str:
    """'True Names · 开源模型 100 天观察': the name big, the subtitle as cells."""
    big, _, sub = title.partition(" · ")
    sub_html = f'{_cells(sub, "cells-t hsub")}<span class="sr"> · {escape(sub)}</span>' if sub else ""
    return f'<span class="big">{escape(big)}</span>{sub_html}'


def _daybar(watch, today: dt.date, t: dict) -> str:
    d, _, total = day_of(watch, today)
    cells = "".join('<i class="on"></i>' if i < d else "<i></i>" for i in range(total))
    return f'<div class="day"><b class="daytext">{_countdown_text(watch, today, t)}</b><div class="dcells" id="days" aria-hidden="true">{cells}</div></div>'


def _updown(cs) -> str:
    up = sum(c["kind"] == "appeared" for c in cs)
    down = sum(c["kind"] in GONE for c in cs)
    return f'<span class="up">+{up:,}</span> / <span class="down">-{down:,}</span>'


def _term(bases, run, changes, t) -> str:
    """`truenames status`: the latest run's numbers and the five bases with the most derivatives."""
    by_total = sorted(((sum(b["counts"].values()), b["id"]) for b in bases), key=lambda x: -x[0])
    last = [c for c in changes if c["ts"] == run["ts"]]
    kv = (("bases", _n(len(bases))), ("derivatives", _n(sum(n for n, _ in by_total))), ("uploaders", _n(run["uploaders"])),
          ("changes", _updown(last)), ("requests", f'{_n(run["requests"])} · {run["seconds"]}s'))
    return _term_box("truenames status", f'<pre><span class="pr">$</span> truenames status --run {escape(run["ts"][:16])}Z</pre><div class="kv">{_rows(kv)}</div>'
                     f'<pre class="dim"># {t["top5"]}</pre><div class="kv">{_rows((escape(i), _n(n)) for n, i in by_total[:5])}</div>')


def _rows(pairs) -> str:
    return "".join(f'<div><span class="k">{k}</span><span class="v">{v}</span></div>' for k, v in pairs)


def _term_box(name: str, inner: str) -> str:
    return (f'<div class="term"><div class="bar"><i></i><i></i><i></i><span>{name}</span></div>{inner}'
            f'<pre><span class="pr">$</span> <span class="cur"></span></pre></div>')


def _kpis(bases, run, changes, t) -> str:
    last = [c for c in changes if c["ts"] == run["ts"]]
    cutoff = _ts(run["ts"]) - dt.timedelta(days=7)
    week = [c for c in changes if _ts(c["ts"]) > cutoff]

    total = sum(sum(b["counts"].values()) for b in bases)
    dl = sum(sum(b["derivative_downloads"].values()) for b in bases)
    values = (_n(len(bases)), _n(total), _n(dl), _updown(last), _updown(week), _n(run["uploaders"]))
    items = "".join(f'<div class="kpi"><b>{v}</b><span>{escape(k)}</span></div>' for k, v in zip(t["kpis"], values, strict=True))
    return (f'<div class="kpis">{items}</div>'
            f'<p class="fine">{t["kpi_note"].format(ts=escape(run["ts"]))}</p>')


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
    return (f'{_sec(t["board"], "bases")}<div class="card"><p class="cap">{t["board_note"]}</p>'
            f'<div class="tw"><table><tr><th>{t["th_base"]}</th><th>{t["th_origin"]}</th><th class="num">{t["th_dl"]}</th>{rel_th}<th class="num">{t["th_total"]}</th><th class="num">{t["th_week"]}</th></tr>'
            f'{"".join(rows)}</table></div></div>')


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
        return f'{_sec(t["changes"], "changes")}<div class="card"><p class="cap">{t["changes_empty"]}</p></div>'
    rows = "".join(
        f'<tr><td>{escape(ts[:16].replace("T", " "))}</td><td class="repo">{_hf(base)}</td>'
        + "".join(f'<td class="num {KIND_CLASS[k]}">{_n(kinds[k]) if k in kinds else ""}</td>' for k in t["kind"])
        + "</tr>"
        for (ts, base), kinds in recent)
    kind_th = "".join(f'<th class="num">{v}</th>' for v in t["kind"].values())
    return (f'{_sec(t["changes"], "changes")}<div class="card"><p class="cap">{t["changes_note"]}</p>'
            f'<div class="tw"><table><tr><th>{t["th_time"]}</th><th>{t["th_base"]}</th>{kind_th}</tr>{rows}</table></div></div>')


def _events(cfg: Config, lang: str) -> str:
    t = T[lang]
    items = []
    for e in sorted(cfg.events, key=lambda e: e.date, reverse=True):
        src = " · ".join(f'<a href="{escape(s)}">{t["source"].format(i=i)}</a>' for i, s in enumerate(e.sources, 1))
        items.append(f'<li><b>{e.date}</b> <span class="tag">{t["status"][e.status]}</span> {escape(_tr(e, "title", lang))}<br>'
                     f'<span class="mute">{escape(_tr(e, "summary", lang))}</span><br><small>{src}</small></li>')
    return (f'{_sec(t["events"], "events")}<div class="card"><p class="cap">{t["events_note"]}</p>'
            f'<ol class="events">{"".join(items)}</ol></div>')


def _method(t) -> str:
    cards = "".join(f'<div class="mc"><span class="n">{i:02}</span><h3>{label}</h3><p>{text}</p></div>'
                    for i, (label, text) in enumerate(t["method"], 1))
    return f'{_sec(t["method_title"], "method")}<div class="mgrid">{cards}</div>'


def _footer(run, lang: str) -> str:
    t, up = T[lang], _up(lang)
    cols = (
        (t["f_data"], [f'<a href="{up}{p}">{p.split("/")[-1]}</a>' for p, _ in DATA_FILES] if run else []),
        (t["f_sub"], [f'<a href="{up}feed.xml">feed.xml</a>', f'<a href="{up}llms.txt">llms.txt</a>']),
        (t["f_proj"], [f'<a href="about.html">{t["about"]}</a>', f'<a href="{REPO}">GitHub</a>', f'<a href="{REPO}/blob/main/CONTRIBUTING.md">{t["contributing"]}</a>']),
    )
    return ('<footer class="foot">' + "".join(f'<div><h3>{h}</h3>{"".join(links)}</div>' for h, links in cols if links)
            + f'<p class="lic">{t["license"]}</p></footer>')


def _prose(body: str) -> str:
    """content/about*.html cards: each <h2> becomes a cell section title above its card."""
    return re.sub(r'<div class="card"><h2>(.*?)</h2>', lambda m: f'{_sec(unescape(m[1]))}\n<div class="card prose">', body)


def render_about(cfg: Config, run, lang: str, today: dt.date) -> str:
    t = T[lang]
    title = _tr(cfg.watch, "title", lang)
    src = CONTENT / t["about_src"]
    body = re.sub(r"<!--.*?-->\s*", "", src.read_text(), flags=re.S) if src.is_file() else t["about_missing"]
    timeline = _term_box("timeline", '<pre><span class="pr">$</span> truenames timeline</pre>'
                         f'<div class="kv tl">{_rows((y, escape(e)) for y, e in t["timeline"])}</div>')
    hero = _hero(f'<span class="big">{t["about"]}</span>{_cells("Vernor Vinge 1981", "cells-t hsub")}', t["about_lead"],
                 f'<p class="lead"><a href="index.html">← {t["back"].format(title=escape(title))}</a></p>', timeline)
    return _page(cfg, run, lang, "about.html", f"{t['about']} · {title}", today, hero + f'\n<div class="narrow">{_prose(body)}</div>')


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
        (out / t["dir"] / "about.html").write_text(render_about(cfg, data["run"], lang, now.date()))
    (out / "feed.xml").write_text(render_feed(cfg, data, now))
    (out / "llms.txt").write_text(render_llms(cfg))
    (out / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    (out / ".nojekyll").write_text("")
