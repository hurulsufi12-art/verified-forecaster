"""Configuration for the Verified Forecaster agent service.

Everything is read from environment variables so the same code runs in
demo mode (no wallet, no chain) and in live mode (testnet wallet
configured). No secrets, addresses or keys are hardcoded anywhere:
in live mode they come from the environment, and in demo mode they
are simply absent.

Environment variables:
    VF_PORT            HTTP port (default 8080)
    VF_HOST            bind host (default 127.0.0.1)
    VF_DEMO_MODE       "1" (default) = demo mode, "0" = live mode
    VF_PRICE_CCD       price of one forecast in CCD (default "1")
    VF_AUDIT_LOG       audit log path (default audit/audit.jsonl)
    VF_DEMO_SECRET     HMAC secret for demo receipts (default: a random
                       per-process secret — demo receipts then only work
                       while this process runs; set it explicitly to
                       keep receipts valid across restarts)
    VF_DEMO_CASE       path to a case JSON used by GET /forecast/demo
                       (default demo_case.json)
    VF_AGENT_NAME      agent display name (default "Verified Forecaster")
    VF_OWNER_NAME      name of the human behind the agent
                       (default "Abhi Husushi")
    VF_WALLET_ADDRESS  Concordium testnet account address of the owner.
                       MUST be set for live mode; never invent one.
    VF_AGENT_DID       did:ccd of the registered agent (live mode only,
                       set after registration)
    VF_AGENT_TOKEN_ID  CIS-8004 AgentTokenId, 8 bytes hex (live mode
                       only, set after registration)
"""

import os
import secrets


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, "1" if default else "0").strip() not in (
        "", "0", "false", "no",
    )


class Config:
    def __init__(self) -> None:
        self.host = os.environ.get("VF_HOST", "127.0.0.1")
        self.port = int(os.environ.get("VF_PORT", "8080"))
        self.demo_mode = _env_bool("VF_DEMO_MODE", True)
        self.price_ccd = os.environ.get("VF_PRICE_CCD", "1")
        self.audit_log = os.environ.get("VF_AUDIT_LOG", "audit/audit.jsonl")
        self.demo_secret = os.environ.get("VF_DEMO_SECRET") or secrets.token_hex(32)
        self.demo_case = os.environ.get("VF_DEMO_CASE", "demo_case.json")
        self.agent_name = os.environ.get("VF_AGENT_NAME", "Verified Forecaster")
        self.owner_name = os.environ.get("VF_OWNER_NAME", "Abhi Husushi")
        # Live-mode identity. All None until a real testnet wallet exists
        # and the agent is actually registered — never fake these.
        self.wallet_address = os.environ.get("VF_WALLET_ADDRESS") or None
        self.agent_did = os.environ.get("VF_AGENT_DID") or None
        self.agent_token_id = os.environ.get("VF_AGENT_TOKEN_ID") or None

    @property
    def live_mode(self) -> bool:
        return not self.demo_mode

    def require_wallet(self) -> str:
        """Return the configured wallet address or raise.

        Every live on-chain action goes through this, so nothing can
        silently pretend to be registered or paid on-chain.
        """
        if self.demo_mode:
            raise WalletNotConfigured(
                "demo mode: no wallet is configured. Set VF_DEMO_MODE=0 "
                "and VF_WALLET_ADDRESS=<real testnet account> to go live."
            )
        if not self.wallet_address:
            raise WalletNotConfigured(
                "live mode but VF_WALLET_ADDRESS is not set. Create a "
                "Concordium testnet wallet first (see README)."
            )
        return self.wallet_address


class WalletNotConfigured(RuntimeError):
    """Raised when an on-chain action is attempted without a wallet."""
