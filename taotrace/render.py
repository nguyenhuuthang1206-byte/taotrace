"""Render a `taotrace --json why` report as a Markdown table (used for the GitHub Action step summary).

    python -m taotrace.render taotrace.json >> "$GITHUB_STEP_SUMMARY"
"""
from __future__ import annotations

import json
import sys

MARK = {"ok": "✅", "info": "ℹ️", "warn": "⚠️", "fail": "❌"}


def _cell(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def markdown(r: dict) -> str:
    who = f"UID {r.get('uid')}" if r.get("uid") is not None else _cell(r.get("hotkey"))
    lines = [f"### TaoTrace · subnet {r.get('netuid')} · {who} · block {r.get('block')}", "",
             "| | check | finding | fix |", "|---|---|---|---|"]
    for f in r.get("findings", []):
        lines.append(f"| {MARK.get(f.get('level'), '')} | {_cell(f.get('check'))} | {_cell(f.get('message'))} "
                     f"| {_cell(f.get('fix'))} |")
    lines += ["", f"**result: {r.get('worst', 'unknown')}**", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        with open(argv[0], encoding="utf-8") as f:
            r = json.load(f)
    except (IndexError, OSError, ValueError) as e:
        print(f"taotrace render: no report ({e})")
        return 1
    print(markdown(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
