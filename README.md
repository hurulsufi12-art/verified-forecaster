# Verified Forecaster

An accountable AI forecasting agent for the **Encode Club Concordium
Trusted Agents Hackathon**. It takes a working Twitch viewership
forecaster — a program that predicts hourly concurrent viewers for a
major game launch day (GTA VI, 19 Nov 2026) as 5 quantiles per hour,
validated against past major game launches — and makes it trustworthy:

- the agent registers in the **Concordium Agent Registry (CIS-8004)**
  with a **CIS-8004 / ERC-8004 Agent Card** and a **"Verified by
  Concordium" badge**, so buyers know a verified human stands behind it;
- it serves forecasts to other agents and users via **x402
  micropayments** (1 CCD per forecast on Concordium testnet);
- every forecast and payment leaves an **on-chain-ready audit trail**
  (hash-chained log, in the spirit of EU AI Act Article 12
  record-keeping).

Judging criteria it targets: **depth of integration** (identity +
registry + x402 + accountability, not just registration), **credible
path to production**, **it works** (runnable end-to-end demo), and
**usefulness** (a real forecasting product behind the agent).

## Status

**Demo mode works end-to-end today. Live testnet paths are built but
NOT YET TESTED — no testnet wallet exists yet** (blocked on installing
the Concordium Wallet extension and creating a wallet; see "Going
live"). Nothing in this repo invents a wallet address, a DID, a token
id, or a transaction hash: in demo mode those fields are `null` and
the service says so. Live functions raise `WalletNotConfigured` /
`NotImplementedError` instead of pretending to work.

## Architecture

```
demo buyer ──► GET  /.well-known/agent-card.json   (Agent Card + hash)
             GET  /verify                         (registered? badge?)
             POST /forecast {case}                -> 402 x402 challenge
             POST /pay/demo                       (demo receipt)
             POST /forecast {case, payment}       -> forecast + audit
             GET  /audit  /audit/verify           (hash-chained trail)
```

| File | What it does |
|---|---|
| `forecaster.py` | Forecasting core, adapted from Obhi's own GTA VI Twitch forecaster v2 (kernel-weighted quantiles over past launches; embedded fallback tables). Deterministic, stdlib-only. |
| `agent_card.py` | Builds the ERC-8004/CIS-8004 Agent Card; SHA-256 `metadataHash` over canonical JSON; `validate_agent_card()` recomputes it — the check a buyer runs before paying. |
| `registry.py` | CIS-8004 registry client: builds the registration payload (card hash + optional CIS-8 external reference, e.g. the agent's Solana key). Live `register()` / `setAgentWallet()` are gated on a real wallet. |
| `x402.py` | x402 flow: 402 challenge, receipt minting/verification (demo HMAC receipts in demo mode; live Concordium verification stubbed until the facilitator is confirmed). Receipts are single-use — replays are rejected. |
| `audit.py` | Append-only JSONL audit log, hash-chained (each entry hashes the previous). `verify_chain()` detects any edit, deletion or reordering. |
| `server.py` | stdlib HTTP service (no dependencies). |
| `demo_client.py` | Buyer agent that runs the whole flow and prints each step. |
| `demo_case.json` | Compact demo case (illustrative hour-1 print; see note in the file). |
| `config.py` | All settings from env vars; wallet/DID/token id come only from env, never hardcoded. |

Concordium components used: **Concordium ID** (owner identity behind
the badge — testnet mock ID until mainnet), **Agent Registry +
Verified badge** (CIS-8004, CIS-2 token, card hash on-chain),
**x402 payments** (agent-to-agent micropayments), **accountability**
(hash-chained audit trail). The Agent Registry MCP server
(`check_agent`) is how other agents verify the badge programmatically.

## Run it (demo mode, no wallet needed)

```sh
cd build
python3 server.py            # demo mode on http://127.0.0.1:8080
```

In another terminal:

```sh
python3 demo_client.py       # runs the full buyer flow, prints results
```

Or by hand:

```sh
curl localhost:8080/.well-known/agent-card.json
curl localhost:8080/verify
curl -X POST localhost:8080/forecast -d '{"case": {...}}'   # -> 402
curl -X POST localhost:8080/pay/demo -d '{"payer": "me"}'   # demo receipt
curl -X POST localhost:8080/forecast \
  -d '{"case": {...}, "payment": <receipt from above>}'
curl localhost:8080/forecast/demo     # demo forecast, payment waived
curl localhost:8080/audit/verify      # {"ok": true, ...}
```

To forecast a real case, POST its full case JSON (same shape as the
forecaster's case: `known` hour-1 print, `comparables`, `notes`) — the
bundled `demo_case.json` is only an illustrative fallback-table
example. The kit's real practice cases (e.g. God of War Ragnarök,
hour-1 269,517) work the same way.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Covers: forecast determinism + shape (23 rows, hours 2..24, 5
non-decreasing quantiles), equivalence with the original forecaster
entry on the same case, a real practice case, Agent Card hash
validation + tamper detection, the 402-before-payment flow, demo
payment + replay rejection, audit-chain verification + tamper
detection, and the honest failure of live paths without a wallet.

## Going live (what is still needed — nothing here is faked)

1. **Testnet wallet**: install the Concordium Wallet extension, create
   a wallet, switch to testnet, create a testnet identity (mock IDP),
   create an account, claim 2,000 test CCD from the faucet.
2. **Read the testnet CIS-8004 contract address** from the Agent
   Registry DApp (https://agent-registry.concordium.com) and set it in
   `registry.py` (`TESTNET_CONTRACT_ADDRESS` is deliberately `None`).
3. **Register the agent** via the DApp (or wire `register_agent()` to
   `concordium-client`): record the returned `did:ccd` and 8-byte
   `AgentTokenId`, then set `VF_AGENT_DID` / `VF_AGENT_TOKEN_ID`.
   Optionally link the agent's Solana key as a CIS-8 external
   reference (`externalReference` in the registration payload).
4. **Confirm the setAgentWallet canonical message layout** against
   CIS-8004 (162 bytes, domain tag `CIS-8004/v1/setAgentWallet`, nonce
   from `getAgentWalletNonce`) and implement
   `encode_set_agent_wallet_message()` — it currently raises
   `NotImplementedError` rather than guessing the layout.
5. **Confirm the Concordium x402 facilitator** endpoint + receipt
   format from the workshop/docs, implement
   `verify_concordium_receipt()`, and set `VF_DEMO_MODE=0` with
   `VF_WALLET_ADDRESS` set.
6. **Re-run the demo end-to-end on testnet**, capture the CCDExplorer
   links (registration transaction, badge, a paid forecast), and record
   them for the submission.

## Final submission checklist (closes Wed 9 Dec 2026 23:59 UTC)

- [x] Project + team + idea on Encode Club (Checkpoint 1, done)
- [x] Working service + demo (this repo, demo mode)
- [ ] Public GitHub repo (Obhi creates the repo; push this directory)
- [ ] Live testnet deployment + registration (needs wallet — see above)
- [ ] CCDExplorer link(s): registration tx, badge, paid forecast
- [ ] Demo video ≤ 3 min (buyer checks badge → pays via x402 →
      receives forecast → verifies audit trail)
- [ ] Description + path to production on the Encode project page:
      mainnet (real IDP-verified identity), per-forecast pricing,
      listing on an agent marketplace; the same service, same card,
      same audit trail — only the network and the identity change.

## License

MIT. The forecasting core is adapted from Obhi's own GTA VI Twitch
forecaster (see `forecaster.py` header); the service, Agent Card,
registry client, x402 flow and audit log are original work for this
hackathon.
