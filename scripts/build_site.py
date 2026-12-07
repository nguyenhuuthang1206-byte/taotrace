"""Build docs/data.json for the static demo page from the bundled runtime error table + hints.

The page decodes pasted errors in the browser with the same parser rules as `taotrace explain`."""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from taotrace import __version__  # noqa: E402
from taotrace.hints import HINTS  # noqa: E402

with open(os.path.join(ROOT, "taotrace", "data", "errors.json"), encoding="utf-8") as f:
    snap = json.load(f)

out = {
    "version": __version__,
    "spec_version": snap["spec_version"],
    "pallets": [{"name": name, "index": p["index"],
                 "errors": [[e["index"], e["name"], e.get("docs", "")] for e in p["errors"]]}
                for name, p in sorted(snap["pallets"].items(), key=lambda kv: kv[1]["index"])],
    "hints": {k: [why, fix] for k, (why, fix) in HINTS.items()},
}
dst = os.path.join(ROOT, "docs", "data.json")
with open(dst, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
n = sum(len(p["errors"]) for p in out["pallets"])
print(f"docs/data.json: runtime {out['spec_version']}, {len(out['pallets'])} pallets, {n} errors, "
      f"{len(out['hints'])} hints, {os.path.getsize(dst) // 1024} KB")
