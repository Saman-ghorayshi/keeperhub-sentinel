import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gas_guardian


# ── config loading & validation ──

def test_load_config_defaults(tmp_path):
    cfg = gas_guardian.load_config(str(tmp_path / "nonexistent.json"))
    assert cfg["gas_threshold_wei"] == "500000000000000"
    assert cfg["network"] == "11155111"
    assert cfg["kill_switch"] is False


def test_load_config_from_nested_json(tmp_path, monkeypatch):
    monkeypatch.delenv("WALLET_ADDRESS", raising=False)
    monkeypatch.delenv("NETWORK", raising=False)
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({
        "network": "1",
        "wallet_address": "0x" + "a" * 40,
        "gas_guardian": {
            "gas_threshold_wei": "700000000000000",
            "gas_topup_amount_wei": "2000000000000000",
            "gas_source_wallet": "0x" + "b" * 40,
            "cooldown_seconds": 600,
        },
        "policy": {"kill_switch": True},
    }))
    cfg = gas_guardian.load_config(str(path))
    assert cfg["gas_threshold_wei"] == "700000000000000"
    assert cfg["gas_topup_amount_wei"] == "2000000000000000"
    assert cfg["gas_source_wallet"] == "0x" + "b" * 40
    assert cfg["cooldown_seconds"] == 600
    assert cfg["kill_switch"] is True  # pulled from policy section
    assert cfg["wallet_address"] == "0x" + "a" * 40


def test_load_config_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("WALLET_ADDRESS", "0x" + "c" * 40)
    monkeypatch.setenv("NETWORK", "8453")
    cfg = gas_guardian.load_config(str(tmp_path / "nonexistent.json"))
    assert cfg["wallet_address"] == "0x" + "c" * 40
    assert cfg["network"] == "8453"


def test_validate_config_ok():
    gas_guardian.validate_config({
        "wallet_address": "0x" + "a" * 40,
        "gas_threshold_wei": "500000000000000",
        "gas_topup_amount_wei": "1000000000000000",
    })


def test_validate_config_no_wallet():
    with pytest.raises(ValueError, match="wallet_address not set"):
        gas_guardian.validate_config({
            "wallet_address": "",
            "gas_threshold_wei": "500000000000000",
            "gas_topup_amount_wei": "1000000000000000",
        })


def test_validate_config_bad_threshold():
    with pytest.raises(ValueError, match="must be integer"):
        gas_guardian.validate_config({
            "wallet_address": "0x" + "a" * 40,
            "gas_threshold_wei": "not_a_number",
            "gas_topup_amount_wei": "1000000000000000",
        })


# ── audit ──

def test_audit_writes(tmp_path):
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"outcome": "success", "tx_hash": "0xabc"})
    entry = json.loads(log.read_text().strip())
    assert entry["outcome"] == "success"
    assert entry["tx_hash"] == "0xabc"
    assert entry["agent"] == "gas_guardian"


def test_audit_appends(tmp_path):
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"outcome": "noop"})
    gas_guardian.audit(log, {"outcome": "success"})
    lines = log.read_text().strip().split("\n")
    assert len(lines) == 2


def test_audit_list_agent_only(tmp_path):
    log = tmp_path / "audit.jsonl"
    # write some sentinel entries (no agent field) then a gas_guardian entry
    log.write_text(
        json.dumps({"outcome": "noop", "at": 1, "id": "a"}) + "\n" +
        json.dumps({"outcome": "success", "agent": "gas_guardian", "tx_hash": "0x1", "at": 2, "id": "b"}) + "\n" +
        json.dumps({"outcome": "noop", "agent": "gas_guardian", "at": 3, "id": "c"}) + "\n"
    )
    entries = gas_guardian.audit_list(log, limit=10, agent_only=True)
    assert len(entries) == 2
    assert all(e.get("agent") == "gas_guardian" for e in entries)


def test_last_topup_time(tmp_path):
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"outcome": "failed", "agent": "gas_guardian"})
    gas_guardian.audit(log, {"outcome": "success", "tx_hash": "0xabc", "agent": "gas_guardian"})
    gas_guardian.audit(log, {"outcome": "noop", "agent": "gas_guardian"})
    t = gas_guardian.last_topup_time(log)
    assert t is not None


