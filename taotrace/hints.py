"""Plain-language explanations and fixes for the errors Bittensor developers hit most.

The runtime metadata gives every error a name and (sometimes) a one-line doc comment. That is enough for the
name but rarely says what to do. These hints cover the common miner/validator/staking failures; anything else
falls back to the metadata docs. Keyed by error name; `{call}` is filled with the failing call."""
from __future__ import annotations

HINTS: dict[str, tuple[str, str]] = {
    # registration
    "HotKeyNotRegisteredInSubNet": (
        "The hotkey is not a neuron on this subnet (never registered, or already pruned).",
        "Check with `taotrace why --netuid N --hotkey HK`; register with `btcli subnets register --netuid N`."),
    "HotKeyNotRegisteredInNetwork": (
        "The hotkey is not registered on any subnet.",
        "Register it first: `btcli subnets register --netuid N --wallet.hotkey <name>`."),
    "HotKeyAccountNotExists": (
        "The chain has no record of this hotkey.",
        "Check you are using the right wallet/hotkey name and network; register before staking or setting weights."),
    "HotKeyAlreadyRegisteredInSubNet": (
        "This hotkey already holds a UID on the subnet; registering again is rejected.",
        "Nothing to do, or use a fresh hotkey (`btcli wallet new_hotkey`) for a second neuron."),
    "TooManyRegistrationsThisBlock": (
        "The subnet's per-block registration cap is used up.",
        "Retry in the next block; scripts should back off a few blocks instead of resubmitting immediately."),
    "TooManyRegistrationsThisInterval": (
        "The subnet reached its registration target for this adjustment interval.",
        "Wait for the next interval; the burn cost may also rise until then."),
    "SubNetRegistrationDisabled": (
        "Registration is closed on this subnet right now.",
        "Wait until the owner re-enables it, or choose another subnet."),
    "NotEnoughBalanceToStake": (
        "The coldkey's free balance cannot cover the amount (or the registration burn).",
        "Top up the coldkey or lower the amount; `btcli wallet balance` shows free TAO."),
    "NotEnoughBalanceToPaySwapHotKey": (
        "The coldkey cannot pay the hotkey swap fee.", "Top up the coldkey before swapping."),
    "InvalidDifficulty": (
        "The proof-of-work solution does not meet the current difficulty.",
        "Recompute the POW against the latest block, or use burned registration instead."),
    "InvalidSeal": ("The POW seal does not match the block/hotkey it was computed for.",
                    "Recompute the POW with the current block hash and the same hotkey."),
    "InvalidWorkBlock": ("The POW was computed for a block that is too old or in the future.",
                         "Recompute against a recent block and submit promptly."),
    # weights
    "SettingWeightsTooFast": (
        "set_weights came before WeightsSetRateLimit blocks passed since this UID's last update.",
        "Wait for the block `taotrace why` reports as 'next set_weights accepted from', and gate the validator "
        "loop on LastUpdate + WeightsSetRateLimit."),
    "IncorrectWeightVersionKey": (
        "The weights carry an older version key than the subnet requires (outdated validator code).",
        "Upgrade to the subnet's latest validator release; `taotrace why` prints the required key."),
    "WeightVecNotEqualSize": ("The UID list and weight list have different lengths.",
                              "Build both vectors from the same metagraph snapshot."),
    "WeightVecLengthIsLow": (
        "Fewer weights than the subnet's MinAllowedWeights.",
        "Set weights on at least MinAllowedWeights UIDs (query it with `taotrace why`)."),
    "MaxWeightExceeded": (
        "One weight is above the subnet's MaxWeightsLimit after normalisation.",
        "Spread weight over more UIDs or clip before normalising."),
    "DuplicateUids": ("The UID list has duplicates.", "De-duplicate UIDs before calling set_weights."),
    "UidVecContainInvalidOne": ("A UID in the list does not exist on the subnet.",
                                "Refresh the metagraph and drop UIDs >= SubnetworkN."),
    "UidsLengthExceedUidsInSubNet": ("More UIDs than neurons on the subnet.", "Refresh the metagraph."),
    "NeuronNoValidatorPermit": (
        "Only validators with a permit may set non-self weights; this hotkey has none.",
        "Increase stake on the hotkey until it ranks into the permit set, or set weights only on itself."),
    "NotEnoughStakeToSetWeights": (
        "The hotkey's stake is below the minimum needed to set weights.",
        "Add stake (`btcli stake add`) or delegate to an existing validator."),
    "CommitRevealEnabled": (
        "Commit-reveal is on for this subnet; plain set_weights is refused.",
        "Use commit_weights then reveal_weights (recent bittensor SDKs do this automatically when CR is on)."),
    "CommitRevealDisabled": ("commit/reveal was used but commit-reveal is off on this subnet.",
                             "Call set_weights directly."),
    "CommittingWeightsTooFast": ("A new commit came before the commit rate limit passed.",
                                 "Wait for the rate limit window before committing again."),
    "RevealTooEarly": ("The reveal came before the commit's reveal window opened.",
                       "Wait for the reveal epoch (commit-reveal interval) and retry."),
    "ExpiredWeightCommit": ("The commit expired before it was revealed.",
                            "Commit again and reveal inside the next window."),
    "NoWeightsCommitFound": ("No matching commit exists for this reveal.",
                             "Reveal with exactly the uids/weights/salt/version used in the commit."),
    "InvalidRevealCommitHashNotMatch": ("The revealed data does not hash to the committed value.",
                                        "Reveal with the same uids, weights, salt and version key."),
    # staking
    "NotEnoughStake": ("The hotkey has less stake than the operation needs.", "Add stake or lower the amount."),
    "NotEnoughStakeToWithdraw": ("Trying to unstake more than is staked from this coldkey on this hotkey.",
                                 "Check `btcli stake list` and unstake at most that amount."),
    "StakingRateLimitExceeded": ("Too many stake/unstake operations in a short time.",
                                 "Space stake operations out by a few blocks."),
    "AmountTooLow": ("The amount is below the chain's minimum for this operation.",
                     "Use a larger amount (the minimum stake is shown in `btcli`)."),
    "SlippageTooHigh": ("The subnet pool price moved past your slippage limit.",
                        "Retry with a smaller amount or a higher tolerance (`--tolerance`)."),
    "NonAssociatedColdKey": ("This coldkey does not own the hotkey.",
                             "Sign with the coldkey that created the hotkey; `taotrace why` shows the owner."),
    # serving
    "InvalidIpType": ("The axon IP type is not 4 or 6.", "Pass ip_type 4 for IPv4 or 6 for IPv6."),
    "InvalidIpAddress": ("The axon IP is private, zero or malformed.",
                         "Serve a public, routable IP (not 127.0.0.1 or 10.x)."),
    "InvalidPort": ("The axon port is 0.", "Serve on a real open port, e.g. 8091."),
    "ServingRateLimitExceeded": ("serve_axon was called again before the serving rate limit passed.",
                                 "Only re-serve when the IP/port changes; wait a few blocks otherwise."),
    # coldkey swap / subnet owner (seen failing on mainnet)
    "ColdkeySwapClearTooEarly": (
        "The coldkey swap announcement cannot be cleared yet; the announcement delay has not passed.",
        "Wait until the swap announcement's delay has elapsed, then clear it (or let the scheduled swap run)."),
    "MaxAllowedUIdsLessThanCurrentUIds": (
        "The subnet owner tried to set MaxAllowedUids below the number of UIDs already registered.",
        "Choose a value at least SubnetworkN (current neuron count), or let neurons be pruned first."),
    # EVM / contracts
    "ContractReverted": (
        "The smart contract ran but reverted, so its state changes were rolled back.",
        "Dry-run the call to read the revert reason; check arguments, balance and contract preconditions."),
    # transaction-level
    "BadOrigin": ("The call was signed by an account that is not allowed to make it.",
                  "Sign with the right key (coldkey vs hotkey) or the subnet owner key for admin calls."),
    "TxRateLimitExceeded": ("The account sent this kind of transaction too often.",
                            "Back off and retry after the rate-limit window."),
}

GENERIC = ("The runtime rejected {call} with this error.",
           "Read the error docs above; `taotrace why` shows the neuron state that usually explains it.")


def hint_for(error: str, call: str = "the call") -> dict:
    name = error.split(".")[-1] if error else ""
    why, fix = HINTS.get(name) or HINTS.get(error) or GENERIC
    return {"why": why.format(call=call), "fix": fix.format(call=call), "known": name in HINTS}
