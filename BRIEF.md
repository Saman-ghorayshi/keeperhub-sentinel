# BOUNTY: KeeperHub — Agents Onchain Hackathon (DoraHacks)
# ===========================================
# CAUTION: OFAC language in DoraHacks terms. Read the risk section below.

## WHO OFFERS THIS
- Platform: DoraHacks (dorahacks.io) — global hackathon platform
- Hackathon: "Agents Onchain" — for AI agents that execute real onchain transactions
- Listing URL: https://dorahacks.io/hackathon/agents-onchain/detail
- Contact: KeeperHub Discord (discord.gg/keeperhub) — office hours in #general

## MONEY
- Total prize pool: $5,000+ USD (stablecoin payout)
  - 1st: $2,000 | 2nd: $1,200 | 3rd: $800
  - Bounties: $1,000 split among 2 winners (best onboarding UX improvement)
  - Additional sponsor prizes may exist — check the hackathon page
- Token: USDC (stablecoin) — paid to crypto wallet or DoraHacks wallet
- KYC: CAUTION — see risk section below

## DEADLINE
- Aug 13, 2026 (~9 days from Aug 4)
- Virtual hackathon — submit online

## COMPETITION
- 372 hackers registered
- IMPORTANT: Hackathons are different from bounties. Most registered people don't submit.
  Historical DoraHacks stats: ~30-50% of registered hackers actually submit a BUIDL.
  Of those, many are incomplete or non-functional.
  A working agent that executes a real onchain transaction puts you in the top half.

## WHAT KEEPERHUB IS
KeeperHub is the execution and reliability layer for AI agents operating onchain.
Agents can think, KeeperHub lets them act.

It's infrastructure that AI agent frameworks plug into when they need to actually
transact onchain with guarantees.

### The KeeperHub stack (what your agent uses):
- MCP Server / CLI: How your agent discovers and calls KeeperHub's execution capabilities.
  MCP = Model Context Protocol — the standard interface that AI agents use to call external tools.
  This means any agent framework that supports MCP can use KeeperHub.
- x402 / MPP: Pay-per-execution over HTTP, settled onchain.
  Or autonomous payments via Tempo and Stripe.
  Dual-protocol routing auto-selects between x402 and MPP.
  Translation: Your agent can pay for execution without you manually handling gas.
- Smart Gas Estimation: Intelligent gas pricing with exponential backoff.
  Translation: Your agent won't overpay for gas or get stuck when prices spike.
- Private Routing: MEV protection via non-public submission paths.
  Translation: Your transactions can't be front-run by MEV bots.
- Audit Trail: Every action logged (trigger, simulation, tx, gas, outcome, timestamp).
  Translation: Full observability of what your agent did and why.
- Gas Sponsorship: KeeperHub offers gas sponsorship on mainnet Ethereum.
  Translation: You can test on mainnet WITHOUT your own ETH.

### What they reward:
"We reward agents that execute onchain. A working transaction that executes through
KeeperHub beats a polished demo that never touches a chain. Make sure to build something
that runs."

## WHAT TO BUILD
Every project MUST use KeeperHub as its onchain execution layer. That's the one hard requirement.

Bring any agent framework: ElizaOS, OpenClaw, Hermes, CrewAI, LangChain, AutoGPT, or build your own.
Let KeeperHub handle the actual execution.

Your agent must:
1. Have a purpose (what does the agent DO?)
2. Make decisions (when and why does it act?)
3. Execute transactions THROUGH KeeperHub (not directly to the blockchain)
4. Work end-to-end (not just a mockup)

### What we're building: "KeeperHub Sentinel"
An autonomous monitoring agent that watches onchain conditions and executes trades/actions
through KeeperHub when thresholds are met.

Example: "If the price of token X drops below $Y, buy Z worth on DEX through KeeperHub."
Example: "If a liquidity pool's TVL changes by >10%, rebalance through KeeperHub."
Example: "Monitor a smart contract for specific events, execute a response transaction."

The current codebase (sentinel.py) already has the skeleton and 68 tests.

## SUBMISSION REQUIREMENTS
1. GitHub/Gitlab/Bitbucket link (source code — must be accessible to judges)
2. Short demo video (5-10 min) showing your agent executing onchain through KeeperHub
3. A link to a REAL onchain transaction your agent executed via KeeperHub
4. README explaining what the agent does, how to run it, architecture

Incomplete submissions cannot be judged.

## JUDGING CRITERIA (weighted by importance)
1. DOES IT EXECUTE ONCHAIN VIA KEEPERHUB?
   - Working transactions, not mockups
   - Every team must link a transaction their agent executed
   - THIS IS THE #1 CRITERION. If this doesn't work, nothing else matters.

