import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sentinel


# ── config loading & validation ──

def test_load_config_defaults(tmp_path):
    cfg = sentinel.load_config(str(tmp_path / "nonexistent.json"))
    assert cfg["threshold"] == 1.5
    assert cfg["network"] == "11155111"
    assert cfg["kill_switch"] is False


def test_load_config_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("WALLET_ADDRESS", raising=False)
    monkeypatch.delenv("NETWORK", raising=False)
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({"threshold": 1.2, "network": "1", "wallet_address": "0x" + "a" * 40}))
    cfg = sentinel.load_config(str(path))
    assert cfg["threshold"] == 1.2
    assert cfg["network"] == "1"
    assert cfg["wallet_address"] == "0x" + "a" * 40


def test_load_config_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("WALLET_ADDRESS", "0x" + "b" * 40)
    monkeypatch.setenv("NETWORK", "8453")
    cfg = sentinel.load_config(str(tmp_path / "nonexistent.json"))
    assert cfg["wallet_address"] == "0x" + "b" * 40
    assert cfg["network"] == "8453"


def test_validate_config_ok():
    sentinel.validate_config({"wallet_address": "0x" + "a" * 40, "network": "1", "threshold": 1.5, "max_retries": 3})


def test_validate_config_no_wallet():
    with pytest.raises(ValueError, match="wallet_address not set"):
        sentinel.validate_config({"wallet_address": "", "network": "1", "threshold": 1.5, "max_retries": 1})


def test_validate_config_bad_wallet():
    with pytest.raises(ValueError, match="bad wallet"):
        sentinel.validate_config({"wallet_address": "nope", "network": "1", "threshold": 1.5, "max_retries": 1})


def test_validate_config_bad_network():
    with pytest.raises(ValueError, match="unsupported network"):
        sentinel.validate_config({"wallet_address": "0x" + "a" * 40, "network": "999", "threshold": 1.5, "max_retries": 1})


def test_validate_config_zero_threshold():
    with pytest.raises(ValueError, match="threshold must be positive"):
        sentinel.validate_config({"wallet_address": "0x" + "a" * 40, "network": "1", "threshold": 0, "max_retries": 1})


# ── audit ──

def test_audit_writes(tmp_path):
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"outcome": "success", "tx_hash": "0xabc"})
    entry = json.loads(log.read_text().strip())
    assert entry["outcome"] == "success"
    assert entry["tx_hash"] == "0xabc"
    assert "id" in entry and "at" in entry


def test_audit_appends(tmp_path):
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"outcome": "noop"})
    sentinel.audit(log, {"outcome": "success"})
    lines = log.read_text().strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0])["outcome"] == "noop"
    assert json.loads(lines[1])["outcome"] == "success"


def test_audit_creates_parent(tmp_path):
    log = tmp_path / "deep" / "dir" / "audit.jsonl"
    sentinel.audit(log, {"outcome": "blocked"})
    assert log.exists()


def test_audit_list_empty(tmp_path):
    assert sentinel.audit_list(tmp_path / "nope.jsonl") == []


def test_audit_list_limit(tmp_path):
    log = tmp_path / "audit.jsonl"
    for i in range(25):
        sentinel.audit(log, {"outcome": "noop", "i": i})
    entries = sentinel.audit_list(log, limit=5)
    assert len(entries) == 5
    assert entries[-1]["i"] == 24


def test_last_success_time(tmp_path):
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"outcome": "failed"})
    sentinel.audit(log, {"outcome": "success", "tx_hash": "0xabc"})
    sentinel.audit(log, {"outcome": "noop"})
    t = sentinel.last_success_time(log)
    assert t is not None


def test_last_success_time_none(tmp_path):
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"outcome": "failed"})
    assert sentinel.last_success_time(log) is None


# ── parse helpers ──

def test_parse_health_factor_normal():
    assert sentinel.parse_health_factor(int(1.5 * 1e18)) == pytest.approx(1.5)


def test_parse_health_factor_inf():
    assert sentinel.parse_health_factor(sentinel.MAX_UINT256) == float("inf")


def test_parse_health_factor_zero():
    assert sentinel.parse_health_factor(0) == 0.0