def test_last_topup_time_none(tmp_path):
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"outcome": "failed", "agent": "gas_guardian"})
    assert gas_guardian.last_topup_time(log) is None


# ── observe: read balance ──

def test_read_balance_mock():
    bal = asyncio.run(gas_guardian.read_balance(None, {"wallet_address": "0x" + "a" * 40, "network": "1"}, mock=True))
    assert int(bal["balance_wei"]) == 100000000000000  # 0.0001 ETH, below default threshold


def test_read_balance_live():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({
        "success": True,
        "result": {"nativeBalanceWei": "5000000000000000"},
    })
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    bal = asyncio.run(gas_guardian.read_balance(session, {"wallet_address": "0x" + "a" * 40, "network": "1"}))
    assert bal["balance_wei"] == "5000000000000000"


def test_read_balance_failed():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"success": False, "error": "rpc down"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    with pytest.raises(RuntimeError, match="keeperhub read failed"):
        asyncio.run(gas_guardian.read_balance(session, {"wallet_address": "0x" + "a" * 40, "network": "1"}))


# ── decide: should top up? ──

def test_decide_topup_triggers_on_low_balance():
    obs = {"balance_wei": "100000000000000"}  # 0.0001 ETH
    cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": "0x" + "b" * 40}
    d = gas_guardian.decide_topup(obs, cfg)
    assert d["action"] == "topup"


def test_decide_topup_noop_on_sufficient_balance():
    obs = {"balance_wei": "1000000000000000"}  # 0.001 ETH, above threshold
    cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": "0x" + "b" * 40}
    d = gas_guardian.decide_topup(obs, cfg)
    assert d["action"] == "noop"


def test_decide_topup_warn_no_source():
    obs = {"balance_wei": "100000000000000"}  # low balance
    cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": ""}
    d = gas_guardian.decide_topup(obs, cfg)
    assert d["action"] == "warn"
    assert "no source wallet" in d["rationale"]


def test_decide_topup_threshold_edge():
    # exactly at threshold -> noop (>=)
    obs = {"balance_wei": "500000000000000"}
    cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": "0x" + "b" * 40}
    d = gas_guardian.decide_topup(obs, cfg)
    assert d["action"] == "noop"


# ── policy ──

