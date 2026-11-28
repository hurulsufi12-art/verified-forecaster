"""Verified Forecaster agent service (standard library only).

Endpoints:
    GET  /                              service info
    GET  /health                         liveness
    GET  /.well-known/agent-card.json    the ERC-8004/CIS-8004 Agent Card
    GET  /agent-card                     same card
    GET  /verify                         registration/badge status
    POST /pay/demo                       mint a demo x402 receipt (demo only)
    POST /forecast                       {case, payment} -> forecast (402
                                         without a valid receipt)
    GET  /forecast/demo                  demo forecast (demo mode only;
                                         payment waived, still audited)
    GET  /audit                          audit-log entries (?limit=N)
    GET  /audit/verify                   hash-chain verification result

Run:  python3 server.py            (demo mode, port 8080)
      VF_DEMO_MODE=0 VF_PORT=8080 python3 server.py   (live mode — needs
      VF_WALLET_ADDRESS; live payment/registration paths are not yet
      wired, see README)
"""

import json
import os
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_card as agent_card_mod
import audit as audit_mod
import forecaster
import registry as registry_mod
import x402 as x402_mod
from config import Config, WalletNotConfigured

BASE_DIR = Path(__file__).resolve().parent


def load_demo_case(cfg: Config) -> dict:
    """Load the demo case, or fall back to the bundled demo case file."""
    path = Path(cfg.demo_case)
    if not path.is_absolute():
        path = BASE_DIR / path
    return json.loads(path.read_text(encoding="utf-8"))