def test_parse_mcp_result_valid():
    result = MagicMock()
    item = MagicMock()
    item.text = '{"success": true}'
    result.content = [item]
    assert sentinel.parse_mcp_result(result)["success"] is True


def test_parse_mcp_result_empty():
    result = MagicMock()
    result.content = []
    with pytest.raises(RuntimeError, match="empty response"):
        sentinel.parse_mcp_result(result)


def test_parse_mcp_result_bad_json():
    result = MagicMock()
    item = MagicMock()
    item.text = "not json"
    result.content = [item]
    with pytest.raises(json.JSONDecodeError):
        sentinel.parse_mcp_result(result)


# ── observe ──

def test_observe_mock():
    obs = asyncio.run(sentinel.observe(None, {"wallet_address": "0x" + "a" * 40, "network": "1"}, mock=True))
    assert obs["health_factor"] == 1.3
    assert obs["wallet"] == "0x" + "a" * 40


def test_observe_live():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({
        "success": True,
        "result": {
            "healthFactor": str(int(1.2 * 1e18)),
            "totalCollateralBase": str(int(2.0 * 1e18)),
            "totalDebtBase": str(int(1.5 * 1e18)),
        }
    })
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    obs = asyncio.run(sentinel.observe(session, {"wallet_address": "0x" + "a" * 40, "network": "1"}))
    assert obs["health_factor"] == pytest.approx(1.2)
    assert obs["total_collateral_eth"] == pytest.approx(2.0)
    assert obs["total_debt_eth"] == pytest.approx(1.5)


def test_observe_failed():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"success": False, "error": "rpc down"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    with pytest.raises(RuntimeError, match="keeperhub read failed"):
        asyncio.run(sentinel.observe(session, {"wallet_address": "0x" + "a" * 40, "network": "1"}))


# ── decide ──

def test_decide_supply():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "0x" + "b" * 40}
    obs = {"health_factor": 1.2}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "supply"
    assert "1.2" in d["rationale"]


def test_decide_withdraw():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "", "withdraw_asset": "0x" + "c" * 40}
    obs = {"health_factor": 1.1}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "withdraw"


def test_decide_transfer():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "", "withdraw_asset": "",
           "transfer_recipient": "0x" + "d" * 40}
    obs = {"health_factor": 0.9}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "transfer"


def test_decide_noop_safe():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "0x" + "b" * 40}
    obs = {"health_factor": 2.0}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "noop"


def test_decide_kill_switch():
    cfg = {"kill_switch": True, "threshold": 1.5, "supply_asset": "0x" + "b" * 40}
    obs = {"health_factor": 0.5}
    d = sentinel.decide(obs, cfg)
    # decide still proposes the action; policy blocks it
    assert d["action"] == "supply"


def test_decide_breach_no_action():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "", "withdraw_asset": "", "transfer_recipient": ""}
    obs = {"health_factor": 0.8}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "noop"


def test_decide_inf():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "0x" + "b" * 40}
    obs = {"health_factor": float("inf")}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "noop"


# ── policy ──

