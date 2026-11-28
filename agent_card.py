"""ERC-8004 / CIS-8004 Agent Card for the Verified Forecaster.

The Agent Card is the agent's public identity document: name, what it
does, what it costs, and how to check that it is really registered.
When the agent is registered in the Concordium Agent Registry, the
card's canonical hash (metadata_hash) is recorded on-chain; anyone can
recompute the hash from the published card and compare it with the
on-chain value to prove the card they are reading is the registered
one. That is the whole point of the card: it turns "trust me" into
"check the hash".

Honesty rules in this module:
- did, concordium account and token id are None until registration
  really happens. The card says so explicitly instead of inventing
  values.
- The hash is computed over the card WITHOUT the metadataHash field
  itself (hashing a field that contains its own hash is impossible),
  using canonical JSON: keys sorted, no whitespace, UTF-8.

Spec references:
- CIS-8004: https://proposals.concordium.com/CIS/cis-8004.html
- ERC-8004 (EVM counterpart): the Concordium registry is compatible;
  the canonical EVM testnet Identity registry is
  0x8004A818BFB912233c491871b3d84c89A494BD9e.
"""

import hashlib
import json

CARD_VERSION = "0.1"
REGISTRY_NAME = "CIS-8004 Concordium Agent Registry (testnet)"
REGISTRY_DAPP = "https://agent-registry.concordium.com"
EVM_TESTNET_IDENTITY = "0x8004A818BFB912233c491871b3d84c89A494BD9e"


def canonical_json(obj) -> str:
    """Canonical JSON: sorted keys, no whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def metadata_hash(card_without_hash: dict) -> str:
    """SHA-256 hex of the canonical JSON of the card (hash field excluded)."""
    return hashlib.sha256(canonical_json(card_without_hash).encode("utf-8")).hexdigest()


def build_agent_card(cfg) -> dict:
    """Build the agent card from config. Pure function of config."""
    registered = bool(cfg.agent_did and cfg.agent_token_id)
    card = {
        "agentCardVersion": CARD_VERSION,
        "name": cfg.agent_name,
        "description": (
            "An accountable AI forecasting agent. It predicts hourly "
            "Twitch concurrent viewers for a major game launch day as "
            "five quantiles (5%, 25%, 50%, 75%, 95%) per hour, from the "
            "launch's hour-1 print, using a kernel-weighted model over "
            "past big launches. Forecasts are sold per request via x402 "
            "micropayments, and every forecast and payment is written "
            "to a hash-chained audit log."
        ),
        "did": cfg.agent_did,
        "owner": {
            "name": cfg.owner_name,
            "type": "human-verified (pending)",
            "concordiumAccount": cfg.wallet_address,
            "note": (
                "No testnet wallet exists yet, so no Concordium account "
                "is bound. Once the wallet is created and the agent is "
                "registered, this field holds the real account address "
                "and the badge proves a verified human stands behind it."
                if cfg.wallet_address is None
                else "Account bound; registration pending."
            ),
        },
        "services": [
            {
                "type": "forecast",
                "endpoint": "/forecast",
                "method": "POST",
                "input": {
                    "case": "launch case: hour-1 print, comparables, "
                    "unlock notes (same shape as the forecaster's case)",
                    "payment": "x402 payment receipt for this request",
                },
                "output": {
                    "hours": "23 rows, hours 2..24, each with 5 "
                    "quantiles [q05, q25, q50, q75, q95]",
                    "forecastId": "id of the audit-log entry for this forecast",
                },
                "price": {
                    "amount": cfg.price_ccd,
                    "asset": "CCD",
                    "network": "concordium-testnet",
                },
            },
            {
                "type": "audit-trail",
                "endpoint": "/audit",
                "method": "GET",
                "output": "hash-chained JSONL log of every forecast served "
                "and payment received",
            },
        ],
        "verification": {
            "registry": REGISTRY_NAME,
            "registryDapp": REGISTRY_DAPP,
            "evmTestnetIdentity": EVM_TESTNET_IDENTITY,
            "status": "registered" if registered else "not-registered",
            "agentTokenId": cfg.agent_token_id,
            "badge": (
                "Verified by Concordium"
                if registered
                else "Verified by Concordium — pending registration"
            ),
            "note": (
                "The badge is a CIS-2 token issued when the agent is "
                "registered and its card hash is recorded on-chain. It "
                "does NOT mean endorsement — it means a verified human "
                "is accountable for this agent."
                if not registered
                else "Badge issued; verify the hash against the on-chain "
                "metadata_hash."
            ),
        },
        "capabilities": [
            "twitch-viewership-forecast",
            "x402-micropayments",
            "hash-chained-audit-trail",
        ],
    }
    # Hash the card without the hash field, then attach the hash.
    digest = metadata_hash(card)
    card["verification"]["metadataHash"] = digest
    return card


def validate_agent_card(card: dict) -> bool:
    """Recompute the metadata hash and compare it with the card's own.

    Returns True only if the stored hash matches the card content.
    This is exactly the check a buyer (or the MCP check_agent tool)
    performs before paying.
    """
    try:
        stored = card["verification"]["metadataHash"]
        stripped = json.loads(canonical_json(card))
        del stripped["verification"]["metadataHash"]
        return metadata_hash(stripped) == stored
    except (KeyError, TypeError, ValueError):
        return False