class Service:
    """The service state: config, card, audit log, used receipts."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.card = agent_card_mod.build_agent_card(cfg)
        self.audit = audit_mod.AuditLog(
            cfg.audit_log if os.path.isabs(cfg.audit_log)
            else str(BASE_DIR / cfg.audit_log)
        )
        self.audit.append("service_started", {
            "agent": cfg.agent_name,
            "demoMode": cfg.demo_mode,
            "priceCCD": cfg.price_ccd,
        })

    def serve_forecast(self, case: dict, payment: dict | None,
                       payer: str | None = None) -> dict:
        """Verify payment, run the forecast, audit both, return result."""
        receipt = x402_mod.verify_receipt(self.cfg, payment, self.audit.used_receipts) \
            if payment is not None else None
        if receipt is None:
            raise x402_mod.PaymentRequired(x402_mod.build_challenge(self.cfg))
        forecast_id = str(uuid.uuid4())
        self.audit.append("payment_received", {
            "receiptId": receipt.get("receiptId"),
            "amount": receipt.get("amount"),
            "asset": receipt.get("asset"),
            "network": receipt.get("network"),
            "payer": receipt.get("payer") or payer,
            "demo": bool(receipt.get("demo")),
            "forecastId": forecast_id,
        })
        forecast = forecaster.forecast_case(case)
        self.audit.append("forecast_served", {
            "forecastId": forecast_id,
            "hour1": forecaster.hour1_print(case),
            "demo": bool(receipt.get("demo")),
        })
        return {"forecastId": forecast_id, "forecast": forecast,
                "payment": {"receiptId": receipt.get("receiptId"),
                            "demo": bool(receipt.get("demo"))}}


class Handler(BaseHTTPRequestHandler):
    service: Service  # set on the server object
    protocol_version = "HTTP/1.1"

    # -- helpers ------------------------------------------------------
    def _send_json(self, status: int, obj: dict) -> None:
        body = json.dumps(obj, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {"_parse_error": True}

    def log_message(self, fmt, *args):  # keep stdout clean
        pass

    # -- routes -------------------------------------------------------
    def do_GET(self):
        svc = self.server.service
        cfg = svc.cfg
        path = self.path.split("?", 1)[0]
        query = {}
        if "?" in self.path:
            for part in self.path.split("?", 1)[1].split("&"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    query[k] = v
        if path == "/":
            self._send_json(200, {
                "service": cfg.agent_name,
                "description": "Accountable AI forecasting agent on "
                "Concordium testnet (demo mode)" if cfg.demo_mode else
                "Accountable AI forecasting agent on Concordium testnet",
                "demoMode": cfg.demo_mode,
                "endpoints": {
                    "agentCard": "/.well-known/agent-card.json",
                    "verify": "/verify",
                    "forecast": "POST /forecast {case, payment}",
                    "demoForecast": "GET /forecast/demo",
                    "demoPay": "POST /pay/demo",
                    "audit": "/audit",
                    "auditVerify": "/audit/verify",
                },
            })
        elif path == "/health":
            self._send_json(200, {"ok": True, "demoMode": cfg.demo_mode})
        elif path in ("/.well-known/agent-card.json", "/agent-card"):
            self._send_json(200, svc.card)
        elif path == "/verify":
            status = registry_mod.verification_status(cfg, svc.card)
            status["cardValid"] = agent_card_mod.validate_agent_card(svc.card)
            self._send_json(200, status)
        elif path == "/forecast/demo":
            if not cfg.demo_mode:
                self._send_json(403, {"error": "demo endpoint is disabled "
                                        "in live mode"})
                return
            case = load_demo_case(cfg)
            result = svc.serve_forecast(
                case,
                x402_mod.mint_demo_receipt(cfg, payer="demo-buyer"),
                payer="demo-buyer",
            )
            result["demo"] = True
            result["note"] = (
                "Demo forecast: payment waived in demo mode (a demo "
                "receipt was minted server-side and audited). The "
                "hour-1 print in the demo case is illustrative, not a "
                "measured value; the forecast uses the embedded fallback "
                "table fitted on 37 real launch days."
            )
            self._send_json(200, result)
        elif path == "/audit":
            entries = svc.audit.entries()
            limit = query.get("limit")
            if limit:
                try:
                    entries = entries[-int(limit):]
                except ValueError:
                    pass
            self._send_json(200, {"entries": entries, "count": len(entries)})
        elif path == "/audit/verify":
            self._send_json(200, svc.audit.verify_chain())
        else:
            self._send_json(404, {"error": "not found", "path": path})

    def do_POST(self):
        svc = self.server.service
        cfg = svc.cfg
        path = self.path.split("?", 1)[0]
        body = self._read_json()
        if body.get("_parse_error"):
            self._send_json(400, {"error": "invalid JSON body"})
            return
        if path == "/pay/demo":
            if not cfg.demo_mode:
                self._send_json(403, {"error": "demo payments are disabled "
                                        "in live mode"})
                return
            receipt = x402_mod.mint_demo_receipt(
                cfg, payer=body.get("payer", "demo-buyer"))
            self._send_json(200, {"receipt": receipt})
            return
        if path == "/forecast":
            case = body.get("case")
            if not isinstance(case, dict):
                self._send_json(400, {
                    "error": "body must be {case: {...}, payment: {...}}",
                    "hint": "case is a launch case: hour-1 print, "
                    "comparables, unlock notes",
                })
                return
            try:
                result = svc.serve_forecast(
                    case, body.get("payment"),
                    payer=body.get("payer"))
            except x402_mod.PaymentRequired as exc:
                self._send_json(402, exc.challenge)
                return
            except (ValueError, NotImplementedError) as exc:
                self._send_json(402, {
                    "error": str(exc),
                    "challenge": x402_mod.build_challenge(cfg),
                })
                return
            self._send_json(200, result)
            return
        self._send_json(404, {"error": "not found", "path": path})


def main() -> None:
    cfg = Config()
    if cfg.live_mode:
        try:
            cfg.require_wallet()
        except WalletNotConfigured as exc:
            print(f"cannot start in live mode: {exc}", file=sys.stderr)
            raise SystemExit(2)
    service = Service(cfg)
    server = ThreadingHTTPServer((cfg.host, cfg.port), Handler)
    server.service = service
    print(f"{cfg.agent_name} listening on http://{cfg.host}:{cfg.port} "
          f"({'demo mode' if cfg.demo_mode else 'LIVE mode'})")
    print(f"Agent card: http://{cfg.host}:{cfg.port}/.well-known/agent-card.json")
    print(f"Audit log: {service.audit.path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")


if __name__ == "__main__":
    main()
