"""`taotrace decode` / `taotrace scan`: find failed extrinsics in blocks and explain them.

A failed call shows up as a System.ExtrinsicFailed event whose dispatch_error is either a named variant
(BadOrigin, Token, Arithmetic...) or Module {index, error}, where `index` is the pallet and the first byte of
`error` is the error's position in that pallet's error enum. We map that to the runtime metadata, then add a
plain-language explanation and fix from hints.py."""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Iterable

from .chain import Chain
from .hints import hint_for

SIGNED_KEYS = ("address", "signature")


@dataclass
class Failure:
    block: int
    extrinsic_index: int
    call: str
    signer: str | None
    pallet: str | None
    error: str
    docs: str = ""
    explanation: str = ""
    fix: str = ""
    args: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _event_parts(ev: dict) -> tuple[str | None, str | None, Any, Any]:
    """(module, event, attributes, extrinsic_idx) for the event shapes async-substrate-interface returns."""
    inner = ev.get("event") if isinstance(ev.get("event"), dict) else ev
    mod = inner.get("module_id") or ev.get("module_id")
    name = inner.get("event_id") or ev.get("event_id")
    attrs = inner.get("attributes", ev.get("attributes"))
    idx = ev.get("extrinsic_idx")
    if idx is None:
        ph = ev.get("phase")
        if isinstance(ph, dict):
            idx = ph.get("ApplyExtrinsic")
    return mod, name, attrs, idx


def _dispatch_error(attrs: Any) -> Any:
    if isinstance(attrs, dict):
        return attrs.get("dispatch_error", attrs)
    if isinstance(attrs, (list, tuple)) and attrs:
        first = attrs[0]
        return first.get("value", first) if isinstance(first, dict) and "value" in first else first
    return attrs


def _error_byte(raw: Any) -> int | None:
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.startswith("0x") and len(raw) >= 4:
        return int(raw[2:4], 16)
    if isinstance(raw, (bytes, bytearray, list, tuple)) and len(raw):
        return int(raw[0])
    return None


def resolve_error(err: Any, table: dict) -> tuple[str | None, str, str]:
    """(pallet, error name, docs) for a dispatch_error value."""
    if isinstance(err, dict) and "Module" in err:
        m = err["Module"]
        if isinstance(m, (list, tuple)):  # older shape: (index, error)
            p_idx, e_raw = m[0], m[1]
        else:
            p_idx, e_raw = m.get("index"), m.get("error")
        e_idx = _error_byte(e_raw)
        entry = table.get(int(p_idx)) if p_idx is not None else None
        if entry is None:
            return None, f"Module(index={p_idx}, error={e_raw})", ""
        row = entry["errors"].get(str(e_idx))
        if row is None:
            return entry["pallet"], f"UnknownError#{e_idx}", ""
        return entry["pallet"], row["name"], row.get("docs", "")
    if isinstance(err, dict) and err:
        k = next(iter(err))
        v = err[k]
        return None, f"{k}.{v}" if isinstance(v, str) else k, ""
    return None, str(err), ""


def _call_name(ext: dict) -> tuple[str, dict]:
    call = ext.get("call") or {}
    mod, fn = call.get("call_module"), call.get("call_function")
    args = {}
    for a in call.get("call_args") or []:
        if isinstance(a, dict) and "name" in a:
            v = a.get("value")
            if isinstance(v, (list, tuple)) and len(v) > 16:
                v = f"<{len(v)} items>"
            args[a["name"]] = v
    return (f"{mod}.{fn}" if mod else "unknown"), args


def failures_in_block(chain: Chain, number: int, table: dict) -> list[Failure]:
    exts, events = chain.block_with_events(number)
    return failures_from(number, exts, events, table)


def failures_from(number: int, exts: list[dict], events: Iterable[dict], table: dict) -> list[Failure]:
    out = []
    for ev in events:
        mod, name, attrs, idx = _event_parts(ev)
        if mod != "System" or name != "ExtrinsicFailed" or idx is None:
            continue
        ext = exts[idx] if idx < len(exts) else {}
        call, args = _call_name(ext)
        signer = ext.get("address")
        if isinstance(signer, dict):
            signer = signer.get("Id") or next(iter(signer.values()), None)
        pallet, err, docs = resolve_error(_dispatch_error(attrs), table)
        h = hint_for(err, call)
        out.append(Failure(block=number, extrinsic_index=idx, call=call, signer=signer, pallet=pallet, error=err,
                           docs=docs, explanation=h["why"], fix=h["fix"], args=args))
    return out


def scan(chain: Chain, start: int, end: int, table: dict, signer: str | None = None,
         netuid: int | None = None, progress=None) -> list[Failure]:
    found = []
    for b in range(start, end + 1):
        for f in failures_in_block(chain, b, table):
            if signer and f.signer != signer and f.args.get("hotkey") != signer:
                continue
            if netuid is not None and f.args.get("netuid") not in (None, netuid):
                continue
            found.append(f)
        if progress:
            progress(b, start, end, len(found))
    return found
