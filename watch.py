#!/usr/bin/env python3
"""True Names CLI: snapshot | build | check | suggest."""

import argparse
import os
import sys
from pathlib import Path

from truenames.config import ConfigError, load_config
from truenames.hf import FetchError, Hub

ROOT = Path(__file__).resolve().parent

# Seed table for `suggest`: organisation -> ISO country of origin.
ORGS = {
    "Qwen": "CN", "deepseek-ai": "CN", "zai-org": "CN", "MiniMaxAI": "CN", "moonshotai": "CN",
    "tencent": "CN", "baidu": "CN", "XiaomiMiMo": "CN", "stepfun-ai": "CN",
    "meta-llama": "US", "google": "US", "openai": "US", "microsoft": "US", "nvidia": "US",
    "ibm-granite": "US", "allenai": "US", "mistralai": "FR", "LGAI-EXAONE": "KR",
}
PIPELINES = {"text-generation", "image-text-to-text"}


def hub() -> Hub:
    return Hub(token=os.environ.get("HF_TOKEN") or None)


def cmd_snapshot(args):
    from truenames.snapshot import run

    h = hub()
    try:
        s = run(load_config(ROOT), ROOT / "data", h)
    except FetchError as e:
        sys.exit(f"snapshot failed, nothing written: {e}")
    if h.unrelated:
        print(f"skipped {h.unrelated} listed repos with no relation tag for their base", file=sys.stderr)
    print(f"{s['bases']} bases, {s['derivatives']} derivatives, {s['changes']} changes, {s['requests']} requests, {s['seconds']} s")


def cmd_build(args):
    from truenames.site import build

    build(load_config(ROOT), ROOT / "data", Path(args.out))
    print(f"built {args.out}")


def cmd_check(args):
    cfg = load_config(ROOT)
    print(f"ok: {len(cfg.models)} models, {len(cfg.events)} events")


def cmd_suggest(args):
    h = hub()
    print("# Seeded by `python watch.py suggest`: top models per org by 30-day downloads.")
    for org, origin in ORGS.items():
        top = h.top_models(org, PIPELINES, args.n)
        if not top:
            print(f"# {org}: no matching models, dropped", flush=True)
            continue
        for mid, downloads in top:
            print(f'\n[[model]]\nid = "{mid}"\norigin = "{origin}"  # {downloads:,} downloads / 30d', flush=True)


def main():
    p = argparse.ArgumentParser(prog="watch.py", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("snapshot", help="fetch from Hugging Face and update data/").set_defaults(fn=cmd_snapshot)
    b = sub.add_parser("build", help="render site/ from config and data/ (no network)")
    b.add_argument("--out", default=str(ROOT / "site"))
    b.set_defaults(fn=cmd_build)
    sub.add_parser("check", help="validate config/").set_defaults(fn=cmd_check)
    s = sub.add_parser("suggest", help="print [[model]] entries for the seed org table")
    s.add_argument("-n", type=int, default=2)
    s.set_defaults(fn=cmd_suggest)
    args = p.parse_args()
    try:
        args.fn(args)
    except ConfigError as e:
        sys.exit(f"config error:\n{e}")


if __name__ == "__main__":
    main()
