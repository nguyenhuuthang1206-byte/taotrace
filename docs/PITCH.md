# TaoTrace — short pitch

**Track 2: Developer Tools & Infrastructure · category: debugging transactions, network calls and weight updates**

## Problem
Every Bittensor operator hits the same wall: `set_weights` fails, a miner's incentive drops to zero, a
registration bounces. The chain answers with `Module { index: 7, error: 0x1d000000 }`. Turning that into
"you set weights too early (SettingWeightsTooFast); the next window opens at block N" means reading pallet source,
querying half a dozen storage items and doing block arithmetic by hand. Discord help channels are full of these
questions, and existing tools in this hackathon mostly score subnet *health* or simulate consensus; none
explains a single neuron's failure.

## Product
A one-dependency Python CLI, library and GitHub Action:
* `taotrace why` — diagnoses one neuron: registration, immunity left, next accepted `set_weights` block,
  commit-reveal and version-key requirements, prune risk, axon.
* `taotrace decode / scan` — finds failed extrinsics in blocks and decodes them against the live runtime's
  error table (472 errors, 210 in SubtensorModule), with a plain-language cause and fix for the common ones.
* Stable exit codes and JSON, so it drops into CI, cron, Grafana or alerting without glue.
* Read-only by design: no wallet, no keys, no signing.

## Who uses it
1. **Validators and miners** (hundreds of operators across 128+ subnets) — first stop when something breaks.
2. **Subnet owners** — link `taotrace why` in their README to cut repeated support questions.
3. **Infra teams** — the GitHub Action as a free scheduled health check for their own hotkeys.

## Go-to-market
* Open source (MIT), installable from GitHub now; publish to PyPI after the hackathon.
* Distribution: post decoded real-world failures in subnet Discord help channels, PRs adding a
  "Troubleshooting with TaoTrace" section to popular subnet templates, a short guide on the Bittensor docs
  community pages.
* Sustainability: free CLI forever. Optional hosted alerts (watch a list of hotkeys, Telegram/Discord
  notifications) for operators who do not want to run cron — priced per watched hotkey.

## Roadmap
* v0.2: `taotrace watch` (long-running alerts), richer hints for staking/alpha-pool errors.
* v0.3: decode by extrinsic hash via an indexer, testnet-first workflow for new subnet developers.
* v1.0: PyPI release, bittensor SDK plugin so `btcli` failures print the TaoTrace explanation inline.
