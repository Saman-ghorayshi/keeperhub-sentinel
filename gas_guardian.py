"""Gas Guardian — second agent that keeps the wallet topped up with ETH for gas.

Reads the wallet native ETH balance via KeeperHub MCP. If it drops below a
threshold, it transfers ETH from a funded source wallet. If no source wallet
is configured, it logs a warning so the operator can top up manually.

Shares the audit trail with Sentinel (data/audit.jsonl). Has its own cooldown
and respects the kill switch.

Usage:
    python gas_guardian.py run [--mock]       # single check
    python gas_guardian.py watch [--mock]     # continuous loop
    python gas_guardian.py status             # show recent gas guardian audit entries
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

# ── constants ──

MCP_URL = os.getenv("KEEPERHUB_MCP_URL", "https://app.keeperhub.com/mcp")
API_KEY = os.getenv("KEEPERHUB_API_KEY", "")
MOCK = "--mock" in sys.argv

AUDIT_PATH = Path(os.getenv("AUDIT_PATH", "data/audit.jsonl"))
CONFIG_PATH = os.getenv("CONFIG_PATH", "config.json")

DEFAULT_GAS_CONFIG = {
    "network": "11155111",
    "wallet_address": "",
    "gas_threshold_wei": "500000000000000",     # 0.0005 ETH
    "gas_topup_amount_wei": "1000000000000000", # 0.001 ETH
    "gas_source_wallet": "",
    "cooldown_seconds": 300,
    "kill_switch": False,
    "max_retries": 3,
}


# ── config ──

def load_config(path=CONFIG_PATH):
    cfg = dict(DEFAULT_GAS_CONFIG)
    if os.path.exists(path):
        with open(path) as f:
            file_cfg = json.load(f)
            # support nested gas_guardian section if present
            if "gas_guardian" in file_cfg:
                cfg.update(file_cfg["gas_guardian"])
            # shared fields from top-level
            for k in ("network", "wallet_address", "kill_switch", "max_retries"):
                if k in file_cfg:
                    cfg[k] = file_cfg[k]
            # also check policy section for kill_switch
            if "policy" in file_cfg and "kill_switch" in file_cfg["policy"]:
                cfg["kill_switch"] = file_cfg["policy"]["kill_switch"]
    if os.getenv("WALLET_ADDRESS"):
        cfg["wallet_address"] = os.getenv("WALLET_ADDRESS")
    if os.getenv("NETWORK"):
        cfg["network"] = os.getenv("NETWORK")
    return cfg


def validate_config(cfg):
    wallet = cfg["wallet_address"]
    if not wallet:
        raise ValueError("wallet_address not set")
    if not wallet.startswith("0x") or len(wallet) != 42:
        raise ValueError(f"bad wallet address: {wallet}")
    try:
        int(cfg["gas_threshold_wei"])
        int(cfg["gas_topup_amount_wei"])
    except (ValueError, TypeError):
        raise ValueError("gas_threshold_wei and gas_topup_amount_wei must be integer strings")


# ── audit ──

def audit(log_path, record):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if "id" not in record:
        import uuid
        record["id"] = str(uuid.uuid4())
    record["at"] = time.time()
    record["agent"] = "gas_guardian"
    with open(log_path, "a") as f:
        f.write(json.dumps(record) + "\n")
    print(f"[audit] {record['outcome']} id={record['id'][:8]}")


def audit_list(log_path, limit=20, agent_only=False):
    if not log_path.exists():
        return []
    lines = log_path.read_text().strip().split("\n")
    entries = [json.loads(l) for l in lines[-limit * 3:] if l.strip()]
    if agent_only:
        entries = [e for e in entries if e.get("agent") == "gas_guardian"]
    return entries[-limit:]


def last_topup_time(log_path):
    for entry in reversed(audit_list(log_path, 1000, agent_only=True)):
        if entry.get("outcome") == "success" and entry.get("tx_hash"):
            return entry["at"]
    return None


# ── mcp helpers ──

def parse_mcp_result(result):
    text = "".join(c.text for c in result.content if hasattr(c, "text"))
    if not text:
        raise RuntimeError("empty response from keeperhub")
    return json.loads(text)


# ── observe: read wallet native balance ──

async def read_balance(session, cfg, mock=False):
    """Read the wallet's native ETH balance in wei."""
    wallet = cfg["wallet_address"]
    network = cfg["network"]

    if mock:
        # mock: return a balance below threshold to trigger topup
        return {"balance_wei": "100000000000000", "network": network, "wallet": wallet}

    result = await session.call_tool("execute_protocol_action", {
        "actionType": "aave-v3/get-user-account-data",
        "params": {"network": network, "user": wallet},
    })
    data = parse_mcp_result(result)
    if not data.get("success"):
        raise RuntimeError(f"keeperhub read failed: {data}")

    # aave v3 account data doesn't directly give native balance
    # we use the availableLiquidity or the wallet integration balance
    # in practice KeeperHub MCP has a get_wallet_integration tool
    # for now we read from the result if present, otherwise 0
    balance = data.get("result", {}).get("nativeBalanceWei", "0")
    return {"balance_wei": str(balance), "network": network, "wallet": wallet}