def test_policy_allows_supply(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": False, "network": "1", "chain_allowlist": ["1", "8453"],
           "cooldown_seconds": 0, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": []}
    decision = {"action": "supply"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


def test_policy_blocks_kill_switch(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": True, "network": "1", "chain_allowlist": ["1"],
           "cooldown_seconds": 0, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": []}
    decision = {"action": "supply"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("kill switch" in r for r in p["reasons"])


def test_policy_blocks_off_chain(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": False, "network": "999", "chain_allowlist": ["1"],
           "cooldown_seconds": 0, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": []}
    decision = {"action": "supply"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("not allowlisted" in r for r in p["reasons"])


def test_policy_blocks_cooldown(tmp_path):
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"outcome": "success", "tx_hash": "0xabc"})
    cfg = {"kill_switch": False, "network": "1", "chain_allowlist": ["1"],
           "cooldown_seconds": 3600, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": []}
    decision = {"action": "supply"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("cooldown" in r for r in p["reasons"])


def test_policy_blocks_amount_exceeds(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": False, "network": "1", "chain_allowlist": ["1"],
           "cooldown_seconds": 0, "supply_amount": "99999999", "max_amount_wei": "1000",
           "recipient_allowlist": []}
    decision = {"action": "supply"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("exceeds" in r for r in p["reasons"])


def test_policy_blocks_bad_recipient(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": False, "network": "1", "chain_allowlist": ["1"],
           "cooldown_seconds": 0, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": ["0x" + "a" * 40]}
    decision = {"action": "transfer"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is False
    assert any("recipient" in r for r in p["reasons"])


def test_policy_allows_noop(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"kill_switch": True, "network": "999", "chain_allowlist": [],
           "cooldown_seconds": 3600, "recipient_allowlist": []}
    decision = {"action": "noop"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


def test_policy_allows_recipient_in_allowlist(tmp_path):
    log = tmp_path / "audit.jsonl"
    recipient = "0x" + "a" * 40
    cfg = {"kill_switch": False, "network": "1", "chain_allowlist": ["1"],
           "cooldown_seconds": 0, "supply_amount": "1000", "max_amount_wei": "1000000",
           "recipient_allowlist": [recipient], "transfer_recipient": recipient}
    decision = {"action": "transfer"}
    p = sentinel.evaluate_policy(decision, cfg, log)
    assert p["allowed"] is True


# ── execute ──

def test_execute_noop():
    result = asyncio.run(sentinel.execute_action(None, {"action": "noop"}, {}, Path("data/audit.jsonl"), mock=True))
    assert result["outcome"] == "noop"


def test_execute_mock_supply():
    decision = {"action": "supply"}
    cfg = {"action": "supply"}
    result = asyncio.run(sentinel.execute_action(None, decision, cfg, Path("data/audit.jsonl"), mock=True))
    assert result["outcome"] == "success"
    assert result["tx_hash"].startswith("0xMOCK_")


def test_execute_mock_withdraw():
    decision = {"action": "withdraw"}
    result = asyncio.run(sentinel.execute_action(None, decision, {}, Path("data/audit.jsonl"), mock=True))
    assert result["outcome"] == "success"


def test_execute_mock_transfer():
    decision = {"action": "transfer"}
    result = asyncio.run(sentinel.execute_action(None, decision, {}, Path("data/audit.jsonl"), mock=True))
    assert result["outcome"] == "success"


def test_execute_live_supply_success():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"success": True, "transactionHash": "0xabc"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "supply_asset": "0x" + "b" * 40,
           "supply_amount": "1000", "max_retries": 3}
    r = asyncio.run(sentinel.execute_action(session, {"action": "supply"}, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "success"
    assert r["tx_hash"] == "0xabc"


def test_execute_live_supply_retries():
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
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "supply_asset": "0x" + "b" * 40,
           "supply_amount": "1000", "max_retries": 3}
    with patch("sentinel.asyncio.sleep", new=AsyncMock()):
        r = asyncio.run(sentinel.execute_action(session, {"action": "supply"}, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "success"
    assert r["tx_hash"] == "0xwin"
    assert session.call_tool.call_count == 2


def test_execute_live_supply_all_fail():
    session = AsyncMock()
    fail = MagicMock()
    fi = MagicMock()
    fi.text = json.dumps({"success": False, "error": "rpc down"})
    fail.content = [fi]
    session.call_tool = AsyncMock(return_value=fail)
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "supply_asset": "0x" + "b" * 40,
           "supply_amount": "1000", "max_retries": 2}
    with patch("sentinel.asyncio.sleep", new=AsyncMock()):
        r = asyncio.run(sentinel.execute_action(session, {"action": "supply"}, cfg, Path("data/audit.jsonl")))
    assert r["outcome"] == "failed"
    assert session.call_tool.call_count == 2


# ── run_cycle (integration) ──

def test_run_cycle_mock_rebalance(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": ""}
    record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "success"
    assert record["tx_hash"].startswith("0xMOCK_")
    assert record["decision"]["action"] == "supply"
    assert record["policy"]["allowed"] is True


def test_run_cycle_mock_hold(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "", "withdraw_asset": "",
           "transfer_recipient": "", "supply_amount": "0",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1}
    with patch("sentinel.observe", new=AsyncMock(return_value={"health_factor": 2.0})):
        record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="guardian", mock=True))
    assert record["outcome"] == "noop"
    assert record["decision"]["action"] == "noop"


def test_run_cycle_blocked_by_policy(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": True, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": ""}
    record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "blocked"
    assert record["policy"]["allowed"] is False


# ── event-driven mode ──

def test_observe_with_event():
    obs = asyncio.run(sentinel.observe(None, {"wallet_address": "0x" + "a" * 40, "network": "1"},
                                        mock=True, event={"name": "large_withdrawal", "tx_hash": "0xev"}))
    assert obs["recent_event"]["name"] == "large_withdrawal"
    assert obs["health_factor"] == 1.3  # still reads HF


def test_observe_without_event():
    obs = asyncio.run(sentinel.observe(None, {"wallet_address": "0x" + "a" * 40, "network": "1"}, mock=True))
    assert "recent_event" not in obs


def test_decide_event_triggers_supply():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "0x" + "c" * 40}
    obs = {"health_factor": 2.0, "recent_event": {"name": "large_withdrawal", "tx_hash": "0xev"}}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "supply"
    assert "event" in d["rationale"]


def test_decide_event_overrides_safe_hf():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "0x" + "c" * 40}
    obs = {"health_factor": 999.0, "recent_event": {"name": "collateral_removed"}}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "supply"  # event triggers even with safe HF


def test_decide_event_no_action():
    cfg = {"kill_switch": False, "threshold": 1.5, "supply_asset": "", "withdraw_asset": "", "transfer_recipient": ""}
    obs = {"health_factor": 999.0, "recent_event": {"name": "price_spike"}}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "noop"


def test_run_cycle_with_event(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5, "supply_asset": "0x" + "b" * 40,
           "kill_switch": False, "supply_amount": "1000", "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": ""}
    obs = asyncio.run(sentinel.observe(None, cfg, mock=True,
        event={"name": "large_withdrawal", "tx_hash": "0xev1"}))
    decision = sentinel.decide(obs, cfg)
    policy = sentinel.evaluate_policy(decision, cfg, log)
    assert policy["allowed"] is True
    result = asyncio.run(sentinel.execute_action(None, decision, cfg, log, mock=True))
    assert result["outcome"] == "success"


# ── execution status polling ──

def test_poll_execution_success():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "success", "transactionHash": "0xpoll"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    tx = asyncio.run(sentinel.poll_execution(session, "exec_123"))
    assert tx == "0xpoll"


def test_poll_execution_failed():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "reverted"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    tx = asyncio.run(sentinel.poll_execution(session, "exec_456"))
    assert tx is None


def test_poll_execution_timeout():
    session = AsyncMock()
    result = MagicMock()
    item = MagicMock()
    item.text = json.dumps({"status": "pending"})
    result.content = [item]
    session.call_tool = AsyncMock(return_value=result)
    with patch("sentinel.asyncio.sleep", new=AsyncMock()):
        with patch("sentinel.time.time", side_effect=[0, 0, 70]):
            tx = asyncio.run(sentinel.poll_execution(session, "exec_789", timeout=60))
    assert tx is None


# ── gas-aware dynamic cooldown ──

def test_dynamic_cooldown_no_gas():
    assert sentinel.dynamic_cooldown(120, None) == 120
    assert sentinel.dynamic_cooldown(60, 0) == 60


def test_dynamic_cooldown_low_gas():
    # 10 gwei → 0.5x factor → 60
    assert sentinel.dynamic_cooldown(120, 10) == 60


def test_dynamic_cooldown_normal_gas():
    # 30 gwei → 1x factor → 120
    assert sentinel.dynamic_cooldown(120, 30) == 120


def test_dynamic_cooldown_high_gas():
    # 100 gwei → 3.33x factor → int(120*3.33) = 400
    assert sentinel.dynamic_cooldown(120, 100) == 400


def test_dynamic_cooldown_extreme_gas():
    # 1000 gwei → capped at 5x → 600
    assert sentinel.dynamic_cooldown(120, 1000) == 600


# ── cost-optimized decision ──

def test_compare_actions_prefers_cheaper_gas():
    cfg = {"supply_asset": "0x" + "a" * 40, "withdraw_asset": "0x" + "b" * 40,
           "transfer_recipient": "0x" + "c" * 40}
    obs = {"native_balance_eth": 0.01, "health_factor": 1.2}
    best = sentinel.compare_actions(cfg, obs)
    # transfer is cheapest (21000), should win
    assert best["action"] == "transfer"


def test_compare_actions_skips_unaffordable_action():
    cfg = {"supply_asset": "0x" + "a" * 40}
    obs = {"native_balance_eth": 0}  # zero balance → treated as can't afford
    best = sentinel.compare_actions(cfg, obs)
    assert best is None


def test_compare_actions_returns_rationale():
    cfg = {"supply_asset": "0x" + "a" * 40, "withdraw_asset": "0x" + "b" * 40}
    obs = {"native_balance_eth": 0.05, "health_factor": 1.1}
    best = sentinel.compare_actions(cfg, obs)
    assert "rationale" in best
    assert "gas=" in best["rationale"]
    assert "candidates" in best


def test_decide_uses_comparison_on_breach():
    cfg = {"kill_switch": False, "threshold": 1.5, "enable_cost_optimization": True,
           "supply_asset": "0x" + "a" * 40, "withdraw_asset": "0x" + "b" * 40}
    obs = {"health_factor": 1.2, "native_balance_eth": 0.05}
    d = sentinel.decide(obs, cfg)
    # withdraw (75000) is cheaper than supply (80000)
    assert d["action"] == "withdraw"
    assert "gas=" in d["rationale"]


def test_decide_noop_when_no_affordable_action():
    cfg = {"kill_switch": False, "threshold": 1.5, "enable_cost_optimization": True,
           "supply_asset": "0x" + "a" * 40}
    obs = {"health_factor": 1.0, "native_balance_eth": 0}
    d = sentinel.decide(obs, cfg)
    assert d["action"] == "noop"
    assert "no affordable" in d["rationale"]


def test_compare_actions_supply_vs_withdraw_picks_withdraw():
    cfg = {"supply_asset": "0x" + "a" * 40, "withdraw_asset": "0x" + "b" * 40}
    obs = {"native_balance_eth": 0.1, "health_factor": 1.3}
    best = sentinel.compare_actions(cfg, obs)
    assert best["action"] == "withdraw"  # 75000 < 80000


def test_decide_cost_opt_off_falls_back_to_supply():
    cfg = {"kill_switch": False, "threshold": 1.5, "enable_cost_optimization": False,
           "supply_asset": "0x" + "a" * 40, "withdraw_asset": "0x" + "b" * 40}
    obs = {"health_factor": 1.2, "native_balance_eth": 0.05}
    d = sentinel.decide(obs, cfg)
    # without cost opt, supply is checked first (existing behavior)
    assert d["action"] == "supply"
    assert "gas=" not in d.get("rationale", "")


# ── multi-agent config structure ──

def test_load_config_flat_env_backward_compat(tmp_path, monkeypatch):
    monkeypatch.delenv("WALLET_ADDRESS", raising=False)
    monkeypatch.delenv("NETWORK", raising=False)
    # old style: flat JSON, no nested sections — must still work
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({
        "threshold": 1.2, "network": "1", "wallet_address": "0x" + "a" * 40,
        "supply_asset": "0x" + "b" * 40,
    }))
    cfg = sentinel.load_config(str(path))
    assert cfg["threshold"] == 1.2
    assert cfg["network"] == "1"
    assert cfg["wallet_address"] == "0x" + "a" * 40
    assert cfg["supply_asset"] == "0x" + "b" * 40
    # default kill_switch still applies (not in flat config)
    assert cfg["kill_switch"] is False


def test_load_config_nested_json(tmp_path):
    # new style: nested health_guardian + gas_guardian + policy
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({
        "network": "11155111",
        "wallet_address": "0x" + "a" * 40,
        "health_guardian": {
            "threshold": 1.3, "poll_interval": 30, "enable_cost_optimization": True,
            "supply_asset": "0x" + "b" * 40,
        },
        "gas_guardian": {"gas_threshold_wei": "700000000000000"},
        "policy": {"kill_switch": True, "max_amount_wei": "5000000000000000"},
    }))
    cfg = sentinel.load_config(str(path))
    assert cfg["threshold"] == 1.3
    assert cfg["poll_interval"] == 30
    assert cfg["enable_cost_optimization"] is True
    assert cfg["supply_asset"] == "0x" + "b" * 40
    assert cfg["kill_switch"] is True
    assert cfg["max_amount_wei"] == "5000000000000000"
    assert cfg["network"] == "11155111"


def test_load_config_missing_agent_section_defaults(tmp_path):
    # nested format but no health_guardian section — defaults must hold
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "gas_guardian": {"gas_threshold_wei": "700000000000000"},
        "policy": {"kill_switch": False},
    }))
    cfg = sentinel.load_config(str(path))
    # health_guardian not present → defaults stay
    assert cfg["threshold"] == 1.5
    assert cfg["poll_interval"] == 60
    assert cfg["kill_switch"] is False


def test_config_validation_both_agents(tmp_path):
    # sentinel validates its own config with values pulled from nested format
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({
        "network": "1", "wallet_address": "0x" + "a" * 40,
        "health_guardian": {"threshold": 1.5, "enable_cost_optimization": True},
        "gas_guardian": {"gas_threshold_wei": "500000000000000"},
        "policy": {"kill_switch": False, "max_retries": 3},
    }))
    cfg = sentinel.load_config(str(path))
    sentinel.validate_config(cfg)  # should not raise


# ── onchain intent commitment ──

def test_intent_hash_deterministic():
    h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
    h2 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
    assert h1 == h2
    assert len(h1) == 64  # sha3_256 hex


def test_intent_hash_different_inputs():
    h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
    h2 = sentinel.compute_intent_hash("withdraw", "1000", "0xabc", 1234567890)
    h3 = sentinel.compute_intent_hash("supply", "2000", "0xabc", 1234567890)
    h4 = sentinel.compute_intent_hash("supply", "1000", "0xdef", 1234567890)
    h5 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 9876543210)
    assert all(h != h1 for h in [h2, h3, h4, h5])


def test_verify_intent_match():
    h = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
    assert sentinel.verify_intent(h, "supply", "1000", "0xabc", 1234567890) is True


def test_verify_intent_mismatch():
    h = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
    assert sentinel.verify_intent(h, "withdraw", "1000", "0xabc", 1234567890) is False


def test_intent_logged_before_execution(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": "", "enable_cost_optimization": False}
    record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))

    entries = sentinel.audit_list(log, limit=10)
    # there should be at least 2 entries: the intent_pending then the result
    assert len(entries) >= 2
    # the first (or an earlier) entry should be the intent_pending
    intent_entry = [e for e in entries if e.get("outcome") == "intent_pending"]
    assert len(intent_entry) == 1
    assert intent_entry[0]["intent"] == "pending"
    assert "intent_hash" in intent_entry[0]
    assert intent_entry[0]["action"] == "supply"
    assert intent_entry[0]["amount"] == "1000"
    assert intent_entry[0]["target"] == "0x" + "b" * 40


