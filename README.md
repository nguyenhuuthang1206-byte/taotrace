# TaoTrace

**Explain why a Bittensor miner, validator or extrinsic failed — in plain language, with the fix.**

When `set_weights` fails, a miner stops earning or a registration bounces, the chain gives you an error index
and not much else. TaoTrace reads the chain (read-only, no wallet, no keys), works out what went wrong, and
tells you what to do next.

```text
$ taotrace decode --block 9669113
taotrace decode · block 9669113
  #9669113-15  SubtensorModule.clear_coldkey_swap_announcement  ->  ColdkeySwapClearTooEarly  (SubtensorModule)
        signer: 5G4DTNmGcs2QsCcgZKkXWd9dz2o3oCsabkJPJDosZVUF5vER
        chain docs: Coldkey swap clear too early.
        why: The coldkey swap announcement cannot be cleared yet; the announcement delay has not passed.
        fix: Wait until the swap announcement's delay has elapsed, then clear it (or let the scheduled swap run).

$ taotrace why --netuid 1 --uid 5
taotrace why · subnet 1 · UID 5 · block 9669153
  OK    Registered as UID 5 of 256 on subnet 1.
  OK    Immunity ended 98549 blocks ago; the neuron competes normally.
  OK    Weights can be set now (last update 105749 blocks ago, limit 100).
  INFO  Commit-reveal is on: weights are committed first and only count after the reveal; a plain set_weights is rejected.
  INFO  Subnet expects weights version key ≥ 21706; older validator code fails with IncorrectWeightVersionKey.
  OK    Incentive rank 253 of 256 from the bottom.
  INFO  No axon is served, but the miner earns incentive, so this subnet does not query miners through axons.
result: info
```

Both are real runs against Finney mainnet on 2026-12-07.

Built for the 2026 Bittensor Global Hackathon, Track 2 (Developer Tools & Infrastructure), category
*Testnet explorers and debugging: troubleshooting for transactions, network calls and weight updates*.

## Install

```bash
pip install git+https://github.com/nguyenhuuthang1206-byte/taotrace
```

One dependency (`async-substrate-interface`), pure Python, Python 3.10+. It installs in seconds on Windows,
macOS and Linux, including machines where the full `bittensor` SDK does not build.

## Commands

| Command | What it answers |
|---|---|
| `taotrace why --netuid N --hotkey HK` (or `--uid U`) | Is this neuron registered? Still immune? When can it set weights again? Is commit-reveal on, which version key is required? Is it at prune risk? Is an axon served? |
| `taotrace decode --block B` | Every failed extrinsic in block B: call, signer, error name, chain docs, explanation, fix |
| `taotrace scan --last 50 --signer SS58` | Failed extrinsics over a block range, filtered by signer/hotkey and netuid |
| `taotrace errors [Name]` | Offline reference: what an error means and how to fix it |

Global flags: `--network finney|test|archive|ws(s)://...`, `--json`, `--no-color`.
Use `--network archive` for blocks older than a few hours or `why --block` in the past.

### Exit codes (stable, for scripts and CI)

| Code | Meaning |
|---|---|
| 0 | ok / info only |
| 1 | warning (rate limited, stale weights, zero incentive) |
| 2 | failure (not registered, prune risk, failed extrinsics found) |
| 3 | could not reach the node or bad input |

## Use it in CI

Run a health check on a schedule and fail the job when your validator falls behind:

```yaml
# .github/workflows/neuron.yml
on:
  schedule: [{ cron: "*/30 * * * *" }]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: nguyenhuuthang1206-byte/taotrace@v0.1.0
        with:
          netuid: 1
          hotkey: 5F...yourHotkey
          fail-on: warn
```

The step summary shows the full report; the `result` output is `ok`, `info`, `warn` or `fail`.

## Use it as a library

```python
from taotrace import Chain, diagnose, failures_in_block

chain = Chain("finney")
report = diagnose(chain, netuid=1, uid=5)
print(report.worst, [f.message for f in report.findings])

for f in failures_in_block(chain, 9668600, chain.error_table()):
    print(f.call, f.error, f.fix)
```

## How it works

```
CLI / Action / library
        │
   diagnose.py ── storage reads: SubnetworkN, Uids, Keys, BlockAtRegistration, ImmunityPeriod,
        │          LastUpdate, WeightsSetRateLimit, Tempo, ValidatorPermit, CommitRevealWeightsEnabled,
        │          WeightsVersionKey, Incentive, Emission, Burn, Axons, Owner
   decode.py  ── System.ExtrinsicFailed events → dispatch_error {pallet index, error byte}
        │          → runtime metadata error table → hints.py explanation + fix
   chain.py   ── async-substrate-interface, 1 request/s throttle with retry/backoff,
                   error table cached on disk per runtime spec version (~/.cache/taotrace)
```

* **Read-only.** TaoTrace never asks for a wallet, mnemonic or key, and never signs anything.
* **Polite to public nodes.** Opentensor's public endpoints allow about one request per second per IP;
  TaoTrace throttles itself (`TAOTRACE_MIN_INTERVAL`) and refuses scans over 2000 blocks.
* **Errors come from the live runtime.** Names and docs are read from the node's metadata, so new runtime
  errors decode without a release. `taotrace/data/errors.json` (runtime 498: 210 SubtensorModule errors,
  472 in total) is a bundled snapshot for offline use and tests; ~45 common errors have hand-written fixes.

## Development

```bash
python -m unittest discover -s tests -v
python scripts/dump_metadata.py            # refresh the bundled error snapshot
```

The tests run offline against a fake node, plus real mainnet blocks captured in `tests/fixtures/`.
CI runs them on Linux, macOS and Windows, Python 3.10 and 3.12.

## Limits

* Prune risk is an estimate from incentive rank and immunity; the chain's exact pruning order can differ.
* `scan` reads two RPC calls per block; against public nodes that is about 2 s per block.
* Taostats and other indexers are not used, so there is no history beyond what an archive node returns.

## License

MIT. Data comes from the Bittensor chain via public Opentensor endpoints.
