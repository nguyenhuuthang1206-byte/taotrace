"""`taotrace why`: explain the current state of one neuron (hotkey on a subnet) in plain language.

Every finding carries a level (ok / warn / fail / info), a one-line message, the raw numbers behind it and,
where there is something to do, a concrete fix."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

from .chain import BLOCK_SECONDS, Chain

LEVELS = ("ok", "info", "warn", "fail")


@dataclass
class Finding:
    check: str
    level: str
    message: str
    data: dict = field(default_factory=dict)
    fix: str | None = None


@dataclass
class Report:
    network: str
    netuid: int
    block: int
    hotkey: str | None
    uid: int | None
    findings: list[Finding] = field(default_factory=list)

    @property
    def worst(self) -> str:
        return max((f.level for f in self.findings), key=LEVELS.index, default="ok")

    def add(self, *a, **kw):
        self.findings.append(Finding(*a, **kw))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["worst"] = self.worst
        return d


def human_blocks(n: int) -> str:
    s = max(0, int(n)) * BLOCK_SECONDS
    if s < 90:
        return f"{s}s"
    if s < 5400:
        return f"{s // 60} min"
    if s < 172800:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} days"


def rao_to_tao(v: Any) -> float:
    try:
        return int(v) / 1e9
    except (TypeError, ValueError):
        return 0.0


def _vec(v: Any) -> list:
    return list(v) if isinstance(v, (list, tuple)) else []


def _at(vec: list, i: int, default=None):
    return vec[i] if 0 <= i < len(vec) else default


SUBNET_ITEMS = ("SubnetworkN", "ImmunityPeriod", "LastUpdate", "WeightsSetRateLimit", "Tempo", "ValidatorPermit",
                "CommitRevealWeightsEnabled", "WeightsVersionKey", "Incentive", "Emission", "Burn")


def diagnose(chain: Chain, netuid: int, hotkey: str | None = None, uid: int | None = None,
             block: int | None = None) -> Report:
    head = chain.head() if block is None else block
    bh = None if block is None else chain.block_hash(block)
    rep = Report(network=chain.url, netuid=netuid, block=head, hotkey=hotkey, uid=uid)
    if uid is not None and uid < 0:
        rep.add("input", "fail", f"UID {uid} is negative; UIDs start at 0.", {"uid": uid})
        return rep

    # two batched round trips: subnet-wide items (+ the hotkey/uid lookup), then this neuron's items
    cache: dict = {}

    def prefetch(items):
        cache.update(chain.query_many([(i, p) for i, p in items if (i, *p) not in cache], block_hash=bh))

    def q(item, params=None, default=None):
        key = (item, *(params or []))
        if key not in cache:
            cache[key] = chain.query(item, params, block_hash=bh)
        v = cache[key]
        return default if v is None else v

    first = [(i, [netuid]) for i in SUBNET_ITEMS]
    if hotkey is not None and uid is None:
        first.append(("Uids", [netuid, hotkey]))
    elif uid is not None and hotkey is None:
        first.append(("Keys", [netuid, uid]))
    prefetch(first)

    # subnet exists?
    n = q("SubnetworkN", [netuid], 0)
    if not n:
        rep.add("subnet", "fail", f"Subnet {netuid} does not exist or has no neurons at block {head}.",
                {"netuid": netuid}, fix="Check the netuid: `btcli subnets list`.")
        return rep

    # resolve hotkey <-> uid
    if hotkey is not None and uid is None:
        uid = q("Uids", [netuid, hotkey])
        rep.uid = uid
        if uid is None:
            burn = rao_to_tao(q("Burn", [netuid], 0))
            rep.add("registration", "fail", f"Hotkey is not registered on subnet {netuid}.",
                    {"hotkey": hotkey, "burn_tao": burn},
                    fix=f"Register first (current burn ≈ {burn:.4f} TAO): "
                        f"`btcli subnets register --netuid {netuid} --wallet.hotkey <name>`. "
                        "If it was registered before, it has been deregistered (pruned).")
            return rep
    elif uid is not None and hotkey is None:
        hotkey = q("Keys", [netuid, uid])
        rep.hotkey = hotkey
    if uid is None:
        rep.add("input", "fail", "Give --hotkey or --uid.")
        return rep
    if uid >= n:
        rep.add("registration", "fail", f"UID {uid} is out of range (subnet has {n} neurons, UIDs 0-{n - 1}).",
                {"n": n})
        return rep

    prefetch([("BlockAtRegistration", [netuid, uid])] + ([("Owner", [hotkey]), ("Axons", [netuid, hotkey])]
                                                          if hotkey else []))
    owner = q("Owner", [hotkey]) if hotkey else None
    rep.add("registration", "ok", f"Registered as UID {uid} of {n} on subnet {netuid}.",
            {"uid": uid, "hotkey": hotkey, "coldkey": owner, "n": n})

    # immunity
    reg_at = q("BlockAtRegistration", [netuid, uid], 0) or 0
    immunity = q("ImmunityPeriod", [netuid], 0) or 0
    age = head - int(reg_at)
    if age < immunity:
        left = immunity - age
        rep.add("immunity", "info", f"Inside the immunity period: {left} blocks left (~{human_blocks(left)}). "
                "It cannot be pruned until then.",
                {"registered_at": reg_at, "age_blocks": age, "immunity_period": immunity, "blocks_left": left})
    else:
        rep.add("immunity", "ok", f"Immunity ended {age - immunity} blocks ago; the neuron competes normally.",
                {"registered_at": reg_at, "age_blocks": age, "immunity_period": immunity})

    # weights: rate limit and staleness
    last_update = _vec(q("LastUpdate", [netuid], []))
    last = _at(last_update, uid)
    rate = q("WeightsSetRateLimit", [netuid], 0) or 0
    tempo = q("Tempo", [netuid], 0) or 0
    permits = _vec(q("ValidatorPermit", [netuid], []))
    has_permit = bool(_at(permits, uid, False))
    cr = bool(q("CommitRevealWeightsEnabled", [netuid], False))
    version_key = q("WeightsVersionKey", [netuid])
    data = {"last_update": last, "rate_limit": rate, "tempo": tempo, "validator_permit": has_permit,
            "commit_reveal": cr, "weights_version_key": version_key}
    if last is not None:
        since = head - int(last)
        data["blocks_since_update"] = since
        if since < rate:
            nxt = int(last) + rate
            rep.add("set_weights", "warn",
                    f"Rate limited: last weights at block {last}; the next set_weights is accepted from block "
                    f"{nxt} (in {rate - since} blocks, ~{human_blocks(rate - since)}). Earlier calls fail with "
                    "SettingWeightsTooFast.", data,
                    fix="Wait for that block, or make the validator loop respect WeightsSetRateLimit.")
        elif has_permit and tempo and since > 2 * max(tempo, rate):
            rep.add("set_weights", "warn",
                    f"Validator has not set weights for {since} blocks (~{human_blocks(since)}); its vtrust and "
                    "dividends decay while weights are stale.", data,
                    fix="Check the validator process and its logs; run `taotrace scan` to see failed calls.")
        else:
            rep.add("set_weights", "ok", f"Weights can be set now (last update {since} blocks ago, limit {rate}).",
                    data)
    if cr:
        rep.add("commit_reveal", "info", "Commit-reveal is on: weights are committed first and only count after "
                "the reveal; a plain set_weights is rejected.", {"commit_reveal": True},
                fix="Use the SDK's commit_weights / reveal_weights flow (bittensor handles it when CR is enabled).")
    if version_key is not None:
        rep.add("version_key", "info", f"Subnet expects weights version key ≥ {version_key}; older validator "
                "code fails with IncorrectWeightVersionKey.", {"weights_version_key": version_key},
                fix="Update the subnet's validator code to the release that sets this version key.")

    # incentive / prune risk
    incentive = _vec(q("Incentive", [netuid], []))
    emission = _vec(q("Emission", [netuid], []))
    if incentive:
        mine = _at(incentive, uid, 0) or 0
        ranked = sorted(range(len(incentive)), key=lambda i: incentive[i])
        rank = ranked.index(uid) + 1 if uid < len(incentive) else None
        top = sum(1 for v in incentive if v > mine) + 1
        d = {"incentive": mine, "rank_from_bottom": rank, "rank_from_top": top, "n": len(incentive),
             "emission_tao": rao_to_tao(_at(emission, uid, 0))}
        if age >= immunity and rank is not None and rank <= max(1, len(incentive) // 20) and not has_permit:
            rep.add("prune_risk", "fail", f"High deregistration risk: incentive is in the bottom 5% "
                    f"({rank} of {len(incentive)} from the bottom) and immunity is over.", d,
                    fix="The next registration on this subnet can replace this UID. Check that the miner answers "
                        "validator queries (axon reachable, correct port and version).")
        elif mine == 0 and not has_permit:
            rep.add("prune_risk", "warn", "The miner earns zero incentive; validators are not scoring it.", d,
                    fix="Check the axon is served and reachable: `taotrace why` shows the axon below, and the "
                        "subnet's README lists the expected protocol version.")
        else:
            rep.add("prune_risk", "ok", f"Incentive rank #{top} of {len(incentive)} (higher incentive than "
                    f"{len(incentive) - top} neurons).", d)

    # axon
    axon = q("Axons", [netuid, hotkey]) if hotkey else None
    if isinstance(axon, dict) and axon.get("ip"):
        rep.add("axon", "info", f"Axon served at block {axon.get('block')} (port {axon.get('port')}).",
                {"axon": axon})
    elif not has_permit:
        earning = bool(incentive) and (_at(incentive, uid, 0) or 0) > 0
        if earning:  # some subnets score miners without axons (pull/commitment based)
            rep.add("axon", "info", "No axon is served, but the miner earns incentive, so this subnet does not "
                    "query miners through axons.", {})
        else:
            rep.add("axon", "warn", "No axon is served for this hotkey; validators cannot query the miner.", {},
                    fix="Start the miner so it calls serve_axon, or `btcli axon set` with the public IP and port. "
                        "If this subnet does not use axons, check its README for how miners submit work.")
    return rep
