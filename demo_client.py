"""Demo buyer agent for the Verified Forecaster.

Plays the full end-to-end flow a buyer agent would run before paying:
  1. Fetch the Agent Card and validate its metadata hash.
  2. Check /verify (registration + badge status).
  3. Request a forecast WITHOUT payment -> expect HTTP 402 + challenge.
  4. Pay (demo mode: mint a demo receipt at /pay/demo).
  5. Request the forecast again WITH the receipt -> 200 + forecast.
  6. Fetch the audit log and confirm the payment + forecast entries.
  7. Try replaying the same receipt -> expect rejection (402).

Usage (server running in another terminal):
    python3 server.py
    python3 demo_client.py            # defaults to http://127.0.0.1:8080
    python3 demo_client.py http://127.0.0.1:8080
"""

import json
import sys
import urllib.request
import urllib.error

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8080"


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def main():
    print(f"== Verified Forecaster demo buyer -> {BASE}\n")

    status, card = call("GET", "/.well-known/agent-card.json")
    assert status == 200, f"agent card fetch failed: {status}"
    print(f"1. Agent Card: {card['name']} (v{card['agentCardVersion']})")
    print(f"   DID: {card['did']}")
    print(f"   metadataHash: {card['verification']['metadataHash'][:16]}...")
    print(f"   badge: {card['verification']['badge']}")

    status, verify = call("GET", "/verify")
    assert status == 200, f"verify failed: {status}"
    print(f"2. /verify: registered={verify['registered']}, "
          f"cardValid={verify['cardValid']}, badge={verify['badge']}")
    assert verify["cardValid"] is True, "card hash does not validate!"

    case = json.load(open("demo_case.json"))
    status, challenge = call("POST", "/forecast", {"case": case})
    assert status == 402, f"expected 402 without payment, got {status}"
    print(f"3. Unpaid forecast -> HTTP {status} (x402 challenge): "
          f"{challenge['price']['amount']} {challenge['price']['asset']} "
          f"on {challenge['price']['network']}")

    status, pay = call("POST", "/pay/demo", {"payer": "demo-buyer-agent"})
    assert status == 200, f"demo pay failed: {status}"
    receipt = pay["receipt"]
    print(f"4. Paid (demo receipt {receipt['receiptId'][:8]}..., "
          f"demo={receipt['demo']})")

    status, result = call("POST", "/forecast",
                          {"case": case, "payment": receipt,
                           "payer": "demo-buyer-agent"})
    assert status == 200, f"paid forecast failed: {status} {result}"
    hours = result["forecast"]["hours"]
    print(f"5. Forecast received (id {result['forecastId'][:8]}...): "
          f"{len(hours)} hourly rows")
    for row in (hours[0], hours[11], hours[-1]):
        print(f"   hour {row['hour']:>2}: q05={row['q'][0]:>10} "
              f"q50={row['q'][2]:>10} q95={row['q'][4]:>10}")

    status, replay = call("POST", "/forecast",
                          {"case": case, "payment": receipt})
    assert status == 402, f"replayed receipt should be rejected, got {status}"
    print(f"6. Receipt replay -> HTTP {status} (rejected, as it should be)")

    status, audit = call("GET", "/audit?limit=3")
    assert status == 200, f"audit fetch failed: {status}"
    print(f"7. Audit log: {audit['count']} entries total; latest:")
    for e in audit["entries"]:
        print(f"   #{e['seq']} {e['type']} hash={e['hash'][:12]}...")
    status, chain = call("GET", "/audit/verify")
    assert status == 200 and chain["ok"], f"audit chain broken: {chain}"
    print(f"   chain verification: ok ({chain['checked']} entries checked)")

    print("\nDemo complete: card validated, 402 enforced, paid forecast "
          "served, replay rejected, audit trail intact.")


if __name__ == "__main__":
    main()
