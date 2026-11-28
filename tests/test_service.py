"""Tests for the Verified Forecaster service.

Run from build/:  python3 -m unittest discover -s tests -v

Covers what can be tested without a wallet: forecast determinism and
shape, Agent Card hash validation, the x402 402-before-payment flow,
demo payment + replay rejection, and the hash-chained audit log
(including tamper detection). Live on-chain paths are tested only for
their honest failure: they must raise WalletNotConfigured /
NotImplementedError instead of pretending to work.
"""

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent_card as agent_card_mod
import audit as audit_mod
import forecaster
import registry as registry_mod
import server as server_mod
import x402 as x402_mod
from config import Config, WalletNotConfigured

DEMO_CASE = {
    "known": [{"hour": 1, "viewers": 875000}],
    "notes": "Rolling midnight local unlock",
    "comparables": [],
}


def call(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


class ForecasterTests(unittest.TestCase):
    def test_deterministic(self):
        a = forecaster.forecast_case(DEMO_CASE)
        b = forecaster.forecast_case(DEMO_CASE)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_shape_and_monotonicity(self):
        out = forecaster.forecast_case(DEMO_CASE)
        hours = out["hours"]
        self.assertEqual(len(hours), 23)
        self.assertEqual([h["hour"] for h in hours], list(range(2, 25)))
        for h in hours:
            q = h["q"]
            self.assertEqual(len(q), 5)
            for v in q:
                self.assertGreater(v, 0)
                self.assertLessEqual(v, 1e9)
            self.assertEqual(q, sorted(q))

    def test_matches_original_entry(self):
        """Same case through the adapted core and the original entry."""
        sys.path.insert(0, "/home/hatch/workspace/make-fun/"
                        "gta6-twitch-ccu-forecast-01/entry")
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "orig_main",
            "/home/hatch/workspace/make-fun/gta6-twitch-ccu-forecast-01/entry/main.py")
        orig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(orig)
        self.assertEqual(forecaster.forecast_case(DEMO_CASE),
                         orig.forecast_case(DEMO_CASE))

    def test_real_practice_case(self):
        """A real kit practice case forecasts through the service core."""
        path = ("/home/hatch/workspace/make-fun/gta6-twitch-ccu-forecast-01/"
                "gta6-twitch-ccu-forecast-01-kit/input/p02.in")
        case = json.loads(Path(path).read_text())
        out = forecaster.forecast_case(case)
        self.assertEqual(len(out["hours"]), 23)
        # God of War Ragnarok hour-1 269,517; evening peak median ~2x.
        median_peak = max(h["q"][2] for h in out["hours"])
        self.assertGreater(median_peak, 269517)
        self.assertLess(median_peak, 269517 * 4)


class AgentCardTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.card = agent_card_mod.build_agent_card(self.cfg)

    def test_hash_validates(self):
        self.assertTrue(agent_card_mod.validate_agent_card(self.card))

    def test_tamper_detected(self):
        bad = json.loads(json.dumps(self.card))
        bad["services"][0]["price"]["amount"] = "999"
        self.assertFalse(agent_card_mod.validate_agent_card(bad))

    def test_demo_card_has_no_invented_identity(self):
        self.assertIsNone(self.card["did"])
        self.assertIsNone(self.card["owner"]["concordiumAccount"])
        self.assertEqual(self.card["verification"]["status"], "not-registered")


class RegistryTests(unittest.TestCase):
    def test_payload_carries_card_hash(self):
        cfg = Config()
        card = agent_card_mod.build_agent_card(cfg)
        payload = registry_mod.build_registration_payload(card)
        self.assertEqual(payload["metadataHash"],
                         card["verification"]["metadataHash"])

    def test_register_requires_wallet(self):
        cfg = Config()
        card = agent_card_mod.build_agent_card(cfg)
        with self.assertRaises(WalletNotConfigured):
            registry_mod.register_agent(cfg, card)

    def test_set_agent_wallet_message_unimplemented(self):
        with self.assertRaises(NotImplementedError):
            registry_mod.encode_set_agent_wallet_message(b"\x00" * 8,
                                                         b"\x00" * 32, 0)