def test_intent_verified_on_success(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": "", "enable_cost_optimization": False}
    record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))

    assert record["outcome"] == "success"
    assert record["intent_verified"] is True
    assert "intent_hash" in record
    assert len(record["intent_hash"]) == 64


def test_intent_not_verified_on_failure(tmp_path):
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": "", "enable_cost_optimization": False}
    # patch execute to fail
    with patch("sentinel.execute_action", new=AsyncMock(return_value={"outcome": "failed", "error": "rpc down"})):
        record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "failed"
    assert record["intent_verified"] is False


def test_intent_mismatch_detected(tmp_path):
    """If the verified action differs from committed, intent_verified is False."""
    log = tmp_path / "audit.jsonl"
    cfg = {"network": "1", "wallet_address": "0x" + "a" * 40, "threshold": 1.5,
           "kill_switch": False, "supply_asset": "0x" + "b" * 40, "supply_amount": "1000",
           "max_amount_wei": "1000000", "cooldown_seconds": 0,
           "chain_allowlist": ["1"], "recipient_allowlist": [], "max_retries": 1,
           "withdraw_asset": "", "transfer_recipient": "", "enable_cost_optimization": False}

    # patch so the first hash (commit) and second hash (verify) differ
    real_fn = sentinel.compute_intent_hash
    call_count = [0]
    def mismatch_fn(action, amount, target, ts):
        call_count[0] += 1
        if call_count[0] == 2:
            # verification call: return a different hash
            return real_fn("withdraw", amount, target, ts)
        return real_fn(action, amount, target, ts)

    with patch("sentinel.compute_intent_hash", side_effect=mismatch_fn):
        record = asyncio.run(sentinel.run_cycle(None, cfg, log, trigger="manual", mock=True))
    assert record["outcome"] == "success"
    assert record["intent_verified"] is False  # committed supply, verified as withdraw


