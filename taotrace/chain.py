"""Thin read-only client over async-substrate-interface.

Public Opentensor endpoints allow roughly one request per second per IP, so every call goes through a
small throttle, and runtime metadata (the error table) is cached on disk by spec version."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

NETWORKS = {
    "finney": "wss://entrypoint-finney.opentensor.ai:443",
    "archive": "wss://archive.chain.opentensor.ai:443",
    "test": "wss://test.finney.opentensor.ai:443",
}
BLOCK_SECONDS = 12


class ChainError(RuntimeError):
    """Raised when the node cannot be reached or a query fails."""


def resolve_url(network: str) -> str:
    if network.startswith(("ws://", "wss://")):
        return network
    try:
        return NETWORKS[network]
    except KeyError:
        raise ChainError(f"unknown network '{network}' (use finney, archive, test or a ws:// URL)") from None


def cache_dir() -> str:
    base = os.environ.get("TAOTRACE_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "taotrace")
    os.makedirs(base, exist_ok=True)
    return base


class Chain:
    """Read-only view of a Subtensor node. `substrate` can be injected for tests."""

    def __init__(self, network: str = "finney", substrate: Any = None, min_interval: float | None = None):
        self.url = resolve_url(network) if substrate is None else network
        if min_interval is None:
            min_interval = float(os.environ.get("TAOTRACE_MIN_INTERVAL", "1.0"))
        self.min_interval = min_interval
        self._last = 0.0
        self._s = substrate
        self.calls = 0

    # -- plumbing ---------------------------------------------------------
    @property
    def s(self):
        if self._s is None:
            try:
                from async_substrate_interface.sync_substrate import SubstrateInterface
            except ImportError as e:  # pragma: no cover - dependency is declared
                raise ChainError("async-substrate-interface is not installed") from e
            try:
                self._s = SubstrateInterface(url=self.url)
            except Exception as e:
                raise ChainError(f"cannot connect to {self.url}: {e}") from e
        return self._s

    def _call(self, fn: Callable, *a, **kw):
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        last_err = None
        for attempt in range(3):
            try:
                self.calls += 1
                out = fn(*a, **kw)
                self._last = time.monotonic()
                return out
            except Exception as e:  # network hiccups and 429s: back off and retry
                last_err = e
                self._last = time.monotonic()
                time.sleep(self.min_interval * (2 ** attempt))
        raise ChainError(str(last_err))

    def close(self):
        if self._s is not None and hasattr(self._s, "close"):
            try:
                self._s.close()
            except Exception:
                pass

    # -- blocks -----------------------------------------------------------
    def head(self) -> int:
        return int(self._call(lambda: self.s.get_block_number(self.s.get_chain_head())))

    def block_hash(self, number: int) -> str:
        if number < 0:
            raise ChainError(f"block {number} is negative")
        h = self._call(self.s.get_block_hash, number)
        if not h:
            head = self.head()
            if number > head:
                raise ChainError(f"block {number} is in the future (chain head is #{head})")
            hint = "" if "archive" in self.url else " (older blocks need --network archive)"
            raise ChainError(f"block {number} not found on {self.url}{hint}")
        return h

    def spec_version(self) -> int:
        rt = self._call(lambda: getattr(self.s, "runtime", None))
        rv = getattr(rt, "runtime_version", None) or getattr(self.s, "runtime_version", None)
        return int(rv if not isinstance(rv, dict) else rv.get("specVersion"))

    # -- storage ----------------------------------------------------------
    def query(self, item: str, params: list | None = None, block_hash: str | None = None, default: Any = None):
        """SubtensorModule storage value as plain Python, or `default` if the item does not exist."""
        try:
            r = self._call(self.s.query, "SubtensorModule", item, params or [], block_hash=block_hash)
        except ChainError as e:
            if "not found" in str(e).lower() or "storage function" in str(e).lower():
                return default
            raise
        v = getattr(r, "value", r)
        return default if v is None else v

    def query_many(self, items: list[tuple[str, list]], block_hash: str | None = None) -> dict:
        """Several SubtensorModule storage values in one RPC round trip: {(item, *params): value}.

        Falls back to one query per item when the backend has no query_multi (or a key cannot be built,
        e.g. an item that no longer exists in this runtime)."""
        out: dict = {}
        multi = getattr(self.s, "query_multi", None)
        if multi is not None:
            keys, wanted = [], []
            for item, params in items:
                try:
                    keys.append(self.s.create_storage_key("SubtensorModule", item, params, block_hash=block_hash))
                    wanted.append((item, *params))
                except Exception:
                    out[(item, *params)] = None
            if keys:
                res = self._call(multi, keys, block_hash=block_hash)
                for key, (_, v) in zip(wanted, res):
                    out[key] = getattr(v, "value", v)
            return out
        for item, params in items:
            out[(item, *params)] = self.query(item, params, block_hash=block_hash)
        return out

    # -- blocks with events ----------------------------------------------
    def block_with_events(self, number: int) -> tuple[list[dict], list[dict]]:
        """(extrinsics, events) for a block, both as plain dicts."""
        h = self.block_hash(number)
        blk = self._call(self.s.get_block, h)
        evs = self._call(self.s.get_events, h)
        exts = [getattr(x, "value", x) for x in (blk or {}).get("extrinsics", [])]
        return exts, [getattr(e, "value", e) for e in evs]

    # -- metadata errors (cached) ----------------------------------------
    def error_table(self) -> dict:
        """{pallet_index: {"pallet": name, "errors": {error_index: {"name", "docs"}}}} for the live runtime."""
        spec = self.spec_version()
        path = os.path.join(cache_dir(), f"errors-{spec}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return {int(k): v for k, v in json.load(f).items()}
        table = extract_error_table(self._call(lambda: self.s.metadata))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(table, f)
        return table


def extract_error_table(metadata: Any) -> dict:
    table: dict[int, dict] = {}
    for p in getattr(metadata, "pallets", []) or []:
        pv = getattr(p, "value", None) if not isinstance(p, dict) else p
        name = getattr(p, "name", None) or (pv or {}).get("name")
        idx = (pv or {}).get("index") if isinstance(pv, dict) else None
        if idx is None:
            idx = getattr(p, "index", None)
        errs = getattr(p, "errors", None) if not isinstance(p, dict) else p.get("errors")
        errs = getattr(errs, "value", errs) or []
        rows = {}
        for e in errs:
            v = getattr(e, "value", e)
            rows[str(v.get("index"))] = {"name": v.get("name"), "docs": " ".join(v.get("docs") or []).strip()}
        if rows:
            table[int(idx)] = {"pallet": str(name), "errors": rows}
    return table
