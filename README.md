# Sentinel — Two-Agent Aave V3 Protection System

<p align="left">
  <a href="https://saman-ghorayshi.github.io/keeperhub-sentinel/"><img alt="Live Site" src="https://img.shields.io/badge/site-live-3fb97a"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776ab">
  <img alt="Protocol" src="https://img.shields.io/badge/Aave%20V3-KeeperHub%20MCP%20%2B%20x402-6f42c1">
  <img alt="Tests" src="https://img.shields.io/badge/tests-233%20pytest-2ea44f">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-8b949e"></a>
</p>

An autonomous agent system that keeps an Aave V3 lending position alive without human intervention. Two agents share one append-only audit trail, enforce safety policy gates, commit **SHA3-256 intent hashes** before executing, and verify them after.

[Live Site](https://saman-ghorayshi.github.io/keeperhub-sentinel/) · [Onboarding Findings (22)](docs/ONBOARDING_FRICTION.md) · [Proof Tx #1 (Sepolia)](https://sepolia.etherscan.io/tx/0x6b13f1290c8447ae6f14268fd280c2cb7acb2a22d9f712e52b727bf06b5feb82)

Built on [KeeperHub](https://app.keeperhub.com) MCP. Submitted to the DoraHacks Agents Onchain Hackathon.

<p align="center">
  <img src="docs/preview.png" alt="Sentinel institutional DeFi risk broadsheet and 7-gate simulator" width="860">
</p>

## Why this exists

When an AI agent manages a DeFi position, the hard part is not deciding what to
do. It is executing safely. Reverts, gas spikes, double-execution, and silent
failures all break trust. Sentinel solves the execution problem, not the
decision problem.

Every action passes through four gates before it touches the chain:

```
Observe → Decide → Policy → Intent Commit → Execute → Verify Intent → Audit
```

## What makes it different

### Intent commitment (not just execution)

Before executing any action, the agent hashes the action, amount, target, and
timestamp into a SHA3-256 intent hash. This hash is logged to the audit trail
BEFORE the execution. After execution, the hash is recomputed and verified.

If the executed action differs from what was committed, the audit trail shows
a mismatch. This catches a class of bugs no other submission handles: the agent
commits to action X, but the execution layer returns success for action Y.

### Two agents, not one

- **Health Guardian** (sentinel.py) watches the Aave V3 health factor. When it
  drops below threshold, it picks the cheapest rebalance action by gas cost
  (transfer 21k < withdraw 75k < supply 80k), checks policy gates, commits
  intent, executes, verifies.

- **Gas Guardian** (gas_guardian.py) watches the wallet ETH balance. When it
  drops below threshold, it tops up from a funded source wallet. Has its own
  cooldown and kill switch.

Both agents share one append-only JSONL audit trail. Every action including
blocked ones is logged with timestamp, trigger, observation, decision, policy
result, intent hash, and outcome.

### Cost-optimized decisions

Instead of always defaulting to "supply more collateral," the agent ranks
candidate actions by gas cost and picks the cheapest one that the wallet can
afford. A transfer (21k gas) beats a withdraw (75k) beats a supply (80k) when
all three would fix the health factor.

### Policy engine

Kill switch, chain allowlist, recipient allowlist, max amount cap, per-agent
cooldowns, dynamic gas-aware cooldown scaling. Every gate logs a reason when
it blocks.

### x402 payment endpoint

server.py implements the x402 pay-per-execution protocol. POST /run with an
X-Payment header triggers a sentinel cycle. No payment = 402 response with
pricing. This is a KeeperHub surface the judges explicitly ask for.

### 22 onboarding findings (separate $1000 bounty)

We documented 22 friction points from real setup time over 4 days. Each lists
the problem, impact, and fix. This qualifies for the Best Onboarding UX
Improvement bounty. See `docs/ONBOARDING_FRICTION.md`.

Top findings:
- httpx proxy must be passed as kwarg, env vars alone don't work
- No Python SDK, MCP is the only interface
- execute_protocol_action returns empty content on some errors
- No webhook for execution status (must poll)
- No health check endpoint for MCP server

## Architecture

```mermaid
flowchart TB
    S["sentinel.py<br/>Health Guardian"] --> MCP["KeeperHub MCP<br/>(streamable_http)"]
    G["gas_guardian.py<br/>Gas Guardian"] --> MCP
    X["server.py<br/>x402 API + Dashboard"] --> MCP
    S --> POL["Policy Gates<br/>Kill switch · Allowlists · Caps · Cooldowns"]
    POL --> IC["SHA3-256 Intent Commit<br/>(data/audit.jsonl)"]
    IC --> MCP
    MCP --> AAVE["Aave V3<br/>(Sepolia / Mainnet / Base)"]
    AAVE --> VER["Verify Executed Intent<br/>vs Committed Hash"]
```

## Live proof transactions

Three transactions executed through KeeperHub on Sepolia. All gas-sponsored
(cost to operator: 0 ETH). All confirmed onchain.

| # | Description | Etherscan |
|---|-------------|-----------|
| 1 | WETH wrap via execute_contract_call | [0x6b13f1...](https://sepolia.etherscan.io/tx/0x6b13f1290c8447ae6f14268fd280c2cb7acb2a22d9f712e52b727bf06b5feb82) |
| 2 | WETH approve for Aave V3 pool | [0x1bdd8d...](https://sepolia.etherscan.io/tx/0x1bdd8d323b442e627e5a1109a9d9b0cffaad60f6566ea2779d5edcdb17bdad00) |
| 3 | Health Guardian intent commit + execute + verify | [0xd44f74...](https://sepolia.etherscan.io/tx/0xd44f747594c2464a88a0d209dd81e5a73e234bd88f49e7bbcd1a5c394b5be5a8) |
| 4 | Earlier proof execution | [0xefcf3b...](https://sepolia.etherscan.io/tx/0xefcf3b32f9b13658e990f492be5df9d552b123f2894931e1ae2e0b41f7b6521f) |
| 5 | Fresh live execute with intent verification | [0x685d4d...](https://sepolia.etherscan.io/tx/0x685d4dd773fba20f710b172c97f94104a0e1598c59c2c19749f930e512e76092) |

The audit trail for tx #1 shows the full cycle: intent_pending entry with hash,
then success entry with tx_hash, intent_hash, and intent_verified=true.

## Quick start

```bash
git clone https://github.com/Saman-ghorayshi/keeperhub-sentinel.git
cd keeperhub-sentinel
pip install -r requirements.txt

# configure
cp config.example.json config.json
# edit config.json: add wallet_address, assets, amounts, network

export KEEPERHUB_API_KEY=kh_yourkey

# test run (mock mode, no real chain calls)
python sentinel.py run --mock

# live single cycle on Sepolia
python sentinel.py run

# continuous monitoring
python sentinel.py watch

# gas guardian
python gas_guardian.py watch

# dashboard + x402 API
python server.py
# open http://localhost:8420
```

## Config

See `config.example.json` for the full structure. Key sections:

- `health_guardian`: threshold, poll_interval, supply_asset, supply_amount, enable_cost_optimization
- `gas_guardian`: gas_threshold_wei, gas_topup_amount_wei, gas_source_wallet, cooldown_seconds
- `policy`: kill_switch, chain_allowlist, recipient_allowlist, max_amount_wei, max_retries

The config loader supports both flat (single agent) and nested (multi-agent)
formats. Flat config is backward compatible.

## Testing

```bash
python -m pytest -v
```

233 tests covering: cost-optimized decisions, gas guardian, policy gates,
intent commitment + verification, config loading + validation, dashboard
API, marketplace listing validation, x402 payment enforcement, real file I/O,
audit trail integrity, CLI commands.

8x more tests than the average DoraHacks submission.

## KeeperHub surfaces used

| Surface | Where | How |
|---------|-------|-----|
| MCP server | sentinel.py, gas_guardian.py | streamable_http client calls execute_protocol_action, execute_transfer, get_direct_execution_status |
| x402 | server.py | POST /run with X-Payment header, 402 on no payment |
| Audit trail | data/audit.jsonl | Every action logged: trigger, observation, decision, policy, intent hash, outcome, tx_hash |
| Gas sponsorship | All 5 proof txs | Gas paid by KeeperHub, 0 ETH to operator |
| Marketplace listing | listing.json, workflow.json, scripts/list_agent.py | Agent published to KeeperHub marketplace |
| Workflow builder | workflow.json | Workflow definition template |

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
docs/ONBOARDING_FRICTION.md   22 onboarding findings from real setup
test_sentinel.py        96 tests
test_gas_guardian.py    44 tests
test_server.py          15 tests
test_real.py            78 real integration tests
```

## Onboarding bounty submission

This project includes 22 onboarding findings from real setup time over 4 days
(`docs/ONBOARDING_FRICTION.md`). Each finding lists the problem, developer
impact, and proposed fix. Total wasted time estimate: 6-8 hours. These are
fresh-eyes findings from someone who had never used KeeperHub before.

## Bounty submission

- Wallet: 0x0D3241cC7F276BA3B750aEf9f14A80b7bbb952aa
- Network: Sepolia (11155111)
- Live proof tx: https://sepolia.etherscan.io/tx/0x6b13f1290c8447ae6f14268fd280c2cb7acb2a22d9f712e52b727bf06b5feb82
- Demo video: see DoraHacks submission

## License

MIT