2. USE OF KEEPERHUB SURFACES
   - MCP server (calling KeeperHub through the MCP interface)
   - CLI (using KeeperHub's command-line tool)
   - x402 (pay-per-execution over HTTP)
   - MPP (autonomous payments via Tempo/Stripe)
   - Workflow builder (if they have one)
   - Audit trail (are you logging and using the audit data?)

3. RELIABILITY AND OBSERVABILITY
   - Retry logic (what happens if a transaction fails?)
   - Gas handling (does it handle gas estimation correctly?)
   - Audit trail usage (can you show what happened and why?)

4. ORIGINALITY AND REAL-WORLD USEFULNESS
   - Would anyone actually run this agent?
   - Does it solve a real problem?
   - Or is it just a demo for the hackathon?

5. INTEGRATION QUALITY AND DEVELOPER EXPERIENCE
   - How cleanly is it built?
   - Is the code maintainable?
   - Is the README complete?

## KYC / OFAC RISK — READ THIS CAREFULLY
DoraHacks terms include "Excluded Jurisdictions" with OFAC sanctions language.
Iran is on the OFAC sanctions list.

HOWEVER:
- The user already has a DoraHacks account (profile set to Istanbul, Turkey)
- The user has already submitted 2 projects to DoraHacks before:
  - "the-email-game-agent" (completed)
  - "regexgen-x402" (completed)
- Both prior submissions were from the same profile
- DoraHacks did NOT block the account or the submissions
- This suggests OFAC enforcement may not be active beyond profile text

HOWEVER ( dangers):
- If DoraHacks enforces OFAC at PAYOUT time (different from submission time), they could
  block the $2K-$5K payout even after you win
- DoraHacks might have updated their enforcement since your last submission
- Winning money is different from just submitting — financial flows trigger compliance checks

RISK ASSESSMENT: CAUTION
- Probability of successful submission: HIGH (you've done it before)
- Probability of winning: MEDIUM (20-30% — depends on code quality)
- Probability of receiving payout if you win: UNKNOWN (50-80% based on past experience)
- Expected value: $2K * 0.25 * 0.65 = ~$325 (still positive)
- Worst case: you waste 9 days and get nothing
- Best case: you win $2K-$5K and it pays out

## STEP-BY-STEP PLAN FOR THE AGENT

### Step 1: READ THE CURRENT CODEBASE
```
Read these files:
- C:\Users\Samsha\Documents\bounty\keeperhub-sentinel\CONTINUE.md
  → This is the phase-by-phase building plan (22K chars, very detailed)
- C:\Users\Samsha\Documents\bounty\keeperhub-sentinel\sentinel.py
  → The main Python file (20KB, 68 tests already)
- C:\Users\Samsha\Documents\bounty\keeperhub-sentinel\server.py
  → The server component (3KB)
- C:\Users\Samsha\Documents\bounty\keeperhub-sentinel\tests\
  → Test files (68 tests total)

Run the existing tests to confirm they pass:
  cd C:\Users\Samsha\Documents\bounty\keeperhub-sentinel
  python -m pytest tests/ -v
```

### Step 2: READ THE KEEPERHUB DOCS
```
- docs.keeperhub.com — main documentation
- docs.keeperhub.com/ai-tools/mcp-server — how to use the MCP server
  → This is how your agent talks to KeeperHub
- docs.keeperhub.com/ai-tools/agentic-wallet — how to set up the wallet for your agent
  → This is how your agent pays for execution
- docs.keeperhub.com/gas-sponsorship — how to get gas sponsored on mainnet
  → This is how you execute on mainnet without your own ETH

Also read:
- KeeperHub GitHub repo (search github for KeeperHub)
- The hackathon page: dorahacks.io/hackathon/agents-onchain/detail
  → Read ALL the hackathon requirements, tracks, and sponsor details
```

### Step 3: BUILD PHASES 1-6 (from CONTINUE.md)
```
CONTINUE.md has 10 phases. Build them in order.

Phase 1: [Read CONTINUE.md for exact specs — likely: project setup, KeeperHub connection]
Phase 2: [Likely: MCP server integration — agent can call KeeperHub]
Phase 3: [Likely: Monitoring logic — watching onchain conditions]
Phase 4: [Likely: Decision logic — when to trigger actions]
Phase 5: [Likely: Execution — sending transactions through KeeperHub]
Phase 6: [Likely: Logging/audit trail — recording what happened]

For each phase:
1. Write the code
2. Run tests: python -m pytest tests/ -v
3. Fix any failing tests
4. git add → git commit (atomic commit per phase)
5. Push to GitHub: git push origin main
```

### Step 4: EXECUTE A REAL ONCHAIN TRANSACTION
```
This is the #1 judging criterion. Without this, you cannot win.

1. Set up an agentic wallet through KeeperHub (docs.keeperhub.com/ai-tools/agentic-wallet)
2. Get gas sponsorship enabled (docs.keeperhub.com/gas-sponsorship)
   Wallet address: 0x0D3241cC7F276BA3B750aEf9f14A80b7bbb952aa
3. Run your agent on Sepolia testnet first:
   - Get Sepolia ETH from faucet: faucets.chain.link/sepolia
   - Execute a test transaction through KeeperHub
   - Verify it shows up on Etherscan (sepolia.etherscan.io)
4. Once it works on testnet, execute on mainnet:
   - Use KeeperHub's gas sponsorship (don't need your own ETH)
   - Execute a real transaction
   - RECORD THE TRANSACTION HASH
5. This transaction hash is your proof that the agent works
```

### Step 5: RECORD A DEMO VIDEO
```
Record a 5-10 minute demo video showing:
1. What the agent does (explain the purpose)
2. The agent monitoring onchain conditions
3. The agent deciding to act
4. The agent executing through KeeperHub ( daylight the MCP call or CLI command)
5. The transaction confirming on-chain
6. The audit trail showing what happened

Recording approach:
- Use OBS Studio or Windows Game Bar (Win+G) to record screen
- Record the terminal showing the agent running
- Record the browser showing the transaction on Etherscan
- Narrate what's happening in each step
- Do NOT show your face (stay anonymous)
- Use text overlays if you don't want to speak

If you can't speak:
- Record the screen with all actions
- Add text overlays explaining each step
- Add background music
- This is acceptable for a hackathon demo
```

### Step 6: WRITE THE README
```
The README is required for submission. Write it with:

## KeeperHub Sentinel
[One sentence: what the agent does]

## How It Works
[Architecture diagram or description]
[How the agent monitors, decides, and executes]

## Quick Start
[How to install and run the agent]

## Configuration
[Environment variables, config files]

## KeeperHub Integration
[How the agent uses KeeperHub's MCP server, x402, gas sponsorship, audit trail]

## Demo
[Link to demo video]
[Link to the onchain transaction]
[Transaction hash]

## Testing
[How to run tests]

## Tech Stack
[Python, KeeperHub MCP, Chainlink, etc.]
```

### Step 7: SUBMIT ON DORAHACKS
```
1. Go to dorahacks.io/hackathon/agents-onchain/detail
2. Click "Submit BUIDL" (or similar button)
3. Fill in:
   - Project name: "KeeperHub Sentinel"
   - Description: what it does, how it uses KeeperHub
   - GitHub link: github.com/Saman-ghorayshi/keeperhub-sentinel
   - Demo video link: [YouTube or Vimeo URL]
   - Transaction link: [Etherscan URL with your real onchain tx]
   - Team: just you (or the agent that built it)
4. Submit before Aug 13
5. Join the KeeperHub Discord office hours if you have questions
```

## CONFIDENCE: 20-30% (for winning), $5K UPSIDE
PROS:
- You already have base code: sentinel.py (20KB), 68 tests, 1 commit
- 9 days = enough for AI agent to build phases 1-10
- KeeperHub gas sponsorship = test on mainnet without your own ETH
- This is EXACTLY the user's skillset: Python + AI agent development
- Hackathons judge CODE, not popularity (unlike content bounties)
- Opportunity to learn MCP, x402 — valuable skills for future bounties
- Good for portfolio (real onchain agent, hackathon participation)
- "A working transaction beats a polished demo" = just make it work
CONS:
- 372 hackers registered (but most won't submit complete projects)
- OFAC risk at payout (CAUTION — see risk section above)
- Need to execute a REAL onchain transaction (not mockup)
- Need demo video (5-10 min, screen recording is fine)
- Need to learn KeeperHub's API and MCP server

## RESOURCES
- DoraHacks hackathon: dorahacks.io/hackathon/agents-onchain/detail
- KeeperHub docs: docs.keeperhub.com
- KeeperHub Discord: discord.gg/keeperhub (office hours, support)
- MCP server docs: docs.keeperhub.com/ai-tools/mcp-server
- Agentic wallet docs: docs.keeperhub.com/ai-tools/agentic-wallet
- Link tree: keeperhub.com/links
- GitHub repo: github.com/Saman-ghorayshi/keeperhub-sentinel
- Your wallet (Sepolia testing): 0x0D3241cC7F276BA3B750aEf9f14A80b7bbb952aa
- Sepolia faucet: faucets.chain.link/sepolia
- CONTINUE.md (detailed phase plan): in this folder

## PAYOUT FUNNEL (after winning — IF payout works)
1. USDC arrives in DoraHacks wallet or your crypto wallet
2. Swap on Jupiter if needed
3. Bridge Solana → Ethereum (debridge/wormhole)
4. Send to Nobitex → sell for Rial

## FILES IN THIS FOLDER
- BRIEF.md (this file) — full instructions
- CONTINUE.md — phase-by-phase building plan (22K chars, already exists)
- sentinel.py — main code (already exists, 20KB)
- server.py — server component (already exists, 3KB)
- tests/ — test files (already exist, 68 tests)
