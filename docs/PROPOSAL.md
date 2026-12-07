# TaoTrace — project proposal (Checkpoint #1)

**Track:** Bittensor Developer Tools & Infrastructure · **Repo:** https://github.com/nguyenhuuthang1206-byte/taotrace ·
**Demo:** https://nguyenhuuthang1206-byte.github.io/taotrace/ · **Video:** https://youtu.be/3IOEYKzv4w4

## 1. Problem
When a validator's `set_weights` fails, a miner's incentive drops to zero or a registration bounces, the chain answers
with something like `Module { index: 7, error: [29, 0, 0, 0] }`. Turning that into a cause and a fix means reading
pallet source, querying half a dozen storage items and doing block arithmetic by hand. Existing tools score subnet
health or simulate consensus; none explains why one neuron's call failed.

## 2. Proposed solution
A read-only debugger for miners, validators and subnet developers, shipped three ways:

| Interface | What it does |
|---|---|
| `taotrace why --netuid N --hotkey HK` | Registration, immunity left, the exact block from which `set_weights` is accepted again, commit-reveal and weights-version requirements, prune risk, axon |
| `taotrace decode --block B` / `scan` | Every failed extrinsic in a block or range, decoded to an error name, the chain's docs, a plain-language cause and a fix; `--pallet` filter |
| `taotrace explain "<error>"` | Offline decoding of an error pasted from btcli, the SDK or a node log (also runs on the demo page) |
| GitHub Action | Scheduled health check that fails a job when a validator falls behind; report in the job summary |

Stable exit codes (0 ok, 1 warning, 2 failure, 3 unreachable) and JSON output make it scriptable for CI, cron and alerting.

## 3. Technical architecture
```
CLI · GitHub Action · Python library · static demo page
            │
  diagnose.py ── two batched storage reads per neuron (query_multi):
            │     SubnetworkN, Uids/Keys, BlockAtRegistration, ImmunityPeriod, LastUpdate,
            │     WeightsSetRateLimit, Tempo, ValidatorPermit, CommitRevealWeightsEnabled,
            │     WeightsVersionKey, Incentive, Emission, Burn, Axons, Owner
  decode.py  ── System.ExtrinsicFailed → dispatch_error {pallet index, error byte}
            │     → runtime metadata error table → hints (cause + fix)
  chain.py   ── async-substrate-interface; 1 req/s throttle, retry/backoff;
                  error table cached on disk per runtime spec version
```
- One dependency, pure Python 3.10+, installs on Windows/macOS/Linux (including machines where the full `bittensor`
  SDK does not build).
- Read-only by design: no wallet, mnemonic or key is ever requested; nothing is signed.
- Quality: 26 offline tests (fake node + real Finney mainnet blocks with failed extrinsics), CI on 3 OSes × 2 Python
  versions; local SS58 validation so bad input fails before any network call.

## 4. Bittensor integration plan
- **Data source:** Subtensor storage and events read directly from public Opentensor endpoints
  (`entrypoint-finney`, `archive` for history, `test` for testnet). No indexer, no paid API.
- **Error semantics from the chain itself:** names and docs come from the node's runtime metadata (runtime 498:
  472 errors, 210 in SubtensorModule), so new runtime errors decode without a release; ~45 common errors carry
  hand-written fixes, and a test checks every hint name exists in the live runtime.
- **Fits existing workflows:** complements `btcli` and the SDK (paste their errors into `explain`), works against
  testnet for new subnet developers, and drops into CI next to subnet repos.
- **Polite to shared infrastructure:** batched reads, throttling and a 2000-block scan limit on public nodes.

## 5. Initial roadmap
| When | Milestone |
|---|---|
| Done (v0.2.0, 7 Dec 2026) | `why`, `decode`, `scan`, `explain`, `errors`; GitHub Action; demo page; real mainnet runs |
| Checkpoint #2 (Dec 13–22) | Testnet-first walkthrough for new subnet developers; more hints for staking/alpha-pool errors; decode by extrinsic hash |
| Final (by Jan 12, 2027) | `taotrace watch` (long-running alerts to Telegram/Discord webhooks), PyPI release, docs polish |
| After the hackathon | SDK/btcli integration so failures print the TaoTrace explanation inline; hosted alerts for operators who do not run cron |
