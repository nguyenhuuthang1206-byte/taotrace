"""`taotrace explain`: decode an error reference copied from btcli / SDK / explorer output, fully offline.

Accepted forms:
    Module { index: 7, error: [29, 0, 0, 0] }      (Rust debug, from node logs)
    {'Module': {'index': 7, 'error': '0x1d000000'}} (Python dict from the SDK)
    7:0x1d000000   7:29   7/29
    SubtensorModule.SettingWeightsTooFast   SettingWeightsTooFast
Uses the bundled snapshot of the runtime error table (taotrace/data/errors.json)."""
from __future__ import annotations

import json
import os
import re

from .hints import hint_for

DATA = os.path.join(os.path.dirname(__file__), "data", "errors.json")
_snapshot: dict | None = None


def snapshot() -> dict:
    global _snapshot
    if _snapshot is None:
        with open(DATA, encoding="utf-8") as f:
            _snapshot = json.load(f)
    return _snapshot


def _num(tok: str) -> int:
    tok = tok.strip().strip("'\"")
    if tok.lower().startswith("0x"):
        return int(tok[2:4] or "0", 16)  # first byte of the 4-byte error field is the variant index
    return int(tok)


def parse_error_ref(ref: str) -> tuple[int, int] | str:
    """(pallet_index, error_index) for numeric forms, or the error name for named forms."""
    s = ref.strip()
    m = re.search(r"index\W+(\d+)\W+error\W+(\[\s*\d+|0x[0-9a-fA-F]+|\d+)", s)
    if m:
        return int(m.group(1)), _num(m.group(2).lstrip("[ "))
    m = re.fullmatch(r"(\d+)\s*[:/,]\s*(0x[0-9a-fA-F]+|\d+)", s)
    if m:
        return int(m.group(1)), _num(m.group(2))
    m = re.fullmatch(r"(?:[A-Za-z]+\.)?([A-Z][A-Za-z0-9]+)", s)
    if m:
        return m.group(1)
    raise ValueError("cannot read an error from that text; try '7:0x1d000000', "
                     "'Module { index: 7, error: [29, 0, 0, 0] }' or an error name")


def explain(ref: str) -> dict:
    snap = snapshot()
    parsed = parse_error_ref(ref)
    hit = None
    for pallet, p in snap["pallets"].items():
        for e in p["errors"]:
            if (isinstance(parsed, tuple) and parsed == (p["index"], e["index"])) or e["name"] == parsed:
                hit = (pallet, p["index"], e)
                break
        if hit:
            break
    base = {"input": ref, "spec_version": snap.get("spec_version"), "found": hit is not None}
    if not hit:
        if isinstance(parsed, str):  # a name we do not have in the snapshot may still have a hint
            h = hint_for(parsed)
            if h["known"]:
                return {**base, "found": True, "pallet": None, "pallet_index": None, "error": parsed,
                        "error_index": None, "docs": "", "why": h["why"], "fix": h["fix"]}
        return base
    pallet, p_idx, e = hit
    h = hint_for(e["name"])
    return {**base, "pallet": pallet, "pallet_index": p_idx, "error": e["name"], "error_index": e["index"],
            "docs": e.get("docs", ""), "why": h["why"] if h["known"] else (e.get("docs") or h["why"]),
            "fix": h["fix"]}
