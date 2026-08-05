# Onboarding Friction — Real Findings from Setting Up KeeperHub

20 findings from actually building an agent on KeeperHub. Each lists the problem,
the impact on the developer, and what would fix it. Ordered by friction severity.

## 1. httpx needs proxy passed as kwarg, env vars alone don't work

**Problem:** Setting ALL_PROXY or HTTPS_PROXY env vars does not propagate to
the MCP streamable_http transport. The proxy must be passed explicitly to the
httpx.AsyncClient constructor.

**Impact:** In proxied environments (universities, corporate networks, regions
behind filters) the MCP connection fails silently. No error, no timeout, just
a hang. Wasted 90 minutes on this.

**Fix:** Document the proxy kwarg pattern. Or make the MCP client respect
ALL_PROXY by default like requests and httpx do outside the MCP wrapper.

## 2. API key format is undocumented

**Problem:** The API key starts with kh_ but nowhere in the docs does it say
the character set, length, or how to regenerate one. You find out by creating
one and copying it.

**Impact:** You can't validate a key before sending it. You can't write a
config validator that checks format. You can't tell a truncated key from a
malformed one.

**Fix:** Document the format (prefix, length, charset). Add a validate_key
endpoint that returns 200/401 without executing anything.

## 3. Wallet address checksum case-sensitivity

**Problem:** ethers.js validates EIP-55 checksums on wallet addresses. Passing
a raw lowercase address fails with unconfigured name error. The error message
does not mention checksums.

**Impact:** You paste a lowercase address from Etherscan, the call fails, and
the error message is misleading. Wasted 30 minutes.

**Fix:** Either accept lowercase and checksum internally, or return an error
message that explicitly mentions EIP-55 checksum mismatch.

## 4. No Python SDK, MCP is the only interface

**Problem:** KeeperHub has no Python SDK. MCP is the only way to call it from
Python. You have to build your own MCP client wrapper using mcp.client.

**Impact:** Every Python developer has to build the same boilerplate. The
boilerplate is not in the docs. You find it by reading other people's repos.

**Fix:** Ship a thin Python wrapper (kh.connect, kh.execute, kh.poll) that
internally uses MCP. Or publish the boilerplate as a docs snippet.

## 5. execute_protocol_action returns empty content on some errors

**Problem:** When execute_protocol_action fails on the server side, it
sometimes returns an empty content array instead of an error message.

**Impact:** parse_mcp_result raises a generic RuntimeError with no detail. You
can't tell whether the asset is wrong, the wallet is wrong, or the network is
down. You debug by swapping one variable at a time.

**Fix:** Always return an error object in the content array with a code and
message, even on server-side failures.

## 6. No health check endpoint for MCP server

**Problem:** No GET /health or GET / on the MCP endpoint. You can't preflight
the connection before running a real call.

**Impact:** You can't tell if the server is up, rate-limited, or if your API
key is valid without sending a real tool call. Monitoring loops can't alert
on MCP health.

**Fix:** Add a lightweight /health endpoint that returns 200 if the server is
up and the auth header is valid. Cost is one DB lookup, not an MCP handshake.

## 7. Wallet integration isManaged flag is unclear

**Problem:** The wallet integration response includes isManaged: false with no
explanation of what managed vs unmanaged means for the developer.

**Impact:** You don't know if gas sponsorship applies, if the agent can move
funds, or if you need to handle gas manually. Documentation does not clarify.

**Fix:** Document the four combinations (managed+gas_sponsored,
managed+not_sponsored, unmanaged+sponsored, unmanaged+not_sponsored) and what
each means for the agent.

## 8. No list of supported assets per network

**Problem:** The docs do not list which ERC20 tokens are supported for
supply/withdraw/borrow on each network. You discover by trying.

**Impact:** You call aave-v3/supply with what you think is a valid USDC address
on Sepolia and it fails with Contract call failed. You try three more variants
before finding the one KeeperHub actually uses.

**Fix:** Ship a get_supported_assets actionType that returns the canonical
address for each token per network. Cache it on the client.

## 9. Gas sponsorship qualification is opaque

**Problem:** The docs mention gas sponsorship on mainnet Ethereum but there is
no API to check if your specific wallet qualifies for it.

**Impact:** You can't programmatically tell whether the agent will be able to
execute on mainnet without you funding the wallet. You have to test it live.

**Fix:** Add a check_gas_sponsorship actionType that returns
eligible/ineligible/pending for the connected wallet.

## 10. No webhook for execution status

**Problem:** There is no webhook callback for execution completion. You must
poll get_execution in a loop until status is success or failed.

**Impact:** Wastes API calls, adds latency (2s poll cycles), and makes
monitoring agents more complex. The polling pattern is not in the docs, you
find it by reading the MCP tool list.

**Fix:** Add a register_webhook actionType that takes a URL and fires on
status changes. Even a 30-minute TTL would remove the polling loop.

## 11. MCP protocol version compatibility is undiscoverable