class X402Tests(unittest.TestCase):
    def test_challenge_shape(self):
        cfg = Config()
        ch = x402_mod.build_challenge(cfg)
        self.assertEqual(ch["price"]["asset"], "CCD")
        self.assertEqual(ch["price"]["network"], "concordium-testnet")
        self.assertEqual(ch["price"]["amount"], cfg.price_ccd)

    def test_demo_receipt_roundtrip_and_replay(self):
        cfg = Config()
        used = set()
        receipt = x402_mod.mint_demo_receipt(cfg)
        x402_mod.verify_receipt(cfg, receipt, used)
        used.add(receipt["receiptId"])
        with self.assertRaises(ValueError):
            x402_mod.verify_receipt(cfg, receipt, used)

    def test_live_receipt_not_faked(self):
        cfg = Config()
        cfg.demo_mode = False
        cfg.wallet_address = "4Nk...fake"  # even WITH an address, no live path
        with self.assertRaises(NotImplementedError):
            x402_mod.verify_receipt(cfg, {"demo": False}, set())


class AuditTests(unittest.TestCase):
    def test_chain_verifies_and_tamper_detected(self):
        with tempfile.TemporaryDirectory() as d:
            log = audit_mod.AuditLog(Path(d) / "a.jsonl")
            log.append("payment_received", {"receiptId": "r1", "amount": "1"})
            log.append("forecast_served", {"forecastId": "f1"})
            self.assertTrue(log.verify_chain()["ok"])
            # Tamper with the stored file.
            lines = (Path(d) / "a.jsonl").read_text().splitlines()
            entry = json.loads(lines[0])
            entry["data"]["amount"] = "999"
            lines[0] = json.dumps(entry)
            (Path(d) / "a.jsonl").write_text("\n".join(lines) + "\n")
            result = audit_mod.AuditLog(Path(d) / "a.jsonl").verify_chain()
            self.assertFalse(result["ok"])


class LiveServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Config()
        cfg.port = 0
        cfg.audit_log = str(Path(cls.tmp.name) / "audit.jsonl")
        cfg.demo_case = str(Path(__file__).resolve().parent.parent
                            / "demo_case.json")
        cls.service = server_mod.Service(cfg)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_mod.Handler)
        cls.httpd.service = cls.service
        cls.thread = threading.Thread(target=cls.httpd.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def test_health_and_card(self):
        status, body = call(self.base, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        status, card = call(self.base, "GET", "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        self.assertTrue(agent_card_mod.validate_agent_card(card))

    def test_verify_endpoint(self):
        status, body = call(self.base, "GET", "/verify")
        self.assertEqual(status, 200)
        self.assertFalse(body["registered"])
        self.assertTrue(body["cardValid"])

    def test_forecast_requires_payment_then_serves(self):
        status, _ = call(self.base, "POST", "/forecast", {"case": DEMO_CASE})
        self.assertEqual(status, 402)
        status, pay = call(self.base, "POST", "/pay/demo",
                           {"payer": "test-buyer"})
        self.assertEqual(status, 200)
        status, result = call(self.base, "POST", "/forecast",
                              {"case": DEMO_CASE, "payment": pay["receipt"]})
        self.assertEqual(status, 200)
        self.assertEqual(len(result["forecast"]["hours"]), 23)

    def test_demo_endpoint_and_audit(self):
        status, result = call(self.base, "GET", "/forecast/demo")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["forecast"]["hours"]), 23)
        status, chain = call(self.base, "GET", "/audit/verify")
        self.assertEqual(status, 200)
        self.assertTrue(chain["ok"])
        self.assertGreaterEqual(chain["checked"], 3)


if __name__ == "__main__":
    unittest.main()
