"""Dump every pallet's errors (index, name, docs) and the runtime spec version from a live node.

Output: taotrace/data/errors.json, bundled so `taotrace errors` and the tests work offline.
The CLI still reads the live runtime (cached per spec version) when decoding blocks."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from async_substrate_interface.sync_substrate import SubstrateInterface
from taotrace.chain import extract_error_table

URL = sys.argv[1] if len(sys.argv) > 1 else "wss://entrypoint-finney.opentensor.ai:443"
s = SubstrateInterface(url=URL)
spec = s.runtime.runtime_version
table = extract_error_table(s.metadata)
out = {"spec_version": spec, "source": URL,
       "pallets": {v["pallet"]: {"index": k, "errors": [{"index": int(i), **e} for i, e in v["errors"].items()]}
                   for k, v in sorted(table.items())}}
dst = os.path.join(os.path.dirname(__file__), "..", "taotrace", "data", "errors.json")
with open(dst, "w", encoding="utf-8") as f:
    json.dump(out, f, indent=1, ensure_ascii=False)
print("spec", spec, "pallets", len(out["pallets"]), "errors", sum(len(p["errors"]) for p in out["pallets"].values()),
      "subtensor", len(out["pallets"].get("SubtensorModule", {}).get("errors", [])), flush=True)
os._exit(0)
