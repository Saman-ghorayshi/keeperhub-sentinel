"""Real integration tests for sentinel.py and gas_guardian.py.

No mocking of internal functions. Tests use real file I/O (tmpdir),
real config files, real audit logs, real HTTP server, and the built-in
--mock mode for async cycles that would normally need MCP.
"""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sentinel
import gas_guardian
import server

WALLET = "0x" + "a" * 40
WALLET2 = "0x" + "b" * 40


# ── fixtures ──

@pytest.fixture
def tmp_audit(tmp_path):
    return tmp_path / "audit.jsonl"

@pytest.fixture
def cfg():
    return {
        "network": "1",
        "wallet_address": WALLET,
        "threshold": 1.5,
        "poll_interval": 60,
        "max_retries": 3,
        "cooldown_seconds": 0,
        "kill_switch": False,
        "max_amount_wei": "10000000000000000",
        "chain_allowlist": ["1", "8453", "11155111"],
        "recipient_allowlist": [],
        "supply_asset": "0x" + "0" * 40,
        "supply_amount": "1000000",
        "withdraw_asset": "",
        "withdraw_amount": "1000000",
        "transfer_recipient": "",
        "transfer_amount": "1000000000000000",
    }


# ── config: real file I/O ──

class TestConfigReal:

    def test_load_config_creates_default_when_no_file(self, tmp_path):
        p = str(tmp_path / "missing.json")
        cfg = sentinel.load_config(p)
        assert cfg["network"] == "11155111"
        assert cfg["threshold"] == 1.5
        assert cfg["kill_switch"] is False

    def test_load_config_reads_flat_file(self, tmp_path, monkeypatch):
        monkeypatch.delenv("WALLET_ADDRESS", raising=False)
        monkeypatch.delenv("NETWORK", raising=False)
        monkeypatch.delenv("HEALTH_FACTOR_THRESHOLD", raising=False)
        p = tmp_path / "config.json"
        p.write_text(json.dumps({
            "network": "1",
            "wallet_address": WALLET,
            "threshold": 2.0,
            "max_retries": 5,
        }))
        cfg = sentinel.load_config(str(p))
        assert cfg["network"] == "1"
        assert cfg["wallet_address"] == WALLET
        assert cfg["threshold"] == 2.0
        assert cfg["max_retries"] == 5
        # defaults still present
        assert cfg["kill_switch"] is False

    def test_load_config_reads_nested_format(self, tmp_path, monkeypatch):
        monkeypatch.delenv("WALLET_ADDRESS", raising=False)
        monkeypatch.delenv("NETWORK", raising=False)
        monkeypatch.delenv("HEALTH_FACTOR_THRESHOLD", raising=False)
        p = tmp_path / "config.json"
        p.write_text(json.dumps({
            "network": "8453",
            "wallet_address": WALLET,
            "health_guardian": {
                "threshold": 1.2,
                "supply_asset": "0x" + "1" * 40,
            },
            "policy": {
                "kill_switch": True,
                "max_amount_wei": "5000000000000000",
            },
        }))
        cfg = sentinel.load_config(str(p))
        assert cfg["network"] == "8453"
        assert cfg["threshold"] == 1.2
        assert cfg["supply_asset"] == "0x" + "1" * 40
        assert cfg["kill_switch"] is True
        assert cfg["max_amount_wei"] == "5000000000000000"

    def test_load_config_env_overrides(self, tmp_path, monkeypatch):
        p = tmp_path / "config.json"
        p.write_text(json.dumps({"network": "1", "wallet_address": WALLET}))
        monkeypatch.setenv("WALLET_ADDRESS", WALLET2)
        monkeypatch.setenv("NETWORK", "8453")
        monkeypatch.setenv("HEALTH_FACTOR_THRESHOLD", "3.0")
        cfg = sentinel.load_config(str(p))
        assert cfg["wallet_address"] == WALLET2
        assert cfg["network"] == "8453"
        assert cfg["threshold"] == 3.0

    def test_validate_config_rejects_bad_wallet(self, cfg):
        cfg["wallet_address"] = "0xshort"
        with pytest.raises(ValueError, match="bad wallet"):
            sentinel.validate_config(cfg)

    def test_validate_config_rejects_empty_wallet(self, cfg):
        cfg["wallet_address"] = ""
        with pytest.raises(ValueError, match="not set"):
            sentinel.validate_config(cfg)

    def test_validate_config_rejects_bad_network(self, cfg):
        cfg["network"] = "999"
        with pytest.raises(ValueError, match="unsupported network"):
            sentinel.validate_config(cfg)

    def test_validate_config_rejects_zero_threshold(self, cfg):
        cfg["threshold"] = 0
        with pytest.raises(ValueError, match="positive"):
            sentinel.validate_config(cfg)

    def test_validate_config_rejects_zero_retries(self, cfg):
        cfg["max_retries"] = 0
        with pytest.raises(ValueError, match="at least 1"):
            sentinel.validate_config(cfg)

    def test_validate_config_accepts_valid(self, cfg):
        sentinel.validate_config(cfg)  # should not raise