# ── marketplace listing and workflow ──

def test_listing_json_valid():
    """listing.json exists and has all required fields."""
    listing_path = Path(os.path.dirname(os.path.abspath(__file__))) / "listing.json"
    assert listing_path.exists(), "listing.json not found"
    with open(listing_path) as f:
        listing = json.load(f)
    assert "name" in listing and listing["name"]
    assert "description" in listing and listing["description"]
    assert "price" in listing
    float(listing["price"])  # must be numeric
    assert listing["currency"] == "USDC"
    assert isinstance(listing["networks"], list) and len(listing["networks"]) >= 1
    assert isinstance(listing["actions"], list) and len(listing["actions"]) >= 1
    assert "11155111" in listing["networks"]  # sepolia for testing


def test_workflow_json_valid():
    """workflow.json exists and has a valid structure."""
    workflow_path = Path(os.path.dirname(os.path.abspath(__file__))) / "workflow.json"
    assert workflow_path.exists(), "workflow.json not found"
    with open(workflow_path) as f:
        workflow = json.load(f)
    assert "name" in workflow and workflow["name"]
    assert "trigger" in workflow
    assert workflow["trigger"]["type"] == "schedule"
    assert "cron" in workflow["trigger"]
    assert "nodes" in workflow and isinstance(workflow["nodes"], list)
    assert len(workflow["nodes"]) >= 3
    # all nodes must have an id and type
    for node in workflow["nodes"]:
        assert "id" in node, f"node missing id: {node}"
        assert "type" in node, f"node missing type: {node}"
    # should have at least a trigger and an action node
    types = [n["type"] for n in workflow["nodes"]]
    assert "trigger" in types
    assert "action" in types
    # should have a workflow_id (listed on KeeperHub)
    assert "workflow_id" in workflow
    assert "slug" in workflow