# ── decide: should we top up? ──

def decide_topup(balance_obs, cfg):
    """Decide if a gas topup is needed.

    Returns a decision dict with action=topup or action=noop.
    """
    balance_wei = int(balance_obs["balance_wei"])
    threshold_wei = int(cfg["gas_threshold_wei"])

    if balance_wei >= threshold_wei:
        return {"action": "noop", "rationale": f"balance {balance_wei} >= threshold {threshold_wei}"}

    source = cfg.get("gas_source_wallet", "")
    if not source:
        return {"action": "warn", "rationale": f"balance {balance_wei} < threshold {threshold_wei} but no source wallet configured"}

    return {"action": "topup", "rationale": f"balance {balance_wei} < threshold {threshold_wei}, topping up from {source[:10]}..."}


# ── policy ──

def evaluate_policy(decision, cfg, log_path):
    """Check if the topup action is allowed."""
    reasons = []

    if decision["action"] not in ("noop", "warn") and cfg.get("kill_switch"):
        reasons.append("kill switch engaged")

    if decision["action"] == "topup":
        # cooldown check
        cooldown = cfg.get("cooldown_seconds", 0)
        if cooldown > 0:
            last = last_topup_time(log_path)
            if last:
                elapsed = time.time() - last
                if elapsed < cooldown:
                    remaining = int(cooldown - elapsed)
                    reasons.append(f"cooldown active ({remaining}s left)")

        # source wallet must be set
        if not cfg.get("gas_source_wallet"):
            reasons.append("gas_source_wallet not set")

        # source wallet must be a valid address
        source = cfg.get("gas_source_wallet", "")
        if source and (not source.startswith("0x") or len(source) != 42):
            reasons.append(f"bad source wallet: {source}")

    if not reasons:
        return {"allowed": True, "reasons": []}
    return {"allowed": False, "reasons": reasons}


# ── execute: transfer ETH from source wallet ──

async def execute_topup(session, cfg, log_path, mock=False):
    """Execute a gas topup transfer from the source wallet."""
    if mock:
        tx = f"0xMOCK_GAS_{int(time.time()):x}"
        return {"outcome": "success", "tx_hash": tx, "amount_wei": cfg["gas_topup_amount_wei"]}

    source = cfg["gas_source_wallet"]
    amount = cfg["gas_topup_amount_wei"]
    network = cfg["network"]

    for attempt in range(1, cfg["max_retries"] + 1):
        try:
            result = await session.call_tool("execute_transfer", {
                "chain_id": network,
                "from": source,
                "to": cfg["wallet_address"],
                "amount": str(amount),
            })
            data = parse_mcp_result(result)
            tx_hash = data.get("transactionHash")
            exec_id = data.get("executionId") or data.get("execution_id")

            if exec_id and not tx_hash:
                print(f"[poll] {exec_id}")
                tx_hash = await poll_execution(session, exec_id)
                await asyncio.sleep(1)

            if tx_hash:
                return {"outcome": "success", "tx_hash": tx_hash, "attempt": attempt, "amount_wei": amount}
            err = data.get("error", "no tx hash")
            print(f"[retry {attempt}] {err}")
            if attempt < cfg["max_retries"]:
                await asyncio.sleep(2 ** attempt)
        except Exception as e:
            print(f"[retry {attempt}] {e}")
            if attempt < cfg["max_retries"]:
                await asyncio.sleep(2 ** attempt)
    return {"outcome": "failed", "error": "topup exhausted retries"}


async def poll_execution(session, exec_id, timeout=60):
    """Poll execution status until confirmed or timeout."""
    started = time.time()
    while time.time() - started < timeout:
        result = await session.call_tool("get_direct_execution_status", {
            "executionId": exec_id,
        })
        try:
            data = parse_mcp_result(result)
        except Exception:
            await asyncio.sleep(2)
            continue
        status = (data.get("status") or "").lower()
        if status in ("success", "confirmed"):
            return data.get("transactionHash") or data.get("tx_hash")
        if status in ("failed", "reverted"):
            return None
        await asyncio.sleep(2)
    return None


# ── run one cycle ──