def test_policy_allows_topup(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "kill_switch": False, "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 0,
    }
    decision = {"action": "topup"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


def test_policy_blocks_kill_switch(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "kill_switch": True, "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 0,
    }
    decision = {"action": "topup"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("kill switch" in r for r in p["reasons"])


def test_policy_blocks_cooldown(tmp_path):
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"outcome": "success", "tx_hash": "0xabc", "agent": "gas_guardian"})
    cfg = {
        "kill_switch": False, "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 3600,
    }
    decision = {"action": "topup"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("cooldown" in r for r in p["reasons"])


def test_policy_blocks_bad_source_wallet(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "kill_switch": False, "gas_source_wallet": "not_an_address",
        "cooldown_seconds": 0,
    }
    decision = {"action": "topup"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("bad source wallet" in r for r in p["reasons"])


def test_policy_blocks_empty_source(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "kill_switch": False, "gas_source_wallet": "",
        "cooldown_seconds": 0,
    }
    decision = {"action": "topup"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("not set" in r for r in p["reasons"])


def test_policy_allows_noop(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": True, "cooldown_seconds": 3600}
    decision = {"action": "noop"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


def test_policy_allows_warn(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": True, "cooldown_seconds": 3600}
    decision = {"action": "warn"}
    p = gas_guardian.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


# ── execute: topup ──

def test_execute_topup_mock():
    cfg = {"gas_topup_amount_wei": "1000000000000000"}
    result = asyncio.run(gas_guardian.execute_topup(None, cfg, Path("data/audit.jsonl"), mock=True))
    assert result["outcome"] == "success"
    assert result["tx_hash"].startswith("0xMOCK_GAS_")
    assert result["amount_wei"] == "1000000000000000"


def test_execute_topup_live_success():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"success": True, "transactionHash": "0xtop"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_source_wallet": "0x" + "b" * 40,
        "gas_topup_amount_wei": "1000000000000000", "max_retries": 3,
    }
    r = asyncio.run(gas_guardian.execute_topup(session, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "success"
    assert r["tx_hash"] == "0xtop"


def test_execute_topup_retries():
    session = AsyncMock()
    fail = MagicMock()
    fi = MagicMock()
    fi.text = json.dumps({"success": False, "error": "rpc down"})
    fail.content = [fi]
    ok = MagicMock()
    oi = MagicMock()
    oi.text = json.dumps({"success": True, "transactionHash": "0xwin"})
    ok.content = [oi]
    session.call_tool = AsyncMock(side_effect=[fail, ok])
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_source_wallet": "0x" + "b" * 40,
        "gas_topup_amount_wei": "1000000000000000", "max_retries": 3,
    }
    with patch("gas_guardian.asyncio.sleep", new=AsyncMock()):
        r = asyncio.run(gas_guardian.execute_topup(session, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "success"
    assert r["tx_hash"] == "0xwin"
    assert session.call_tool.call_count == 2


def test_execute_topup_all_fail():
    session = AsyncMock()
    fail = MagicMock()
    fi = MagicMock()
    fi.text = json.dumps({"success": False, "error": "rpc down"})
    fail.content = [fi]
    session.call_tool = AsyncMock(return_value=fail)
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_source_wallet": "0x" + "b" * 40,
        "gas_topup_amount_wei": "1000000000000000", "max_retries": 2,
    }
    with patch("gas_guardian.asyncio.sleep", new=AsyncMock()):
        r = asyncio.run(gas_guardian.execute_topup(session, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "failed"
    assert session.call_tool.call_count == 2


# ── run_cycle (integration) ──

def test_run_cycle_mock_topup(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_threshold_wei": "500000000000000",
        "gas_topup_amount_wei": "1000000000000000",
        "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 0, "kill_switch": False, "max_retries": 1,
    }
    record = asyncio.run(gas_guardian.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "success"
    assert record["tx_hash"].startswith("0xMOCK_GAS_")
    assert record["decision"]["action"] == "topup"


def test_run_cycle_mock_blocked_by_kill_switch(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_threshold_wei": "500000000000000",
        "gas_topup_amount_wei": "1000000000000000",
        "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 0, "kill_switch": True, "max_retries": 1,
    }
    record = asyncio.run(gas_guardian.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "blocked"
    assert record["policy"]["allowed"] is False


def test_run_cycle_mock_no_source_warns(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_threshold_wei": "500000000000000",
        "gas_topup_amount_wei": "1000000000000000",
        "gas_source_wallet": "",
        "cooldown_seconds": 0, "kill_switch": False, "max_retries": 1,
    }
    record = asyncio.run(gas_guardian.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "warn"
    assert record["decision"]["action"] == "warn"


def test_run_cycle_mock_cooldown_blocks(tmp_path):
    log = tmp_path / "audit.jsonl"
    # pre-write a recent successful topup to trigger cooldown
    gas_guardian.audit(log, {"outcome": "success", "tx_hash": "0xprev", "agent": "gas_guardian"})
    cfg = {
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_threshold_wei": "500000000000000",
        "gas_topup_amount_wei": "1000000000000000",
        "gas_source_wallet": "0x" + "b" * 40,
        "cooldown_seconds": 99999, "kill_switch": False, "max_retries": 1,
    }
    record = asyncio.run(gas_guardian.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "blocked"
    assert any("cooldown" in r for r in record["policy"]["reasons"])


# ── execution status polling ──

def test_poll_execution_success():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "success", "transactionHash": "0xpoll"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    tx = asyncio.run(gas_guardian.poll_execution(session, "exec_123"))
    assert tx == "0xpoll"


def test_poll_execution_failed():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "reverted"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    tx = asyncio.run(gas_guardian.poll_execution(session, "exec_456"))
    assert tx is None


def test_poll_execution_timeout():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "pending"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    with patch("gas_guardian.asyncio.sleep", new=AsyncMock()):
        with patch("gas_guardian.time.time", side_effect=[0, 0, 70]):
            tx = asyncio.run(gas_guardian.poll_execution(session, "exec_789", timeout=60))
    assert tx is None


# ── CLI command tests ──

def test_cmd_run_mock(tmp_path, monkeypatch):
    """cmd_run with mock=True runs a cycle and prints outcome."""
    monkeypatch.setattr(gas_guardian, "AUDIT_PATH", tmp_path / "audit.jsonl")
    cfg = gas_guardian.DEFAULT_GAS_CONFIG.copy()
    cfg["network"] = "1"
    cfg["wallet_address"] = "0x" + "a" * 40
    cfg["kill_switch"] = True
    asyncio.run(gas_guardian.cmd_run(cfg, mock=True))
    entries = gas_guardian.audit_list(tmp_path / "audit.jsonl", limit=5)
    assert len(entries) >= 1


def test_cmd_status_with_records(tmp_path, monkeypatch, capsys):
    """cmd_status prints gas guardian records when they exist."""
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"trigger": "manual", "outcome": "warn", "agent": "gas_guardian", "at": 1700000000})
    gas_guardian.audit(log, {"trigger": "manual", "outcome": "noop", "agent": "gas_guardian", "at": 1700000001})
    monkeypatch.setattr(gas_guardian, "AUDIT_PATH", log)
    gas_guardian.cmd_status()
    out = capsys.readouterr().out
    assert "gas guardian" in out.lower()
    assert "warn" in out


def test_cmd_status_empty(tmp_path, monkeypatch, capsys):
    """cmd_status handles no records."""
    monkeypatch.setattr(gas_guardian, "AUDIT_PATH", tmp_path / "nonexistent.jsonl")
    gas_guardian.cmd_status()
    out = capsys.readouterr().out
    assert "No gas guardian" in out


def test_cmd_watch_mock_one_iteration(tmp_path, monkeypatch):
    """cmd_watch runs one cycle then stops on KeyboardInterrupt."""
    monkeypatch.setattr(gas_guardian, "AUDIT_PATH", tmp_path / "audit.jsonl")
    cfg = gas_guardian.DEFAULT_GAS_CONFIG.copy()
    cfg["network"] = "1"
    cfg["wallet_address"] = "0x" + "a" * 40
    cfg["kill_switch"] = True
    cfg["cooldown_seconds"] = 0

    call_count = [0]
    original_run = gas_guardian.run_cycle

    async def counting_run(*args, **kwargs):
        call_count[0] += 1
        result = await original_run(*args, **kwargs)
        if call_count[0] >= 1:
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(gas_guardian, "run_cycle", counting_run)
    asyncio.run(gas_guardian.cmd_watch(cfg, mock=True))
    assert call_count[0] == 1


def test_gas_guardian_parse_mcp_result_valid():
    """parse_mcp_result extracts text from MCP content."""
    from unittest.mock import MagicMock
    result = MagicMock()
    item = MagicMock()
    item.text = '{"balance": "1000000000000000000"}'
    result.content = [item]
    data = gas_guardian.parse_mcp_result(result)
    assert data["balance"] == "1000000000000000000"


def test_gas_guardian_parse_mcp_result_multiple_items():
    """parse_mcp_result concatenates all content items before parsing."""
    from unittest.mock import MagicMock
    result = MagicMock()
    item1 = MagicMock()
    item1.text = '{"a": 1, '
    item2 = MagicMock()
    item2.text = '"b": 2}'
    result.content = [item1, item2]
    data = gas_guardian.parse_mcp_result(result)
    assert data["a"] == 1
    assert data["b"] == 2


def test_gas_guardian_main_status_command(tmp_path, monkeypatch, capsys):
    """main() dispatches 'status' command."""
    log = tmp_path / "audit.jsonl"
    gas_guardian.audit(log, {"trigger": "manual", "outcome": "warn", "agent": "gas_guardian", "at": 1700000000})
    monkeypatch.setattr(gas_guardian, "AUDIT_PATH", log)
    monkeypatch.setattr(sys, "argv", ["gas_guardian.py", "status"])
    asyncio.run(gas_guardian.main())
    out = capsys.readouterr().out
    assert "gas guardian" in out.lower()
    assert "warn" in out


def test_gas_guardian_main_no_args(monkeypatch):
    """main() with no args prints usage and exits."""
    import pytest
    monkeypatch.setattr(sys, "argv", ["gas_guardian.py"])
    with pytest.raises(SystemExit) as exc_info:
        asyncio.run(gas_guardian.main())
    assert exc_info.value.code == 1
