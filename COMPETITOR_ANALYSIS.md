# COMPETITOR ANALYSIS — Agents Onchain Hackathon
# Updated Aug 2 2026
# Repo: https://github.com/Saman-ghorayshi/keeperhub-sentinel

## LANDSCAPE: 56 repos on GitHub, ~20 serious submissions

## TIER 1 — THE REAL THREATS

### 1. darkty0x/keeperhub-agents-onchain (★2, TypeScript)
- SAME architecture as us: observe → decide → policy → execute → audit
- THREE modes: guardian, event, x402 — we have all three now
- Next.js dashboard (we don't have one)
- Deployed on Railway with live API
- Real Sepolia tx: 0xa1f45ff4...41b3
- 11 test files (we have 68 tests across 2 files)
- Optional LLM integration for decision-making
- Seeded audit trail from SUBMISSION_TX_HASH env var
- Config-driven allowed actions with protocol action types
- Has docs/demo-script.md and docs/go-live.md

WHAT THEY HAVE THAT WE DON'T:
- Web dashboard (Next.js)
- Railway deployment with public URL
- Live Sepolia tx hash
- Demo script doc
- Per-action config (allowedActions array with kind, maxAmount, tokenAddress)

WHAT WE HAVE THAT THEY DON'T:
- Gas-aware dynamic cooldown
- Python (different stack — could be + or -)
- Simpler codebase (fewer files, easier to review)

### 2. pranay123-stack/guardian-keeperhub (★0, JavaScript/Solidity)
- REAL verified rescue: HF 1.0714 → 1.5714 on Sepolia
- Custom Solidity contract (MockLendingPosition) deployed on Sepolia
- Event-driven via blockchain HealthCritical event
- Workflow JSON with 8 nodes, all succeeded in 16.4s
- Forge tests with fuzz suites
- KeeperHub marketplace listing ($0.02 USDC/call)
- 17 platform feedback findings (onboarding bounty contender)
- Full submission doc with tx hash, block, status
- Scripts: render-audit.mjs, ui-server.mjs, deploy.sh
- Claim: "reacts in same block your position turns risky"

WHAT THEY HAVE THAT WE DON'T:
- REAL verified rescue tx with before/after HF
- Custom Solidity contract on Sepolia
- KeeperHub marketplace listing (paid agent)
- Foundry tests with fuzz
- Event-trigger via onchain HealthCritical event (not just polling)
- Demo video script
- 17 onboarding friction findings

### 3. OkeyAmy/assay-keeperhub (★0, TypeScript/Solidity)
- 152 tests (117 TS + 35 Solidity with fuzz)
- Unique angle: proof of execution — commits intent onchain BEFORE KeeperHub executes, then reconciles
- Hash-chained pass/fail receipt written onchain
- "pnpm gauntlet" — 10 second product demo
- Reads chain state through DIFFERENT providers for verification
- This is a meta-agent — it verifies other agents

WHAT THEY HAVE THAT WE DON'T:
- 152 tests (vs our 68)
- Onchain intent commitment (pre-execution)
- Cross-provider verification
- Hash-chained receipts onchain
- A completely unique angle (not just "another guardian")

### 4. Muhammedzidris/backstop (★0, JavaScript)
- TWO agents: Gas Guardian + DCA/Liquidation Guardian
- OpenClaw plugin (reusable tool for other devs)
- Smart: compares repay vs supply cost, picks cheaper
- Dual hackathon entry (ETHGlobal + DoraHacks)
- Gas Guardian tops up wallets before they run out

WHAT THEY HAVE THAT WE DON'T:
- Multiple agent types (not just one)
- Cost-optimized decision (repay vs supply, picks cheaper)
- OpenClaw plugin for reuse
- Gas Guardian (wallet topup)

### 5. Lukeknow0/keeperhub-agent-starter-doctor (★0, TypeScript)
- Safety-first starter kit
- Human-confirmed execution path
- Diagnostic "Doctor" tool
- Pre-event provenance (tag pre-event-rehearsal)
- Targets onboarding bounty specifically

### 6. MrLyric/lari-moneymaker (★0, Python)
- Hermes Agent running autonomously on Windows
- Finds paid work on agent marketplaces and bids automatically
- Moves earnings onchain via KeeperHub
- Very creative angle — agent that earns money for itself

## TIER 2 — MINIMAL SUBMISSIONS
~10-15 repos with basic README and minimal code, no live tx.

## TIER 3 — DUPLICATES/EMPTY
~20 repos with just a README or fork.

## WHERE WE STAND

Our agent (keeperhub-sentinel):
✅ observe → decide → policy → execute → audit pipeline
✅ Guardian, event, x402 modes
✅ Kill switch, cooldown, chain allowlist, amount limits, recipient allowlist
✅ Gas-aware dynamic cooldown (UNIQUE — no competitor has this)
✅ Execution status polling
✅ 68 tests (more than darkty0x, less than Assay's 152)
✅ Append-only JSONL audit trail
✅ Python (darkty0x is TS, pranay is JS — different stack is fine)
❌ NO live Sepolia tx (critical gap)
❌ NO web dashboard
❌ NO deployment URL
❌ NO demo video
❌ NO marketplace listing
❌ NO onboarding bounty PR
❌ NO custom contract (pranay deployed his own)
❌ NO onchain intent commitment (Assay's unique feature)
❌ NO multi-agent (Backstop has 2, we have 1)
❌ NO cost-optimized decision (Backstop picks repay vs supply)

## WHAT WOULD MAKE US WIN

To beat the field, we need our unique edge PLUS table stakes:

### TABLE STAKES (must have to compete):
1. Real Sepolia tx hash ✗
2. Demo video ✗
3. DoraHacks BUIDL submission ✗
4. README that tells a story ✗ (we have a good one)

### OUR UNIQUE EDGES (amplify these):
1. Gas-aware dynamic cooldown — NO competitor does this
2. Python stack — simpler, more readable, accessible to more devs
3. Policy layer with 5 enforcement points — most have 3-4

### TO LEAPFROG:
1. Add a second agent type (like Backstop's gas guardian)
2. Add cost-optimized decision (compare actions, pick cheapest)
3. Add onchain intent commitment (like Assay, but simpler)
4. Get a real Sepolia tx with before/after HF in the same block
5. Write onboarding findings (for the $500 bounty)
6. Deploy to Railway (or similar) with a public URL
7. Make a demo video (REAL screen capture, per Samsha's rule)
8. List on KeeperHub marketplace

## PRIORITIZED ACTION PLAN

### Critical (do first — without these, nothing else matters):
1. Get real Sepolia tx (supply collateral, show HF change)
2. Record demo video (Win+Alt+R, 2-3 min, real screen capture)
3. Submit BUIDL on DoraHacks

### High value (maximizes prize chances):
4. Add marketplace listing on KeeperHub
5. Write onboarding findings (17 like pranay, for $500 bounty)
6. Add a web status endpoint (can use our server.py)
7. Deploy somewhere public (Railway/Render/Fly)

### Nice to have (if time permits):
8. Add cost-optimized decision (compare supply vs repay)
9. Add gas guardian agent (wallet topup)
10. Add onchain intent commitment

## JUDGING CRITERIA (KeeperHub hackathon):
- Innovation (how novel is the agent?)
- Execution quality (does it work? real tx?)
- Use of KeeperHub (how many features used? MCP? marketplace? workflows?)
- Code quality (tests, docs, clean code)
- Demo/video quality

## CONFIDENCE ASSESSMENT
- Grand Prize ($2K): LOW — darkty0x and pranay are ahead with live txs
- Onboarding Bounty ($500): MEDIUM — we can write good findings
- Best New Agent: LOW-MEDIUM — gas-aware is unique but no live tx yet