def test_list_agent_script_mock():
    """list_agent.py loads listing.json and runs in mock mode."""
    import subprocess
    script_path = Path(os.path.dirname(os.path.abspath(__file__))) / "scripts" / "list_agent.py"
    assert script_path.exists(), "scripts/list_agent.py not found"
    result = subprocess.run(
        [sys.executable, str(script_path), "--mock"],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, f"list_agent.py failed: {result.stderr}"
    assert "Sentinel" in result.stdout
    assert "0.02" in result.stdout
    assert "mock mode" in result.stdout


# ── CLI command tests (cmd_run, cmd_status, cmd_watch, main) ──

def test_cmd_run_mock(tmp_path, monkeypatch):
    """cmd_run with mock=True runs a cycle and prints the outcome."""
    monkeypatch.setattr(sentinel, "AUDIT_PATH", tmp_path / "audit.jsonl")
    cfg = sentinel.DEFAULT_CONFIG.copy()
    cfg["network"] = "1"
    cfg["wallet_address"] = "0x" + "a" * 40
    cfg["kill_switch"] = True  # forces noop, no MCP needed
    asyncio.run(sentinel.cmd_run(cfg, mock=True))
    # should have written an audit record
    entries = sentinel.audit_list(tmp_path / "audit.jsonl", limit=5)
    assert len(entries) >= 1
    assert entries[-1]["outcome"] == "noop"


def test_cmd_status_with_records(tmp_path, monkeypatch, capsys):
    """cmd_status prints audit records when they exist."""
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"trigger": "manual", "outcome": "success", "tx_hash": "0xabc123", "at": 1700000000})
    sentinel.audit(log, {"trigger": "manual", "outcome": "noop", "at": 1700000001})
    monkeypatch.setattr(sentinel, "AUDIT_PATH", log)
    sentinel.cmd_status()
    out = capsys.readouterr().out
    assert "audit records" in out
    assert "success" in out
    assert "noop" in out


