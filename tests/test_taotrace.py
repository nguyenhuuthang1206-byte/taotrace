"""Offline tests: a fake substrate stands in for the node, so CI never touches the network."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from taotrace.chain import Chain, extract_error_table  # noqa: E402
from taotrace.cli import main  # noqa: E402
from taotrace.decode import failures_from, resolve_error  # noqa: E402
from taotrace.diagnose import diagnose, human_blocks  # noqa: E402
from taotrace.hints import HINTS, hint_for  # noqa: E402

HERE = os.path.dirname(__file__)
DATA = os.path.join(HERE, "..", "taotrace", "data", "errors.json")
HK = "5F4tQyWrhfGVcNhoqeiNsR6KjD4wMZ2kfhLj4oHYuyHbZAc3"
CK = "5CXzzHm1PJaiqLLEucFiwCJwJ4Dp5z7pVQvHNPRwyYGxmBk1"


class R:
    def __init__(self, v):
        self.value = v


class FakeSubstrate:
    """Just enough of SubstrateInterface for taotrace."""

    def __init__(self, storage, head=1000, blocks=None):
        self.storage, self.head, self.blocks = storage, head, blocks or {}
        self.runtime_version = 999

    def get_chain_head(self):
        return "0xhead"

    def get_block_number(self, h):
        return self.head

    def get_block_hash(self, n):
        return f"0x{n:x}" if n <= self.head else None

    def query(self, module, item, params, block_hash=None):
        key = (item,) + tuple(params)
        return R(self.storage.get(key))

    def get_block(self, h):
        return {"extrinsics": self.blocks[int(h, 16)][0]}

    def get_events(self, h):
        return self.blocks[int(h, 16)][1]


def subnet(over=None):
    st = {
        ("SubnetworkN", 1): 4,
        ("Uids", 1, HK): 2,
        ("Keys", 1, 2): HK,
        ("Owner", HK): CK,
        ("BlockAtRegistration", 1, 2): 100,
        ("ImmunityPeriod", 1): 200,
        ("LastUpdate", 1): [900, 950, 980, 990],
        ("WeightsSetRateLimit", 1): 100,
        ("Tempo", 1): 99,
        ("ValidatorPermit", 1): [True, False, True, False],
        ("CommitRevealWeightsEnabled", 1): False,
        ("WeightsVersionKey", 1): None,
        ("Incentive", 1): [0, 10, 500, 40],
        ("Emission", 1): [0, 1, 2_000_000_000, 3],
        ("Burn", 1): 500_000,
        ("Axons", 1, HK): {"ip": 1, "port": 8091, "block": 120},
    }
    st.update(over or {})
    return st


def chain(storage, **kw):
    return Chain("fake://", substrate=FakeSubstrate(storage, **kw), min_interval=0)


def levels(rep):
    return {f.check: f.level for f in rep.findings}


TABLE = {
    7: {"pallet": "SubtensorModule", "errors": {"29": {"name": "SettingWeightsTooFast", "docs": "too fast"},
                                                "1": {"name": "HotKeyNotRegisteredInSubNet", "docs": ""}}},
}


def failed_block():
    exts = [
        {"call": {"call_module": "Timestamp", "call_function": "set", "call_args": []}},
        {"address": HK, "call": {"call_module": "SubtensorModule", "call_function": "set_weights",
                                 "call_args": [{"name": "netuid", "value": 1}, {"name": "dests", "value": [0, 1]}]}},
    ]
    events = [
        {"phase": {"ApplyExtrinsic": 0}, "extrinsic_idx": 0, "module_id": "System", "event_id": "ExtrinsicSuccess",
         "attributes": {}},
        {"phase": {"ApplyExtrinsic": 1}, "extrinsic_idx": 1,
         "event": {"module_id": "System", "event_id": "ExtrinsicFailed",
                   "attributes": {"dispatch_error": {"Module": {"index": 7, "error": "0x1d000000"}}}},
         "module_id": "System", "event_id": "ExtrinsicFailed",
         "attributes": {"dispatch_error": {"Module": {"index": 7, "error": "0x1d000000"}}}},
    ]
    return exts, events


class TestDiagnose(unittest.TestCase):
    def test_healthy_validator_with_rate_limit(self):
        rep = diagnose(chain(subnet()), 1, hotkey=HK)
        lv = levels(rep)
        self.assertEqual(rep.uid, 2)
        self.assertEqual(lv["registration"], "ok")
        self.assertEqual(lv["immunity"], "ok")           # registered at 100, immunity 200, head 1000
        self.assertEqual(lv["set_weights"], "warn")      # last 980, limit 100 -> next at 1080
        sw = next(f for f in rep.findings if f.check == "set_weights")
        self.assertIn("1080", sw.message)
        self.assertEqual(rep.worst, "warn")

    def test_unregistered_hotkey(self):
        rep = diagnose(chain(subnet({("Uids", 1, HK): None})), 1, hotkey=HK)
        self.assertEqual(levels(rep)["registration"], "fail")
        self.assertIn("0.0005", rep.findings[0].fix)

    def test_missing_subnet(self):
        rep = diagnose(chain(subnet({("SubnetworkN", 1): 0})), 1, uid=0)
        self.assertEqual(rep.worst, "fail")

    def test_immunity_and_prune_risk(self):
        st = subnet({("BlockAtRegistration", 1, 2): 950})
        self.assertEqual(levels(diagnose(chain(st), 1, uid=2))["immunity"], "info")
        st = subnet({("Incentive", 1): [9, 9, 0, 9], ("ValidatorPermit", 1): [False] * 4,
                       ("LastUpdate", 1): [0, 0, 0, 0]})
        lv = levels(diagnose(chain(st), 1, uid=2))
        self.assertEqual(lv["prune_risk"], "fail")

    def test_axon_missing(self):
        st = subnet({("Axons", 1, HK): None, ("ValidatorPermit", 1): [False] * 4})
        self.assertEqual(levels(diagnose(chain(st), 1, uid=2))["axon"], "info")    # earns incentive
        st = subnet({("Axons", 1, HK): None, ("ValidatorPermit", 1): [False] * 4, ("Incentive", 1): [5, 5, 0, 5]})
        self.assertEqual(levels(diagnose(chain(st), 1, uid=2))["axon"], "warn")

    def test_commit_reveal_and_version_key(self):
        st = subnet({("CommitRevealWeightsEnabled", 1): True, ("WeightsVersionKey", 1): 21706})
        lv = levels(diagnose(chain(st), 1, uid=2))
        self.assertEqual(lv["commit_reveal"], "info")
        self.assertEqual(lv["version_key"], "info")

    def test_stale_validator(self):
        st = subnet({("LastUpdate", 1): [0, 0, 500, 0]})
        rep = diagnose(chain(st), 1, uid=2)
        self.assertEqual(levels(rep)["set_weights"], "warn")
        self.assertIn("has not set weights", next(f for f in rep.findings if f.check == "set_weights").message)

    def test_human_blocks(self):
        self.assertEqual(human_blocks(5), "60s")
        self.assertEqual(human_blocks(100), "20 min")
        self.assertEqual(human_blocks(7200), "24.0 h")
        self.assertEqual(human_blocks(21600), "3.0 days")


class TestDecode(unittest.TestCase):
    def test_module_error_decoded_with_hint(self):
        exts, events = failed_block()
        fails = failures_from(42, exts, events, TABLE)
        self.assertEqual(len(fails), 1)
        f = fails[0]
        self.assertEqual((f.call, f.error, f.pallet, f.signer), ("SubtensorModule.set_weights",
                                                                   "SettingWeightsTooFast", "SubtensorModule", HK))
        self.assertIn("WeightsSetRateLimit", f.explanation)
        self.assertEqual(f.args["netuid"], 1)

    def test_error_shapes(self):
        self.assertEqual(resolve_error({"Module": [7, "0x01000000"]}, TABLE)[1], "HotKeyNotRegisteredInSubNet")
        self.assertEqual(resolve_error({"Module": {"index": 7, "error": 29}}, TABLE)[1], "SettingWeightsTooFast")
        self.assertEqual(resolve_error({"Module": {"index": 9, "error": "0x00"}}, TABLE)[1],
                         "Module(index=9, error=0x00)")
        self.assertEqual(resolve_error({"Module": {"index": 7, "error": "0x2a"}}, TABLE)[1], "UnknownError#42")
        self.assertEqual(resolve_error("BadOrigin", TABLE)[1], "BadOrigin")
        self.assertEqual(resolve_error({"Token": "FundsUnavailable"}, TABLE)[1], "Token.FundsUnavailable")

    def test_hint_fallback(self):
        self.assertFalse(hint_for("SomethingNew")["known"])
        self.assertTrue(hint_for("SettingWeightsTooFast")["known"])

    def test_cli_decode_exit_code(self):
        exts, events = failed_block()
        c = chain(subnet(), blocks={42: (exts, events)})
        c.error_table = lambda: TABLE
        from taotrace import cli
        orig = cli.Chain
        cli.Chain = lambda net: c
        try:
            self.assertEqual(main(["--json", "decode", "--block", "42"]), 2)
            self.assertEqual(main(["--json", "why", "--netuid", "1", "--hotkey", HK]), 1)
        finally:
            cli.Chain = orig

    def test_errors_command_offline(self):
        self.assertEqual(main(["errors", "SettingWeightsTooFast"]), 0)


class TestMetadataSnapshot(unittest.TestCase):
    """Hints must name errors that exist in the live runtime (snapshot in taotrace/data/errors.json)."""

    @unittest.skipUnless(os.path.exists(DATA), "no metadata snapshot")
    def test_hint_names_exist(self):
        with open(DATA, encoding="utf-8") as f:
            snap = json.load(f)
        names = {e["name"] for p in snap["pallets"].values() for e in p["errors"]}
        names |= {"BadOrigin"}
        missing = sorted(k for k in HINTS if k not in names)
        self.assertEqual(missing, [], f"hints for errors not in runtime: {missing}")

    def test_extract_error_table(self):
        class P:
            def __init__(self, name, index, errors):
                self.name, self.index, self.errors = name, index, errors

        class M:
            pallets = [P("SubtensorModule", 7, [{"index": 6, "name": "SettingWeightsTooFast", "docs": ["x"]}]),
                       P("Timestamp", 2, None)]
        t = extract_error_table(M())
        self.assertEqual(t[7]["errors"]["6"]["name"], "SettingWeightsTooFast")
        self.assertNotIn(2, t)


REAL = os.path.join(HERE, "fixtures", "real_failed_blocks.json")


class TestRealFixtures(unittest.TestCase):
    """Blocks captured from Finney mainnet: every ExtrinsicFailed must decode to a named error."""

    @unittest.skipUnless(os.path.exists(REAL) and os.path.exists(DATA), "no captured blocks")
    def test_real_blocks_decode(self):
        with open(DATA, encoding="utf-8") as f:
            snap = json.load(f)
        table = {p["index"]: {"pallet": name, "errors": {str(e["index"]): e for e in p["errors"]}}
                 for name, p in snap["pallets"].items()}
        with open(REAL, encoding="utf-8") as f:
            blocks = json.load(f)
        total = 0
        for b in blocks:
            fails = failures_from(b["block"], b["extrinsics"], b["events"], table)
            self.assertTrue(fails)
            for x in fails:
                self.assertNotIn("Module(index", x.error)
                self.assertNotIn("UnknownError", x.error)
            total += len(fails)
        self.assertGreater(total, 0)


if __name__ == "__main__":
    unittest.main()


# ---- v0.2.0 -----------------------------------------------------------------
from taotrace.explain import explain, parse_error_ref  # noqa: E402
from taotrace.render import markdown  # noqa: E402
from taotrace.ss58 import check_ss58  # noqa: E402
from taotrace.chain import ChainError  # noqa: E402

REAL_HK = "5Hdisv51UWNcRxk6z796TpcymWBeAYoXLEbrRCphPzx8fuL2"


class MultiSubstrate(FakeSubstrate):
    """Adds query_multi so the batched path is exercised too."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.multi_calls = 0

    def create_storage_key(self, pallet, item, params, block_hash=None):
        return (item,) + tuple(params)

    def query_multi(self, keys, block_hash=None):
        self.multi_calls += 1
        return [(k, self.storage.get(k)) for k in keys]


