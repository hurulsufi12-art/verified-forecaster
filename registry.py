"""CIS-8004 Agent Registry client (testnet).

What this module does:
- Builds the registration payload the Agent Registry DApp / API needs:
  agent name, the Agent Card's metadata hash, and an optional CIS-8
  external reference (e.g. the agent's Solana wallet, proving the same
  agent that already operates on another chain).
- Exposes the live actions (register, setAgentWallet) as explicit
  functions that REQUIRE a configured wallet and otherwise raise
  WalletNotConfigured. Nothing here can silently fake a registration.

What this module does NOT do (deliberately):
- It does not submit any transaction and does not talk to any node:
  there is no wallet yet, and no transaction hash, DID or token id may
  be invented. The live submit path is a clearly-marked TODO that
  wires in concordium-client / the DApp once the wallet exists.
- It does not claim a byte layout for the setAgentWallet canonical
  message: the spec fixes a 162-byte canonical message with domain tag
  "CIS-8004/v1/setAgentWallet" and a nonce read from
  getAgentWalletNonce, but the exact field order must be confirmed
  against the spec (https://proposals.concordium.com/CIS/cis-8004.html)
  at deploy time. encode_set_agent_wallet_message() therefore raises
  NotImplementedError until that layout is confirmed — a wrong guess
  would produce signatures the contract rejects, and a silently-wrong
  encoder is worse than an honest stub.

Spec references:
- CIS-8004: https://proposals.concordium.com/CIS/cis-8004.html
- Registry DApp: https://agent-registry.concordium.com
- CIS-2 events: Registered, tags 240-245; AgentTokenId is an 8-byte id.
- CIS-8 External Key Registry: cross-checks external keys via ownerOfKey.
- EVM testnet Identity: 0x8004A818BFB912233c491871b3d84c89A494BD9e
  (mainnet: 0x8004A169FB4a3325136EB29fA0ceB6D2e539a432).
"""

REGISTRY_DAPP = "https://agent-registry.concordium.com"
CIS_8004_SPEC = "https://proposals.concordium.com/CIS/cis-8004.html"
SET_AGENT_WALLET_DOMAIN_TAG = "CIS-8004/v1/setAgentWallet"
SET_AGENT_WALLET_MESSAGE_BYTES = 162
EVM_TESTNET_IDENTITY = "0x8004A818BFB912233c491871b3d84c89A494BD9e"
EVM_MAINNET_IDENTITY = "0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"

# Testnet contract addresses are NOT hardcoded: they must be read from
# the Agent Registry DApp / docs at deploy time. Guessing a contract
# address would send a transaction to the wrong contract.
TESTNET_CONTRACT_ADDRESS = None


def build_registration_payload(agent_card: dict, external_reference: dict | None = None) -> dict:
    """The payload the DApp/API needs to register this agent.

    Pure data — no chain interaction. The metadata hash is the card's
    own hash, so the registry and the published card can never drift
    apart unnoticed.
    """
    payload = {
        "registry": "CIS-8004 Concordium Agent Registry (testnet)",
        "registryDapp": REGISTRY_DAPP,
        "agentName": agent_card["name"],
        "metadataHash": agent_card["verification"]["metadataHash"],
        "agentCard": agent_card,
    }
    if external_reference is not None:
        # CIS-8 external key: {"chain": "solana", "key": "<base58>", ...}.
        # The registry cross-checks ownerOfKey — the external key must
        # belong to the same Concordium account that registers.
        payload["externalReference"] = external_reference
    return payload


def register_agent(cfg, agent_card: dict, external_reference: dict | None = None) -> dict:
    """Register the agent on testnet. NOT YET TESTED — no wallet exists.

    In live mode this will: build the payload, submit the `register`
    transaction with concordium-client (or via the DApp), wait for the
    Registered event, and return {"did", "agentTokenId", "txHash"}.
    Until then it raises WalletNotConfigured.
    """
    cfg.require_wallet()
    # TODO(live): wire concordium-client here; read the testnet contract
    # address from the DApp; submit `register` with the payload from
    # build_registration_payload(); parse the Registered event (tags
    # 240-245) for the 8-byte AgentTokenId and the did:ccd.
    raise NotImplementedError(
        "live registration submit is not wired yet: no testnet wallet "
        "and no confirmed testnet contract address. See README "
        "'Going live' checklist."
    )


def get_agent_wallet_nonce(cfg, agent_token_id: str) -> int:
    """Read the setAgentWallet nonce (getAgentWalletNonce). NOT YET TESTED."""
    cfg.require_wallet()
    raise NotImplementedError(
        "live getAgentWalletNonce call is not wired yet (see README)."
    )


def encode_set_agent_wallet_message(agent_token_id: bytes, new_wallet: bytes,
                                    nonce: int) -> bytes:
    """Canonical 162-byte message for setAgentWallet. NOT YET IMPLEMENTED.

    The spec fixes: domain tag "CIS-8004/v1/setAgentWallet", a 162-byte
    canonical message, and a nonce from getAgentWalletNonce. The exact
    byte layout (field order and encodings) must be confirmed against
    CIS-8004 before this function is implemented — do not guess it.
    """
    raise NotImplementedError(
        "setAgentWallet canonical message layout must be confirmed "
        "against CIS-8004 (see CIS_8004_SPEC) before encoding; "
        "expected 162 bytes, domain tag "
        f"'{SET_AGENT_WALLET_DOMAIN_TAG}', nonce {nonce}."
    )


def verification_status(cfg, agent_card: dict) -> dict:
    """Public verification status: what a buyer checks before paying.

    In demo mode this honestly reports 'not-registered'. After live
    registration it reports the DID, token id and the explorer links
    where the badge can be checked.
    """
    registered = bool(cfg.agent_did and cfg.agent_token_id)
    status = {
        "agent": cfg.agent_name,
        "registered": registered,
        "registry": "CIS-8004 Concordium Agent Registry (testnet)",
        "metadataHash": agent_card["verification"]["metadataHash"],
        "cardValid": None,  # filled in by the caller (validate_agent_card)
        "did": cfg.agent_did,
        "agentTokenId": cfg.agent_token_id,
        "badge": "Verified by Concordium" if registered else "pending",
        "checkVia": [
            REGISTRY_DAPP,
            "Concordium Agent Registry MCP server (check_agent tool)",
            "CCDExplorer (once a transaction exists)",
        ],
    }
    if registered:
        status["explorerNote"] = (
            "Verify: agent is registered and active (not revoked) and "
            "the on-chain metadata_hash matches this card's hash."
        )
    else:
        status["note"] = (
            "Not registered on-chain yet: no testnet wallet exists. "
            "The card hash above is the value that WILL be recorded "
            "on-chain at registration, so buyers can already pin it."
        )
    return status