def test_cmd_status_empty(tmp_path, monkeypatch, capsys):
    """cmd_status handles no records gracefully."""
    monkeypatch.setattr(sentinel, "AUDIT_PATH", tmp_path / "nonexistent.jsonl")
    sentinel.cmd_status()
    out = capsys.readouterr().out
    assert "No audit records" in out


def test_cmd_watch_mock_one_iteration(tmp_path, monkeypatch):
    """cmd_watch runs cycles in a loop; test one iteration then stop."""
    monkeypatch.setattr(sentinel, "AUDIT_PATH", tmp_path / "audit.jsonl")
    cfg = sentinel.DEFAULT_CONFIG.copy()
    cfg["network"] = "1"
    cfg["wallet_address"] = "0x" + "a" * 40
    cfg["kill_switch"] = True  # noop, no MCP
    cfg["poll_interval"] = 0  # no sleep

    # run one cycle by interrupting after first iteration
    call_count = [0]
    original_run = sentinel.run_cycle

    async def counting_run(*args, **kwargs):
        call_count[0] += 1
        result = await original_run(*args, **kwargs)
        # raise KeyboardInterrupt after first cycle to stop the loop
        if call_count[0] >= 1:
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(sentinel, "run_cycle", counting_run)
    asyncio.run(sentinel.cmd_watch(cfg, mock=True))
    assert call_count[0] == 1