# ── audit: real file I/O ──

class TestAuditReal:

    def test_audit_writes_real_line(self, tmp_audit):
        sentinel.audit(tmp_audit, {"outcome": "success", "tx_hash": "0xabc"})
        content = tmp_audit.read_text()
        lines = content.strip().split("\n")
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["outcome"] == "success"
        assert entry["tx_hash"] == "0xabc"
        assert "id" in entry
        assert "at" in entry

    def test_audit_appends_multiple(self, tmp_audit):
        for i in range(5):
            sentinel.audit(tmp_audit, {"outcome": "noop", "i": i})
        lines = tmp_audit.read_text().strip().split("\n")
        assert len(lines) == 5
        for i, line in enumerate(lines):
            assert json.loads(line)["i"] == i

    def test_audit_creates_parent_dirs(self, tmp_path):
        p = tmp_path / "deep" / "nested" / "audit.jsonl"
        sentinel.audit(p, {"outcome": "test"})
        assert p.exists()

    def test_audit_list_reads_back(self, tmp_audit):
        for i in range(10):
            sentinel.audit(tmp_audit, {"outcome": "noop", "idx": i})
        entries = sentinel.audit_list(tmp_audit, limit=3)
        assert len(entries) == 3
        assert entries[0]["idx"] == 7
        assert entries[2]["idx"] == 9

    def test_audit_list_empty_when_no_file(self, tmp_path):
        p = tmp_path / "noexist.jsonl"
        assert sentinel.audit_list(p) == []

    def test_last_success_time_finds_real_entry(self, tmp_audit):
        sentinel.audit(tmp_audit, {"outcome": "noop"})
        sentinel.audit(tmp_audit, {"outcome": "success", "tx_hash": "0xreal123"})
        sentinel.audit(tmp_audit, {"outcome": "blocked"})
        t = sentinel.last_success_time(tmp_audit)
        assert t is not None
        assert isinstance(t, float)

    def test_last_success_time_returns_none_when_no_success(self, tmp_audit):
        sentinel.audit(tmp_audit, {"outcome": "noop"})
        sentinel.audit(tmp_audit, {"outcome": "blocked"})
        assert sentinel.last_success_time(tmp_audit) is None


# ── parse_health_factor: pure arithmetic ──

class TestParseHealthFactor:

    def test_normal_value(self):
        assert sentinel.parse_health_factor("1500000000000000000") == 1.5

    def test_below_one(self):
        assert sentinel.parse_health_factor("800000000000000000") == 0.8

    def test_max_uint256_is_infinity(self):
        assert sentinel.parse_health_factor(str(sentinel.MAX_UINT256)) == float("inf")

    def test_integer_string(self):
        assert sentinel.parse_health_factor(2000000000000000000) == 2.0


# ── decide: pure logic ──

