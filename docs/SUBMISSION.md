# Submission — DoraHacks Agents Onchain

Project: Sentinel — Aave V3 Wallet Survival Agent
Team: Saman Ghorayshi
Wallet: 0x0D3241cC7F276BA3B750aEf9f14A80b7bbb952aa
Network: Sepolia (11155111)
Repo: github.com/Saman-ghorayshi/keeperhub-sentinel

## What we built

Two-agent system that keeps an Aave V3 position alive without manual intervention.

1. Health Guardian (sentinel.py) — monitors health factor via KeeperHub MCP.
   When HF drops below threshold, it picks the cheapest action by gas cost
   (transfer 21k gas < withdraw 75k < supply 80k), checks policy gates, commits
   an intent hash to the audit trail, executes, and verifies the hash after.

2. Gas Guardian (gas_guardian.py) — monitors wallet ETH balance. When it drops
   below a configurable threshold, it tops up from a funded source wallet. Has
   its own cooldown and kill switch.

Both agents share an append-only JSONL audit trail. Every action — including
blocked ones — is logged with timestamp, trigger, observation, decision,
policy result, intent hash, and outcome.

A web dashboard (dashboard.html + server.py GET /api/status) renders live
status: health factor gauge, position summary, agent states, recent audit
entries, and a link to the proof transaction on Etherscan.

## What makes it competitive

- Multi-agent, not single-script: two agents with separate concerns and
  configs, sharing one audit trail
- Intent commitment: hash the action BEFORE executing, verify AFTER. Detects
  mismatches where the executed action differs from what was committed
- Cost-optimized decisions: ranks candidate actions by gas cost instead of
  always defaulting to supply
- Policy engine: kill switch, chain allowlist, recipient allowlist, max amount
  cap, per-agent cooldowns
- 132 tests covering all logic paths
- 21 onboarding findings from real setup — honest friction report for the
  KeeperHub team

## How to run

See README.md. Quick version:

```bash
pip install -r requirements.txt
cp config.example.json config.json
# edit config.json with your wallet + assets
export KEEPERHUB_API_KEY=kh_yourkey
python sentinel.py --mock --once     # test run
python sentinel.py --once            # live Sepolia run
python gas_guardian.py --watch        # continuous gas monitoring
python server.py                      # dashboard on :8420
```

## What the judges should see

1. Code quality: 132 tests pass, clean separation, no dead code
2. The audit trail in data/audit.jsonl after a live run — every action logged
3. The dashboard at /api/status showing live HF and agent states
4. docs/ONBOARDING_FRICTION.md — honest onboarding report
5. config.example.json — multi-agent config structure

## Checklist before submitting

- [ ] Get Sepolia ETH from faucet
- [ ] Run `python sentinel.py --once` on Sepolia (no --mock)
- [ ] Confirm a real tx hash in the audit trail
- [ ] Run `python gas_guardian.py --once` on Sepolia (no --mock)
- [ ] Confirm gas topup worked
- [ ] Screenshot dashboard with live data
- [ ] Record 2-min demo video walking through: config → run → dashboard → audit
- [ ] Push to GitHub
- [ ] Submit on DoraHacks
- [ ] Add demo video link to DoraHacks submission
- [ ] Add repo link to DoraHacks submission