def test_main_status_command(tmp_path, monkeypatch, capsys):
    """main() dispatches 'status' command to cmd_status."""
    log = tmp_path / "audit.jsonl"
    sentinel.audit(log, {"trigger": "manual", "outcome": "success", "tx_hash": "0xtest", "at": 1700000000})
    monkeypatch.setattr(sentinel, "AUDIT_PATH", log)
    monkeypatch.setattr(sys, "argv", ["sentinel.py", "status"])
    asyncio.run(sentinel.main())
    out = capsys.readouterr().out
    assert "audit records" in out
    assert "success" in out


def test_main_no_args(monkeypatch):
    """main() with no args prints usage and exits."""
    import pytest as _pytest
    monkeypatch.setattr(sys, "argv", ["sentinel.py"])
    with _pytest.raises(SystemExit) as exc_info:
        asyncio.run(sentinel.main())
    assert exc_info.value.code == 1


def test_main_unknown_command(tmp_path, monkeypatch):
    """main() with unknown command exits."""
    import pytest as _pytest
    monkeypatch.delenv("KEEPERHUB_API_KEY", raising=False)
    monkeypatch.setattr(sentinel, "MOCK", True)
    monkeypatch.setattr(sys, "argv", ["sentinel.py", "bogus", "--mock"])
    with _pytest.raises(SystemExit):
        asyncio.run(sentinel.main())


def test_verify_intent_standalone():
    """verify_intent works independently of run_cycle."""
    h = sentinel.compute_intent_hash("transfer", "0", "0xabc", 12345)
    assert sentinel.verify_intent(h, "transfer", "0", "0xabc", 12345) is True
    assert sentinel.verify_intent(h, "supply", "0", "0xabc", 12345) is False
    assert sentinel.verify_intent("wronghash", "transfer", "0", "0xabc", 12345) is False


def test_compute_intent_hash_different_amounts():
    """Different amounts produce different hashes."""
    h1 = sentinel.compute_intent_hash("supply", "100", "0xabc", 1)
    h2 = sentinel.compute_intent_hash("supply", "200", "0xabc", 1)
    assert h1 != h2


def test_compute_intent_hash_different_targets():
    """Different targets produce different hashes."""
    h1 = sentinel.compute_intent_hash("supply", "100", "0xabc", 1)
    h2 = sentinel.compute_intent_hash("supply", "100", "0xdef", 1)
    assert h1 != h2


def test_compute_intent_hash_different_timestamps():
    """Different timestamps produce different hashes."""
    h1 = sentinel.compute_intent_hash("supply", "100", "0xabc", 1000)
    h2 = sentinel.compute_intent_hash("supply", "100", "0xabc", 2000)
    assert h1 != h2





