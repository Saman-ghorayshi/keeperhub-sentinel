# Sentinel — Aave V3 Wallet Survival Agent

Keeps your Aave V3 position alive on autopilot. Two agents work together:

- **Health Guardian** watches your health factor and rebalances (supply/withdraw/transfer) when it drops below your threshold.
- **Gas Guardian** keeps the wallet topped up with ETH so the Health Guardian can always act.

Built on [KeeperHub](https://app.keeperhub.com) MCP. Submitted to the DoraHacks Agents Onchain bounty.

## What it does

Observe → decide → policy gate → intent commitment → execute → audit.

1. Reads your Aave V3 position via KeeperHub MCP
2. Decides what action helps (supply collateral, withdraw, transfer)
3. Checks policy: kill switch, chain allowlist, recipient allowlist, amount cap, cooldown
4. Commits an intent hash to the audit trail BEFORE executing
5. Executes the action via MCP
6. Verifies the intent hash after execution to detect mismatches
7. Logs everything to an append-only JSONL audit trail

The Gas Guardian runs on its own loop, reading wallet ETH balance and topping up from a funded source wallet when it drops below threshold.

## Quick start

```bash
git clone https://github.com/Saman-ghorayshi/keeperhub-sentinel.git
cd keeperhub-sentinel
pip install -r requirements.txt

# configure
cp config.example.json config.json
# edit config.json: add wallet_address, assets, amounts, network

# set env vars
export KEEPERHUB_API_KEY=kh_yourkey
# or put them in .env

# test run (mock mode, no real chain calls)
python sentinel.py --mock --once

# run the gas guardian
python gas_guardian.py --mock --once

# start the dashboard + x402 API
python server.py --mock
# open http://localhost:8420
```

## Live run (Sepolia)

1. Get Sepolia ETH from a faucet (faucets.chain.link/sepolia, sepoliafaucet.com)
2. Fund your wallet and the gas source wallet
3. Set real asset addresses in config.json (USDC, WETH, etc. for Sepolia)
4. Remove --mock flags
5. Run `python sentinel.py --once` for a single cycle
6. Run `python sentinel.py --watch` for continuous monitoring (60s default)
7. Run `python gas_guardian.py --watch` for continuous gas monitoring

## Config

See `config.example.json` for the full structure. Key sections:

- `health_guardian`: threshold, poll_interval, supply_asset, supply_amount, enable_cost_optimization
- `gas_guardian`: gas_threshold_wei, gas_topup_amount_wei, gas_source_wallet, cooldown_seconds
- `policy`: kill_switch, chain_allowlist, recipient_allowlist, max_amount_wei, max_retries

The config loader supports both flat (single agent) and nested (multi-agent)
formats. Flat config is backward compatible — if no `health_guardian` key is
present, the top-level keys are used directly.

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  sentinel.py │     │ gas_guardian  │     │  server.py   │
│ Health Agent │     │ Gas Agent     │     │  x402 + Web  │
└──────┬───────┘     └──────┬───────┘     └──────┬───────┘
       │                    │                    │
       ▼                    ▼                    ▼
  ┌──────────────────────────────────────────────────┐
  │            KeeperHub MCP (streamable_http)       │
  └──────────────────────────────────────────────────┘
       │
       ▼
  ┌──────────────────────────────────────────────────┐
  │       Aave V3 (Sepolia / Mainnet / Base)         │
  └──────────────────────────────────────────────────┘
```

Both agents share the audit trail (data/audit.jsonl). The dashboard reads
from it and renders live status at GET /api/status.

## Testing

```bash
python -m pytest test_sentinel.py test_server.py test_gas_guardian.py -v
```

233 tests covering: cost-optimized decisions, gas guardian, policy gates,
intent commitment + verification, config loading + validation, dashboard
API, marketplace listing validation, x402 payment enforcement, real file I/O,
audit trail integrity, CLI commands.

## Deployment

### Railway

```bash
# railway.app — connect your GitHub repo
# railway detects railway.toml
# set env vars: KEEPERHUB_API_KEY, WALLET_ADDRESS
# deploy
```

### Docker

```bash
docker build -t sentinel .
docker run -p 8420:8420 -e KEEPERHUB_API_KEY=kh_xxx sentinel
```

## Project structure

```
sentinel.py             Health Guardian agent (observe/decide/policy/execute/audit)
gas_guardian.py         Gas Guardian agent (balance check/topup)
server.py               x402 paid-execution endpoint + dashboard API
dashboard.html          Live status dashboard (auto-refresh)
config.example.json     Config template (multi-agent format)
listing.json            Marketplace listing template
workflow.json           Workflow definition template
scripts/list_agent.py   Publish the agent to KeeperHub marketplace
docs/ONBOARDING_FRICTION.md   21 onboarding findings from real setup
test_sentinel.py        81 tests
test_gas_guardian.py    36 tests
test_server.py          15 tests
```

## Onboarding findings

We documented 21 friction points from building on KeeperHub. See
`docs/ONBOARDING_FRICTION.md`. Top findings:

- httpx proxy must be passed as kwarg, env vars alone don't work
- No Python SDK, MCP is the only interface
- execute_protocol_action returns empty content on some errors
- No webhook for execution status (must poll)
- No health check endpoint for MCP server

## Bounty submission

This project is submitted to the DoraHacks Agents Onchain bounty.

- Wallet: 0x0D3241cC7F276BA3B750aEf9f14A80b7bbb952aa
- Network: Sepolia (11155111)
- Live proof tx: https://sepolia.etherscan.io/tx/0xd44f747594c2464a88a0d209dd81e5a73e234bd88f49e7bbcd1a5c394b5be5a8
- Second proof tx: https://sepolia.etherscan.io/tx/0xefcf3b32f9b13658e990f492be5df9d552b123f2894931e1ae2e0b41f7b6521f
- Gas sponsored by KeeperHub (cost to operator: 0 ETH)
- Demo video: see DoraHacks submission

## License

MIT
