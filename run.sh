#!/bin/sh
# Run the Verified Forecaster agent service in demo mode.
# Live mode: VF_DEMO_MODE=0 VF_WALLET_ADDRESS=<testnet account> ./run.sh
cd "$(dirname "$0")"
exec python3 server.py