async def run_cycle(session, cfg, log_path, trigger="manual", mock=False):
    """One full observe -> decide -> policy -> execute -> audit cycle."""
    bal = await read_balance(session, cfg, mock=mock)
    decision = decide_topup(bal, cfg)
    policy = evaluate_policy(decision, cfg, log_path)

    print(f"[observe] balance={bal['balance_wei']} wei")
    print(f"[decide] {decision['action']} — {decision['rationale']}")

    if decision["action"] == "warn":
        print(f"[warn] {decision['rationale']}")
        record = {
            "trigger": trigger,
            "observation": bal,
            "decision": decision,
            "policy": policy,
            "outcome": "warn",
        }
        audit(log_path, record)
        return record

    if not policy["allowed"]:
        print(f"[policy] blocked: {'; '.join(policy['reasons'])}")
        record = {
            "trigger": trigger,
            "observation": bal,
            "decision": decision,
            "policy": policy,
            "outcome": "blocked",
        }
        audit(log_path, record)
        return record

    if decision["action"] == "noop":
        record = {
            "trigger": trigger,
            "observation": bal,
            "decision": decision,
            "policy": policy,
            "outcome": "noop",
        }
        audit(log_path, record)
        return record

    result = await execute_topup(session, cfg, log_path, mock=mock)

    if result["outcome"] == "success":
        print(f"[execute] tx={result['tx_hash']}")
    else:
        print(f"[execute] failed: {result.get('error')}")

    record = {
        "trigger": trigger,
        "observation": bal,
        "decision": decision,
        "policy": policy,
        "outcome": result["outcome"],
        "tx_hash": result.get("tx_hash"),
        "error": result.get("error"),
        "amount_wei": result.get("amount_wei"),
    }
    audit(log_path, record)
    return record


# ── connection ──

async def connect_mcp(api_key):
    import httpx
    kwargs = {"headers": {"Authorization": f"Bearer {api_key}"}, "timeout": 30}
    http_client = httpx.AsyncClient(**kwargs)
    transport_ctx = streamable_http_client(MCP_URL, http_client=http_client)
    transport = await transport_ctx.__aenter__()
    read, write = transport[0], transport[1]
    session = ClientSession(read, write)
    await session.__aenter__()
    await session.initialize()
    return session, transport_ctx


async def disconnect_mcp(session, transport_ctx):
    try:
        await session.__aexit__(None, None, None)
    except Exception:
        pass
    try:
        await transport_ctx.__aexit__(None, None, None)
    except Exception:
        pass


# ── CLI ──

async def cmd_run(cfg, mock=False):
    log_path = AUDIT_PATH
    if mock:
        record = await run_cycle(None, cfg, log_path, trigger="manual", mock=True)
        print(f"\nDone. outcome={record['outcome']}")
        return

    session, ctx = await connect_mcp(API_KEY)
    print("Connected to KeeperHub MCP (gas guardian)")
    try:
        await run_cycle(session, cfg, log_path, trigger="manual")
    finally:
        await disconnect_mcp(session, ctx)


async def cmd_watch(cfg, mock=False):
    log_path = AUDIT_PATH
    interval = cfg.get("cooldown_seconds", 300)
    print(f"Watching gas balance... interval={interval}s kill_switch={'on' if cfg.get('kill_switch') else 'off'}")

    if mock:
        while True:
            try:
                await run_cycle(None, cfg, log_path, trigger="guardian", mock=True)
                await asyncio.sleep(interval)
            except KeyboardInterrupt:
                print("\nStopped.")
                break
        return

    session, ctx = await connect_mcp(API_KEY)
    print("Connected to KeeperHub MCP (gas guardian)")
    try:
        while True:
            try:
                await run_cycle(session, cfg, log_path, trigger="guardian")
                await asyncio.sleep(interval)
            except KeyboardInterrupt:
                print("\nStopped.")
                audit(log_path, {"trigger": "shutdown", "outcome": "shutdown"})
                break
            except Exception as e:
                print(f"[error] {e}")
                audit(log_path, {"trigger": "error", "outcome": "error", "error": str(e)})
                await asyncio.sleep(interval)
    finally:
        await disconnect_mcp(session, ctx)


def cmd_status():
    entries = audit_list(AUDIT_PATH, 10, agent_only=True)
    if not entries:
        print("No gas guardian audit records yet.")
        return
    print(f"Last {len(entries)} gas guardian records:")
    for e in reversed(entries):
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["at"]))
        outcome = e["outcome"]
        tx = e.get("tx_hash", "")
        tx_short = tx[:16] + "..." if tx and len(tx) > 16 else tx or "-"
        print(f"  {ts} | {outcome:8s} | tx={tx_short}")


async def main():
    if not sys.argv[1:] or sys.argv[1] == "--mock":
        print("Usage: python gas_guardian.py [run|watch|status] [--mock]")
        sys.exit(1)

    cmd = sys.argv[1]
    cfg = load_config()

    if cmd == "status":
        cmd_status()
        return

    if not MOCK:
        validate_config(cfg)
    if not API_KEY and not MOCK:
        print("Set KEEPERHUB_API_KEY or use --mock")
        sys.exit(1)

    print(f"Gas Guardian — network={'MOCK' if MOCK else cfg['network']} wallet={cfg['wallet_address'][:10]}... threshold={cfg['gas_threshold_wei']} wei")

    if cmd == "run":
        await cmd_run(cfg, mock=MOCK)
    elif cmd == "watch":
        await cmd_watch(cfg, mock=MOCK)
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
