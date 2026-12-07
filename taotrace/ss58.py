"""Offline SS58 address check, so a typo fails instantly instead of after a network round trip."""
from __future__ import annotations

import hashlib

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_INDEX = {c: i for i, c in enumerate(_ALPHABET)}


def _b58decode(s: str) -> bytes:
    n = 0
    for c in s:
        if c not in _INDEX:
            raise ValueError(f"character '{c}' is not valid in an SS58 address")
        n = n * 58 + _INDEX[c]
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + body


def check_ss58(address: str) -> str:
    """Return the address if it is a valid 32-byte-account SS58 string, else raise ValueError with the reason."""
    if not isinstance(address, str) or not 46 <= len(address) <= 48:
        raise ValueError("an SS58 account address is 46-48 characters (Bittensor addresses start with 5)")
    raw = _b58decode(address)
    prefix_len = 1 if raw[0] < 64 else 2
    if len(raw) != prefix_len + 32 + 2:
        raise ValueError("decoded length is wrong for an account address")
    payload, checksum = raw[:-2], raw[-2:]
    if hashlib.blake2b(b"SS58PRE" + payload, digest_size=64).digest()[:2] != checksum:
        raise ValueError("checksum mismatch (likely a typo or truncated copy/paste)")
    return address
