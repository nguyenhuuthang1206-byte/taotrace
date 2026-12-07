"""Command line: taotrace why | decode | scan | errors.

Exit codes (stable, for CI): 0 = ok/info, 1 = warning, 2 = failure found, 3 = could not reach the chain or bad input."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .chain import Chain, ChainError
from .decode import failures_in_block, scan
from .diagnose import diagnose
from .hints import HINTS, hint_for
from .explain import explain, parse_error_ref
from .ss58 import check_ss58

EXIT = {"ok": 0, "info": 0, "warn": 1, "fail": 2}
MARK = {"ok": "OK  ", "info": "INFO", "warn": "WARN", "fail": "FAIL"}


def _p(*a):
    print(*a, flush=True)


def _color(level: str, text: str, on: bool) -> str:
    if not on:
        return text
    c = {"ok": "32", "info": "36", "warn": "33", "fail": "31"}.get(level, "0")
    return f"\033[{c}m{text}\033[0m"


def cmd_why(a, chain: Chain) -> int:
    rep = diagnose(chain, a.netuid, hotkey=a.hotkey, uid=a.uid, block=a.block)
    if a.json:
        _p(json.dumps(rep.to_dict(), indent=2, default=str))
        return EXIT[rep.worst]
    who = f"UID {rep.uid}" if rep.uid is not None else (rep.hotkey or "?")
    _p(f"taotrace why · subnet {rep.netuid} · {who} · block {rep.block}")
    for f in rep.findings:
        _p(f"  {_color(f.level, MARK[f.level], a.color)}  {f.message}")
        if f.fix and f.level in ("warn", "fail"):
            _p(f"        fix: {f.fix}")
    _p(f"result: {rep.worst}")
    return EXIT[rep.worst]


def _print_failures(fails, a):
    if a.json:
        _p(json.dumps([f.to_dict() for f in fails], indent=2, default=str))
        return
    if not fails:
        _p("  no failed extrinsics")
    for f in fails:
        _p(f"  #{f.block}-{f.extrinsic_index}  {f.call}  ->  {_color('fail', f.error, a.color)}"
           + (f"  ({f.pallet})" if f.pallet else ""))
        if f.signer:
            _p(f"        signer: {f.signer}")
        if f.docs:
            _p(f"        chain docs: {f.docs}")
        _p(f"        why: {f.explanation}")
        _p(f"        fix: {f.fix}")


def cmd_decode(a, chain: Chain) -> int:
    table = chain.error_table()
    fails = failures_in_block(chain, a.block, table)
    if not a.json:
        _p(f"taotrace decode · block {a.block}")
    _print_failures(fails, a)
    return 2 if fails else 0


def cmd_scan(a, chain: Chain) -> int:
    table = chain.error_table()
    end = a.to if a.to is not None else chain.head()
    start = end - a.last + 1 if a.start is None else a.start
    if end - start > 2000:
        _p("refusing to scan more than 2000 blocks against a public node; narrow --last/--from")
        return 3

    def progress(b, s, e, n):
        if not a.json and sys.stderr.isatty():
            sys.stderr.write(f"\r  block {b} ({b - s + 1}/{e - s + 1}) · {n} failures")
            sys.stderr.flush()

    fails = scan(chain, start, end, table, signer=a.signer, netuid=a.netuid, progress=progress)
    if a.pallet:
        fails = [f for f in fails if (f.pallet or '').lower() == a.pallet.lower()]
    if not a.json:
        if sys.stderr.isatty():
            sys.stderr.write("\n")
        _p(f"taotrace scan · blocks {start}..{end}" + (f" · signer {a.signer}" if a.signer else ""))
    _print_failures(fails, a)
    return 2 if fails else 0


def cmd_explain(a) -> int:
    ref = " ".join(a.ref)
    try:
        r = explain(ref)
    except ValueError as e:
        _p(f"error: {e}")
        return 3
    if a.json:
        _p(json.dumps(r, indent=2))
        return 0 if r["found"] else 2
    if not r["found"]:
        _p(f"{ref}: not in the bundled error table (runtime {r['spec_version']}); "
           "if the runtime upgraded, `taotrace decode` reads the live table")
        return 2
    _p(f"{r['pallet']}.{r['error']}  (pallet {r['pallet_index']}, error {r['error_index']}, runtime {r['spec_version']})")
    if r["docs"]:
        _p(f"  chain docs: {r['docs']}")
    _p(f"  why: {r['why']}")
    _p(f"  fix: {r['fix']}")
    return 0


def cmd_errors(a, chain: Chain | None) -> int:
    if a.name:
        h = hint_for(a.name)
        if a.json:
            _p(json.dumps({"error": a.name, **h}, indent=2))
        else:
            _p(f"{a.name}\n  why: {h['why']}\n  fix: {h['fix']}")
        return 0
    rows = sorted(HINTS)
    if a.json:
        _p(json.dumps({k: hint_for(k) for k in rows}, indent=2))
    else:
        for k in rows:
            _p(f"{k:34} {HINTS[k][0]}")
    return 0


def _common(suppress: bool) -> argparse.ArgumentParser:
    """Global flags, accepted before or after the subcommand (subparser copies must not reset them)."""
    d = (lambda v: argparse.SUPPRESS) if suppress else (lambda v: v)
    c = argparse.ArgumentParser(add_help=False)
    c.add_argument("--network", default=d("finney"), help="finney (default), archive, test, or a ws(s):// URL")
    c.add_argument("--json", action="store_true", default=d(False), help="machine-readable output")
    c.add_argument("--no-color", dest="color", action="store_false", default=d(True))
    return c


def _uint(v: str) -> int:
    n = int(v)
    if n < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {n}")
    return n


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="taotrace", parents=[_common(False)],
                                description="Explain why a Bittensor miner, validator or extrinsic failed. "
                                            "Read-only: no wallet, no keys.")
    p.add_argument("--version", action="version", version=f"taotrace {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = [_common(True)]

    w = sub.add_parser("why", parents=c, help="diagnose one neuron: registration, immunity, weights, prune risk, axon")
    w.add_argument("--netuid", type=_uint, required=True)
    g = w.add_mutually_exclusive_group(required=True)
    g.add_argument("--hotkey")
    g.add_argument("--uid", type=_uint)
    w.add_argument("--block", type=_uint, help="diagnose as of an older block (needs --network archive)")

    d = sub.add_parser("decode", parents=c, help="explain every failed extrinsic in one block")
    d.add_argument("--block", type=_uint, required=True)

    s = sub.add_parser("scan", parents=c, help="find failed extrinsics over a block range")
    s.add_argument("--last", type=_uint, default=50, help="scan the last N blocks (default 50)")
    s.add_argument("--from", dest="start", type=_uint)
    s.add_argument("--to", type=_uint)
    s.add_argument("--signer", help="only failures signed by (or about) this SS58 address")
    s.add_argument("--netuid", type=_uint)
    s.add_argument("--pallet", help="only errors from this pallet, e.g. SubtensorModule (hides EVM/contract noise)")

    x = sub.add_parser("explain", parents=c, help="decode an error pasted from a log, offline: "
                       "'Module { index: 7, error: [29, 0, 0, 0] }', '7:0x1d000000' or 'SettingWeightsTooFast'")
    x.add_argument("ref", nargs="+")

    e = sub.add_parser("errors", parents=c, help="list known errors with explanations (offline)")
    e.add_argument("name", nargs="?")
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    a = build_parser().parse_args(argv)
    if a.color and not sys.stdout.isatty():
        a.color = False
    if a.cmd == "errors":
        return cmd_errors(a, None)
    if a.cmd == "explain":
        return cmd_explain(a)
    for addr in (getattr(a, "hotkey", None), getattr(a, "signer", None)):
        if addr:
            try:
                check_ss58(addr)
            except ValueError as e:
                _p(f"error: invalid SS58 address '{addr}': {e}")
                return 3
    chain = Chain(a.network)
    try:
        return {"why": cmd_why, "decode": cmd_decode, "scan": cmd_scan}[a.cmd](a, chain)
    except ChainError as e:
        _p(f"error: {e}")
        return 3
    except KeyboardInterrupt:
        return 3
    finally:
        chain.close()


if __name__ == "__main__":
    sys.exit(main())
