"""x402 micropayments for forecasts.

How x402 works here (the standard pattern): a buyer asks for a forecast
without paying; the service answers HTTP 402 with a payment challenge
(price, asset, network, what the payment buys); the buyer pays and
presents the receipt; the service verifies the receipt and then serves
the forecast. The payment and the forecast are both written to the
audit log, so every sale leaves a trail.

Two verifiers:
- DemoVerifier (demo mode): receipts are minted by POST /pay/demo and
  HMAC-signed with the server's demo secret. This models the whole
  flow end-to-end without a chain. Demo receipts are NOT real payments
  and are labelled as such everywhere they appear.
- ConcordiumVerifier (live mode): verifies a real x402 payment on
  Concordium testnet. NOT YET IMPLEMENTED — the Concordium x402
  facilitator endpoint and the exact receipt format must be confirmed
  from the workshop/docs once a wallet exists (see README). It raises
  WalletNotConfigured / NotImplementedError rather than pretending to
  verify.

A receipt is single-use: the server records every accepted receipt id,
so replaying a receipt for a second forecast is rejected.
"""

import hashlib
import hmac
import json
import time
import uuid

PAYMENT_SCHEME = "x402"
ASSET = "CCD"
NETWORK = "concordium-testnet"


class PaymentRequired(Exception):
    """Raised when a forecast is requested without a valid receipt.

    Carries the 402 challenge the client needs in order to pay.
    """

    def __init__(self, challenge: dict):
        super().__init__("payment required")
        self.challenge = challenge


def build_challenge(cfg, forecast_id: str | None = None) -> dict:
    """The HTTP 402 challenge: what to pay, for what, and how."""
    return {
        "scheme": PAYMENT_SCHEME,
        "error": "payment_required",
        "price": {"amount": cfg.price_ccd, "asset": ASSET, "network": NETWORK},
        "description": "One hourly Twitch viewership forecast (hours 2..24, "
        "5 quantiles/hour) from the Verified Forecaster agent.",
        "payTo": cfg.wallet_address,  # None in demo mode: no real payee yet
        "accepts": [
            {
                "scheme": PAYMENT_SCHEME,
                "network": NETWORK,
                "asset": ASSET,
                "amount": cfg.price_ccd,
                "payTo": cfg.wallet_address,
            }
        ],
        "demo": cfg.demo_mode,
        "demoPayEndpoint": "/pay/demo" if cfg.demo_mode else None,
        "note": (
            "Demo mode: mint a demo receipt at POST /pay/demo (no real "
            "payment). Live mode: pay the amount in CCD to payTo on "
            "Concordium testnet and present the transaction receipt."
            if cfg.demo_mode
            else "Pay the amount in CCD to payTo on Concordium testnet "
            "and present the transaction receipt."
        ),
        "forecastId": forecast_id,
    }


def _sign_receipt(secret: str, payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()


def mint_demo_receipt(cfg, payer: str = "demo-buyer") -> dict:
    """Mint a demo receipt (demo mode only). No real money moves."""
    if not cfg.demo_mode:
        raise RuntimeError("demo receipts are disabled in live mode")
    receipt = {
        "receiptId": str(uuid.uuid4()),
        "scheme": PAYMENT_SCHEME,
        "network": NETWORK,
        "asset": ASSET,
        "amount": cfg.price_ccd,
        "payer": payer,
        "issuedAt": int(time.time()),
        "demo": True,
    }
    receipt["signature"] = _sign_receipt(cfg.demo_secret, receipt)
    return receipt


def verify_demo_receipt(cfg, receipt: dict, used_ids: set) -> dict:
    """Verify a demo receipt: signature, amount, freshness, single-use."""
    if not isinstance(receipt, dict) or receipt.get("demo") is not True:
        raise ValueError("not a demo receipt")
    signature = receipt.get("signature")
    unsigned = {k: v for k, v in receipt.items() if k != "signature"}
    if not signature or not hmac.compare_digest(
        signature, _sign_receipt(cfg.demo_secret, unsigned)
    ):
        raise ValueError("demo receipt signature is invalid")
    if str(receipt.get("amount")) != str(cfg.price_ccd):
        raise ValueError(
            f"demo receipt amount {receipt.get('amount')} != price {cfg.price_ccd}"
        )
    if receipt.get("asset") != ASSET or receipt.get("network") != NETWORK:
        raise ValueError("demo receipt asset/network mismatch")
    if int(time.time()) - int(receipt.get("issuedAt", 0)) > 3600:
        raise ValueError("demo receipt expired (older than 1 hour)")
    if receipt.get("receiptId") in used_ids:
        raise ValueError("demo receipt already used (replay rejected)")
    return receipt


def verify_concordium_receipt(cfg, receipt: dict, used_ids: set) -> dict:
    """Verify a real x402 payment on Concordium testnet. NOT YET TESTED.

    No wallet exists yet, and the Concordium x402 facilitator endpoint
    and receipt format are still to be confirmed from the workshop/docs.
    This raises instead of pretending to verify a payment.
    """
    cfg.require_wallet()
    raise NotImplementedError(
        "live x402 verification is not wired yet: the Concordium x402 "
        "facilitator endpoint and receipt format must be confirmed "
        "once a wallet exists (see README 'Going live' checklist)."
    )


def verify_receipt(cfg, receipt: dict, used_ids: set) -> dict:
    """Verify a receipt with the verifier for the current mode."""
    if cfg.demo_mode:
        return verify_demo_receipt(cfg, receipt, used_ids)
    return verify_concordium_receipt(cfg, receipt, used_ids)