class TestV020(unittest.TestCase):
    def test_negative_uid(self):
        rep = diagnose(chain(subnet()), 1, uid=-1)
        self.assertEqual(rep.worst, "fail")
        self.assertEqual(rep.findings[0].check, "input")
        with self.assertRaises(SystemExit):
            main(["why", "--netuid", "1", "--uid", "-1"])

    def test_batched_reads(self):
        fake = MultiSubstrate(subnet())
        c = Chain("fake://", substrate=fake, min_interval=0)
        rep = diagnose(c, 1, hotkey=HK)
        self.assertEqual(rep.uid, 2)
        self.assertEqual(fake.multi_calls, 2)          # subnet batch + neuron batch
        self.assertLessEqual(c.calls, 4)                # head + 2 batches (+ nothing individual)
        self.assertEqual(levels(rep)["set_weights"], "warn")

    def test_rank_from_top(self):
        rep = diagnose(chain(subnet()), 1, uid=2)       # incentive 500 is the highest of [0,10,500,40]
        f = next(x for x in rep.findings if x.check == "prune_risk")
        self.assertIn("#1 of 4", f.message)
        self.assertEqual(f.data["rank_from_top"], 1)

    def test_ss58(self):
        self.assertEqual(check_ss58(REAL_HK), REAL_HK)
        for bad in ("NOT_A_VALID_HOTKEY", REAL_HK[:-1] + "3", REAL_HK[:30], "0" * 48):
            with self.assertRaises(ValueError):
                check_ss58(bad)

    def test_invalid_hotkey_fails_fast_without_network(self):
        from taotrace import cli
        orig = cli.Chain
        cli.Chain = lambda net: self.fail("must not connect")
        try:
            self.assertEqual(main(["why", "--netuid", "1", "--hotkey", "NOT_A_VALID_HOTKEY"]), 3)
        finally:
            cli.Chain = orig

    def test_flags_after_subcommand(self):
        from taotrace.cli import build_parser
        a = build_parser().parse_args(["why", "--netuid", "1", "--uid", "5", "--json", "--network", "test"])
        self.assertTrue(a.json)
        self.assertEqual(a.network, "test")
        a = build_parser().parse_args(["--json", "--network", "archive", "why", "--netuid", "1", "--uid", "5"])
        self.assertTrue(a.json)
        self.assertEqual(a.network, "archive")          # subparser must not reset the global value
        a = build_parser().parse_args(["why", "--netuid", "1", "--uid", "5"])
        self.assertFalse(a.json)
        self.assertEqual(a.network, "finney")

    def test_future_block_message(self):
        c = chain(subnet(), head=1000)
        with self.assertRaises(ChainError) as e:
            c.block_hash(5000)
        self.assertIn("in the future", str(e.exception))
        self.assertIn("#1000", str(e.exception))

    def test_explain_forms(self):
        for ref in ("Module { index: 7, error: [29, 0, 0, 0] }", "{'Module': {'index': 7, 'error': '0x1d000000'}}",
                    "7:0x1d000000", "7:29", "7/29", "SubtensorModule.SettingWeightsTooFast", "SettingWeightsTooFast"):
            r = explain(ref)
            self.assertTrue(r["found"], ref)
            self.assertEqual(r["error"], "SettingWeightsTooFast", ref)
            self.assertIn("WeightsSetRateLimit", r["why"])
        self.assertFalse(explain("7:250")["found"])
        with self.assertRaises(ValueError):
            parse_error_ref("what happened?")
        self.assertEqual(main(["explain", "7:0x1d000000"]), 0)
        self.assertEqual(main(["explain", "7:250"]), 2)

    def test_render_markdown(self):
        rep = diagnose(chain(subnet()), 1, hotkey=HK).to_dict()
        md = markdown(rep)
        self.assertIn("| ⚠️ | set_weights |", md)
        self.assertIn("**result: warn**", md)
        self.assertTrue(all(row.count("|") >= 5 for row in md.splitlines() if row.startswith("| ")))

    def test_scan_pallet_filter(self):
        exts, events = failed_block()
        c = chain(subnet(), blocks={42: (exts, events)})
        c.error_table = lambda: TABLE
        from taotrace import cli
        orig = cli.Chain
        cli.Chain = lambda net: c
        try:
            self.assertEqual(main(["scan", "--from", "42", "--to", "42", "--pallet", "Contracts"]), 0)
            self.assertEqual(main(["scan", "--from", "42", "--to", "42", "--pallet", "SubtensorModule"]), 2)
        finally:
            cli.Chain = orig