class TestDecideReal:

    def test_safe_hf_returns_noop(self, cfg):
        obs = {"health_factor": 2.0}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "noop"
        assert "2.0000 >= 1.5" in d["rationale"]

    def test_low_hf_triggers_supply(self, cfg):
        obs = {"health_factor": 1.0, "native_balance_eth": 0.1}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "supply"
        assert "1.0000 < 1.5" in d["rationale"]

    def test_low_hf_no_supply_falls_to_withdraw(self, cfg):
        cfg["supply_asset"] = ""
        cfg["withdraw_asset"] = "0x" + "2" * 40
        obs = {"health_factor": 1.0, "native_balance_eth": 0.1}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "withdraw"

    def test_low_hf_no_actions_returns_noop(self, cfg):
        cfg["supply_asset"] = ""
        cfg["withdraw_asset"] = ""
        cfg["transfer_recipient"] = ""
        obs = {"health_factor": 1.0, "native_balance_eth": 0.1}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "noop"
        assert "no action configured" in d["rationale"]

    def test_event_overrides_safe_hf(self, cfg):
        obs = {"health_factor": 5.0, "recent_event": {"name": "withdraw", "tx_hash": "0xabc"}}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "supply"
        assert "event: withdraw" in d["rationale"]

    def test_cost_optimization_picks_cheapest(self, cfg):
        cfg["enable_cost_optimization"] = True
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["withdraw_asset"] = "0x" + "2" * 40
        cfg["transfer_recipient"] = WALLET2
        obs = {"health_factor": 1.0, "native_balance_eth": 0.001}
        d = sentinel.decide(obs, cfg)
        # transfer is cheapest (21000 gas)
        assert d["action"] == "transfer"

    def test_cost_optimization_filters_unaffordable(self, cfg):
        cfg["enable_cost_optimization"] = True
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["withdraw_asset"] = "0x" + "2" * 40
        cfg["transfer_recipient"] = ""
        obs = {"health_factor": 1.0, "native_balance_eth": 0}
        d = sentinel.decide(obs, cfg)
        assert d["action"] == "noop"
        assert "no affordable" in d["rationale"]


# ── compare_actions: pure logic ──

class TestCompareActions:

    def test_picks_cheapest_gas(self, cfg):
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["withdraw_asset"] = "0x" + "2" * 40
        cfg["transfer_recipient"] = WALLET2
        obs = {"native_balance_eth": 0.1}
        result = sentinel.compare_actions(cfg, obs)
        assert result["action"] == "transfer"
        assert "gas=21000" in result["rationale"]

    def test_returns_none_when_no_actions(self, cfg):
        cfg["supply_asset"] = ""
        cfg["withdraw_asset"] = ""
        cfg["transfer_recipient"] = ""
        assert sentinel.compare_actions(cfg, {"native_balance_eth": 1.0}) is None

    def test_returns_none_when_unaffordable(self, cfg):
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["withdraw_asset"] = ""
        cfg["transfer_recipient"] = ""
        result = sentinel.compare_actions(cfg, {"native_balance_eth": 0})
        assert result is None

    def test_ranked_order_by_cost(self, cfg):
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["withdraw_asset"] = "0x" + "2" * 40
        cfg["transfer_recipient"] = WALLET2
        obs = {"native_balance_eth": 0.1}
        result = sentinel.compare_actions(cfg, obs)
        assert result["candidates"] == ["transfer", "withdraw", "supply"]


# ── evaluate_policy: real file I/O for cooldown ──