**Problem:** There is no way to check MCP protocol version compatibility
without actually connecting and calling initialize. If your client is too old
or too new it fails with an opaque handshake error.

**Impact:** You upgrade the mcp package and the next call breaks. You can't
tell which version of the protocol KeeperHub is running.

**Fix:** Expose the protocol version in a /version endpoint or in the
initialize response header.

## 12. config.example uses different field names than the actual API

**Problem:** The docs config.example.json uses network as a string chain ID,
but some actionType params use chainId. Some docs use actionType, others use
action_type. Inconsistent casing throughout.

**Impact:** You copy a field name from the docs and the call fails because the
actual API expects a different case or name. Wasted 45 minutes.

**Fix:** Pick one naming convention (snake_case or camelCase) and use it
everywhere. Generate the docs from the API schema so they can't drift.

## 13. No rate limit information

**Problem:** The docs do not say how many calls per second you can make. You
find out by hitting the limit and getting a 429.

**Impact:** You can't tune your poll interval up front. You either over-poll
and get rate-limited, or under-poll and miss events.

**Fix:** Document the rate limit (calls per minute per API key) and return
X-RateLimit-Remaining headers.

## 14. Audit trail is per-execution, not cross-referencable by wallet

**Problem:** Each execution returns its own audit record. There is no way to
query all executions for a given wallet in one call.

**Impact:** If you monitor multiple wallets, you can't pull a unified audit
log. You keep your own JSONL file locally and hope it matches KeeperHub's
internal record.

**Fix:** Add a list_executions actionType that takes a wallet and returns the
last N executions for that wallet.

## 15. Marketplace has no Python example for creating a listing

**Problem:** The marketplace docs show JS and curl examples for creating a
listing, but no Python. The MCP tool name for listing is also not in the docs.

**Impact:** Python developers have to translate from JS or guess the tool
name. We guessed create_listing and it worked, but only after reading the TS
SDK source.

**Fix:** Ship a Python snippet for every marketplace operation. Or expose the
tool list in a standard MCP tools/list call.

## 16. Workflow builder has no JSON import/export

**Problem:** The workflow builder in the UI has no import or export to JSON.
You build the workflow in the UI but can't version control it or share it as
a file.

**Impact:** Workflows are trapped in the UI. Reproducing a workflow on a new
account means rebuilding it by hand. We wrote workflow.json by guess based on
the TS workflow schema.

**Fix:** Add export to JSON in the workflow builder UI. Document the JSON
schema.

## 17. OAuth refresh token is consumed on each refresh

**Problem:** When using the OAuth flow for long-lived agent sessions, the
refresh token is single-use. Each refresh issues a new refresh token and
invalidates the old one.

**Impact:** Claude Code and other agent frameworks that cache the refresh
token and reuse it fail on the second refresh. The agent dies after one
session.

**Fix:** Document that refresh tokens are rotating. Or issue non-rotating
refresh tokens for agent use cases (different from user sessions).

## 18. No sandbox or test mode enforced by MCP

**Problem:** There is no enforced test mode in MCP. Mock mode is by
convention only, not enforced by the server. You pass --mock to your own code
and hope your teammate does too.

**Impact:** A teammate runs the agent without --mock and it executes a real
tx on mainnet. There is no server-side guard.

**Fix:** Add a sandbox actionType parameter that the server enforces. Sandbox
calls never touch the chain and return deterministic mock results.

## 19. Error messages are generic with no error codes

**Problem:** Error responses from execute_protocol_action include strings
like Contract call failed or Internal error with no structured error code.

**Impact:** You can't programmatically branch on error type. You pattern-match
strings, which break if the server rewrites the message.

**Fix:** Return a structured error object with a code (UNSUPPORTED_ASSET,
INSUFFICIENT_GAS, WALLET_NOT_FOUND, etc.) and a message. Document the codes.

## 20. No CORS headers on MCP endpoint

**Problem:** The MCP endpoint does not return Access-Control-Allow-Origin so
browser-based tools cannot call it directly.

**Impact:** You can't build a pure-frontend dashboard that calls KeeperHub.
You have to run a backend proxy. We built server.py purely to proxy the call.

**Fix:** Add CORS headers for the MCP endpoint, or ship a separate
browser-safe endpoint with CORS enabled and a reduced action set.

## 21. No list_integrations for discovery

**Problem:** There is no MCP actionType to list what integrations exist.
You discover available integrations (Aave, Uniswap, etc.) by reading the
docs page, not by querying the server.

**Impact:** You can't build a generic agent that adapts to whatever
integrations the connected account has. You hardcode Aave V3 and break when
KeeperHub deprecates it.

**Fix:** Add a list_integrations actionType that returns available
integrations and their actionTypes for the connected account.

## Summary

21 findings, all from real setup time over 4 days. Total wasted time estimate:
6-8 hours. Each finding has a fix that would have saved that time for the next
developer. The platform is good, the onboarding is hard.