class TestEvaluatePolicyReal:

    def test_allows_supply(self, cfg, tmp_audit):
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is True
        assert result["reasons"] == []

    def test_kill_switch_blocks(self, cfg, tmp_audit):
        cfg["kill_switch"] = True
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("kill switch" in r for r in result["reasons"])

    def test_noop_not_blocked_by_kill_switch(self, cfg, tmp_audit):
        cfg["kill_switch"] = True
        decision = {"action": "noop", "rationale": "safe"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is True

    def test_chain_not_in_allowlist_blocks(self, cfg, tmp_audit):
        cfg["network"] = "999"
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("not allowlisted" in r for r in result["reasons"])

    def test_transfer_recipient_not_in_allowlist_blocks(self, cfg, tmp_audit):
        cfg["transfer_recipient"] = WALLET2
        cfg["recipient_allowlist"] = ["0x" + "c" * 40]
        decision = {"action": "transfer", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("not allowlisted" in r for r in result["reasons"])

    def test_transfer_no_recipient_blocks(self, cfg, tmp_audit):
        cfg["transfer_recipient"] = ""
        decision = {"action": "transfer", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("recipient not set" in r for r in result["reasons"])

    def test_amount_exceeds_max_blocks(self, cfg, tmp_audit):
        cfg["supply_amount"] = "99999999999999999999"
        cfg["max_amount_wei"] = "10000000000000000"
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("exceeds max" in r for r in result["reasons"])

    def test_cooldown_blocks_after_recent_success(self, cfg, tmp_audit):
        cfg["cooldown_seconds"] = 3600
        # write a real success entry
        sentinel.audit(tmp_audit, {"outcome": "success", "tx_hash": "0xreal"})
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("cooldown" in r for r in result["reasons"])

    def test_cooldown_allows_when_expired(self, cfg, tmp_audit):
        cfg["cooldown_seconds"] = 1
        # write a success entry with an old timestamp
        entry = {"outcome": "success", "tx_hash": "0xreal", "at": time.time() - 100}
        tmp_audit.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_audit, "a") as f:
            f.write(json.dumps(entry) + "\n")
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is True

    def test_invalid_amount_blocks(self, cfg, tmp_audit):
        cfg["supply_amount"] = "not_a_number"
        decision = {"action": "supply", "rationale": "test"}
        result = sentinel.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is False
        assert any("invalid amount" in r for r in result["reasons"])


# ── intent hash: real crypto ──

class TestIntentHashReal:

    def test_deterministic_hash(self):
        h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        h2 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        assert h1 == h2
        assert len(h1) == 64  # sha3_256 hex

    def test_different_action_different_hash(self):
        h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        h2 = sentinel.compute_intent_hash("withdraw", "1000", "0xabc", 1234567890)
        assert h1 != h2

    def test_different_amount_different_hash(self):
        h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        h2 = sentinel.compute_intent_hash("supply", "2000", "0xabc", 1234567890)
        assert h1 != h2

    def test_different_timestamp_different_hash(self):
        h1 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        h2 = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567891)
        assert h1 != h2

    def test_verify_returns_true_on_match(self):
        h = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        assert sentinel.verify_intent(h, "supply", "1000", "0xabc", 1234567890) is True

    def test_verify_returns_false_on_mismatch(self):
        h = sentinel.compute_intent_hash("supply", "1000", "0xabc", 1234567890)
        assert sentinel.verify_intent(h, "withdraw", "1000", "0xabc", 1234567890) is False

    def test_hash_uses_sha3_not_sha2(self):
        import hashlib
        h_sha3 = sentinel.compute_intent_hash("supply", "1", "0xa", 1)
        h_sha2 = hashlib.sha256(b"supply|1|0xa|1").hexdigest()
        assert h_sha3 != h_sha2, "intent hash should use SHA3-256, not SHA-256"


# ── dynamic_cooldown: pure arithmetic ──

class TestDynamicCooldown:

    def test_no_gas_returns_base(self):
        assert sentinel.dynamic_cooldown(120, None) == 120
        assert sentinel.dynamic_cooldown(120, 0) == 120

    def test_30_gwei_returns_base(self):
        assert sentinel.dynamic_cooldown(120, 30) == 120

    def test_100_gwei_scales_up(self):
        result = sentinel.dynamic_cooldown(120, 100)
        assert result > 120
        assert result == int(120 * (100 / 30))

    def test_clamped_at_5x(self):
        result = sentinel.dynamic_cooldown(120, 1000)
        assert result == 120 * 5

    def test_clamped_at_0_5x(self):
        result = sentinel.dynamic_cooldown(120, 1)
        assert result == int(120 * 0.5)


# ── run_cycle with built-in mock mode ──

class TestRunCycleMock:

    def test_mock_cycle_low_hf_triggers_action(self, cfg, tmp_audit):
        cfg["supply_asset"] = "0x" + "0" * 40
        cfg["supply_amount"] = "1000000"
        # mock mode: observe returns HF=1.3 which is below threshold=1.5
        record = asyncio.run(sentinel.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        assert record["outcome"] == "success"
        assert record["tx_hash"] is not None
        assert "intent_hash" in record
        assert record["intent_verified"] is True
        # audit trail should have entries
        entries = sentinel.audit_list(tmp_audit)
        assert len(entries) >= 2  # intent_pending + final record

    def test_mock_cycle_safe_hf_returns_noop(self, cfg, tmp_audit):
        cfg["threshold"] = 1.0
        # mock: HF=1.3, threshold=1.0 -> noop
        record = asyncio.run(sentinel.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        assert record["outcome"] == "noop"

    def test_mock_cycle_kill_switch_blocks(self, cfg, tmp_audit):
        cfg["kill_switch"] = True
        cfg["supply_asset"] = "0x" + "0" * 40
        record = asyncio.run(sentinel.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        assert record["outcome"] == "blocked"

    def test_mock_cycle_writes_real_audit(self, cfg, tmp_audit):
        asyncio.run(sentinel.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        assert tmp_audit.exists()
        lines = tmp_audit.read_text().strip().split("\n")
        assert len(lines) >= 1
        # each line must be valid JSON
        for line in lines:
            json.loads(line)

    def test_mock_cycle_intent_pending_logged_before_result(self, cfg, tmp_audit):
        cfg["supply_asset"] = "0x" + "0" * 40
        asyncio.run(sentinel.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        entries = sentinel.audit_list(tmp_audit, limit=100)
        # find the intent_pending entry
        pending = [e for e in entries if e.get("intent") == "pending"]
        assert len(pending) >= 1
        assert pending[0]["action"] == "supply"
        assert "intent_hash" in pending[0]
        # the final entry should have intent_verified=True
        final = entries[-1]
        assert final.get("intent_verified") is True


# ── gas_guardian: real tests ──

class TestGasGuardianConfig:

    def test_load_config_defaults(self, tmp_path):
        p = str(tmp_path / "missing.json")
        cfg = gas_guardian.load_config(p)
        assert cfg["gas_threshold_wei"] == "500000000000000"
        assert cfg["gas_topup_amount_wei"] == "1000000000000000"

    def test_load_config_nested(self, tmp_path):
        p = tmp_path / "config.json"
        p.write_text(json.dumps({
            "network": "1",
            "wallet_address": WALLET,
            "gas_guardian": {
                "gas_threshold_wei": "200000000000000",
                "gas_source_wallet": WALLET2,
            },
            "policy": {"kill_switch": True},
        }))
        cfg = gas_guardian.load_config(str(p))
        assert cfg["gas_threshold_wei"] == "200000000000000"
        assert cfg["gas_source_wallet"] == WALLET2
        assert cfg["kill_switch"] is True

    def test_validate_rejects_bad_wallet(self):
        cfg = {"wallet_address": "0xshort", "gas_threshold_wei": "1", "gas_topup_amount_wei": "1"}
        with pytest.raises(ValueError):
            gas_guardian.validate_config(cfg)

    def test_validate_rejects_non_integer_wei(self):
        cfg = {"wallet_address": WALLET, "gas_threshold_wei": "abc", "gas_topup_amount_wei": "1"}
        with pytest.raises(ValueError, match="integer strings"):
            gas_guardian.validate_config(cfg)


class TestGasGuardianDecide:

    def test_balance_above_threshold_noop(self):
        obs = {"balance_wei": "1000000000000000"}
        cfg = {"gas_threshold_wei": "500000000000000"}
        d = gas_guardian.decide_topup(obs, cfg)
        assert d["action"] == "noop"

    def test_balance_below_threshold_no_source_warns(self):
        obs = {"balance_wei": "100000000000000"}
        cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": ""}
        d = gas_guardian.decide_topup(obs, cfg)
        assert d["action"] == "warn"

    def test_balance_below_threshold_with_source_topup(self):
        obs = {"balance_wei": "100000000000000"}
        cfg = {"gas_threshold_wei": "500000000000000", "gas_source_wallet": WALLET2}
        d = gas_guardian.decide_topup(obs, cfg)
        assert d["action"] == "topup"


class TestGasGuardianPolicy:

    def test_allows_topup(self, tmp_path):
        decision = {"action": "topup", "rationale": "test"}
        cfg = {"kill_switch": False, "gas_source_wallet": WALLET2, "cooldown_seconds": 0}
        tmp_audit = tmp_path / "audit.jsonl"
        result = gas_guardian.evaluate_policy(decision, cfg, tmp_audit)
        assert result["allowed"] is True

    def test_kill_switch_blocks_topup(self):
        decision = {"action": "topup", "rationale": "test"}
        cfg = {"kill_switch": True, "gas_source_wallet": WALLET2, "cooldown_seconds": 0}
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            tmp_audit = Path(f.name)
        try:
            os.unlink(tmp_audit)
            result = gas_guardian.evaluate_policy(decision, cfg, tmp_audit)
            assert result["allowed"] is False
        finally:
            if tmp_audit.exists():
                os.unlink(tmp_audit)

    def test_bad_source_wallet_blocks(self):
        decision = {"action": "topup", "rationale": "test"}
        cfg = {"kill_switch": False, "gas_source_wallet": "0xshort", "cooldown_seconds": 0}
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            tmp_audit = Path(f.name)
        try:
            os.unlink(tmp_audit)
            result = gas_guardian.evaluate_policy(decision, cfg, tmp_audit)
            assert result["allowed"] is False
            assert any("bad source wallet" in r for r in result["reasons"])
        finally:
            if tmp_audit.exists():
                os.unlink(tmp_audit)


class TestGasGuardianAudit:

    def test_audit_writes_and_tags_agent(self, tmp_path):
        p = tmp_path / "audit.jsonl"
        gas_guardian.audit(p, {"outcome": "success", "tx_hash": "0xgas"})
        entry = json.loads(p.read_text().strip())
        assert entry["agent"] == "gas_guardian"
        assert entry["tx_hash"] == "0xgas"

    def test_audit_list_filters_by_agent(self, tmp_path):
        p = tmp_path / "audit.jsonl"
        gas_guardian.audit(p, {"outcome": "success"})
        sentinel.audit(p, {"outcome": "noop"})
        gas_guardian.audit(p, {"outcome": "noop"})
        gg_entries = gas_guardian.audit_list(p, agent_only=True)
        assert all(e.get("agent") == "gas_guardian" for e in gg_entries)
        assert len(gg_entries) == 2

    def test_last_topup_time_finds_real(self, tmp_path):
        p = tmp_path / "audit.jsonl"
        gas_guardian.audit(p, {"outcome": "noop"})
        gas_guardian.audit(p, {"outcome": "success", "tx_hash": "0xreal"})
        t = gas_guardian.last_topup_time(p)
        assert t is not None


class TestGasGuardianRunCycleMock:

    def test_mock_cycle_triggers_topup(self, tmp_audit):
        cfg = {
            "network": "1",
            "wallet_address": WALLET,
            "gas_threshold_wei": "500000000000000",
            "gas_topup_amount_wei": "1000000000000000",
            "gas_source_wallet": WALLET2,
            "cooldown_seconds": 0,
            "kill_switch": False,
            "max_retries": 3,
        }
        record = asyncio.run(gas_guardian.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        # mock balance=100000000000000 < threshold=500000000000000, source set -> topup
        assert record["outcome"] == "success"
        assert record["tx_hash"] is not None
        assert "amount_wei" in record

    def test_mock_cycle_no_source_warns(self, tmp_audit):
        cfg = {
            "network": "1",
            "wallet_address": WALLET,
            "gas_threshold_wei": "500000000000000",
            "gas_topup_amount_wei": "1000000000000000",
            "gas_source_wallet": "",
            "cooldown_seconds": 0,
            "kill_switch": False,
            "max_retries": 3,
        }
        record = asyncio.run(gas_guardian.run_cycle(
            None, cfg, tmp_audit, trigger="test", mock=True
        ))
        assert record["outcome"] == "warn"


# ── server: real HTTP ──

class TestServerReal:

    def test_post_run_requires_payment(self):
        """POST /run without X-Payment header returns 402."""
        import threading
        port = 18420
        srv = __import__("http.server", fromlist=["HTTPServer"])
        # use mock mode
        original_argv = sys.argv[:]
        sys.argv = ["server.py", "--mock"]
        try:
            httpd = srv.HTTPServer(("127.0.0.1", port), server.X402Handler)
            t = threading.Thread(target=httpd.serve_forever)
            t.daemon = True
            t.start()
            import urllib.request
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/run",
                data=b'{}',
                method='POST',
            )
            try:
                resp = urllib.request.urlopen(req)
                assert False, "should have raised 402"
            except urllib.error.HTTPError as e:
                assert e.code == 402
                body = json.loads(e.read())
                assert body["error"] == "payment required"
                assert body["protocol"] == "x402"
            finally:
                httpd.shutdown()
        finally:
            sys.argv = original_argv

    def test_get_status_returns_entries(self):
        """GET /status returns JSON with entries list."""
        import threading
        import urllib.request
        port = 18421
        sys.argv = ["server.py", "--mock"]
        try:
            httpd = __import__("http.server", fromlist=["HTTPServer"]).HTTPServer(
                ("127.0.0.1", port), server.X402Handler)
            t = threading.Thread(target=httpd.serve_forever)
            t.daemon = True
            t.start()
            resp = urllib.request.urlopen(f"http://127.0.0.1:{port}/status")
            assert resp.code == 200
            body = json.loads(resp.read())
            assert "entries" in body
            assert "count" in body
            httpd.shutdown()
        finally:
            pass

    def test_get_api_status_returns_structured(self):
        """GET /api/status returns agent statuses and wallet info."""
        import threading
        import urllib.request
        port = 18422
        sys.argv = ["server.py", "--mock"]
        try:
            httpd = __import__("http.server", fromlist=["HTTPServer"]).HTTPServer(
                ("127.0.0.1", port), server.X402Handler)
            t = threading.Thread(target=httpd.serve_forever)
            t.daemon = True
            t.start()
            # write a real audit entry first so there's data
            sentinel.AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            sentinel.audit(sentinel.AUDIT_PATH, {
                "outcome": "noop",
                "observation": {"health_factor": 1.3},
                "trigger": "test",
            })
            resp = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status")
            assert resp.code == 200
            body = json.loads(resp.read())
            assert "wallet" in body
            assert "agents" in body
            assert "health_guardian" in body["agents"]
            assert "gas_guardian" in body["agents"]
            httpd.shutdown()
        finally:
            pass

    def test_unknown_path_returns_404(self):
        import threading
        import urllib.request
        port = 18423
        sys.argv = ["server.py", "--mock"]
        try:
            httpd = __import__("http.server", fromlist=["HTTPServer"]).HTTPServer(
                ("127.0.0.1", port), server.X402Handler)
            t = threading.Thread(target=httpd.serve_forever)
            t.daemon = True
            t.start()
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/unknown")
                assert False
            except urllib.error.HTTPError as e:
                assert e.code == 404
            httpd.shutdown()
        finally:
            pass
