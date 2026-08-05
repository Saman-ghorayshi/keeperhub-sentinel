import json
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server
import sentinel


def build_handler(path="/", payment=None, body=b""):
    """Build a mock handler with a given request state."""
    h = MagicMock()
    h.path = path
    h.headers = MagicMock()

    headers = {
        "Content-Length": str(len(body)),
    }
    if payment:
        headers["X-Payment"] = payment

    h.headers.get.side_effect = lambda k, d=None: headers.get(k, d)

    h.rfile = MagicMock()
    h.rfile.read.return_value = body

    h._run_cycle = MagicMock(return_value={
        "outcome": "success",
        "decision": {"action": "supply"},
        "tx_hash": "0xabc",
        "id": "test-id",
    })

    # capture send output
    h._send_output = {}
    h._send_json = MagicMock(side_effect=lambda code, body: h._send_output.update(code=code, body=body))
    return h


def test_returns_402_when_no_payment():
    h = build_handler(path="/run")
    server.X402Handler.do_POST(h)
    assert h._send_output["code"] == 402
    assert h._send_output["body"]["error"] == "payment required"


def test_accepts_paid_request():
    h = build_handler(path="/run", payment="proof_0x123")
    server.X402Handler.do_POST(h)
    assert h._send_output["code"] == 200
    assert h._send_output["body"]["outcome"] == "success"


def test_404_on_wrong_path():
    h = build_handler(path="/random")
    server.X402Handler.do_POST(h)
    assert h._send_output["code"] == 404


def test_500_on_agent_crash():
    h = build_handler(path="/run", payment="ok")
    h._run_cycle.side_effect = RuntimeError("boom")
    server.X402Handler.do_POST(h)
    assert h._send_output["code"] == 500
    assert "boom" in h._send_output["body"]["error"]


def test_blocked_outcome_passed_through():
    h = build_handler(path="/run", payment="x")
    h._run_cycle.return_value = {"outcome": "blocked", "decision": {"action": "supply"}, "id": "blk-id"}
    server.X402Handler.do_POST(h)
    assert h._send_output["code"] == 200
    assert h._send_output["body"]["outcome"] == "blocked"


# ── dashboard and api/status ──

def _build_get_handler(path="/"):
    """Build a real handler instance for GET requests (no socket needed)."""
    h = server.X402Handler.__new__(server.X402Handler)
    h.path = path
    return h


def test_dashboard_html_served_at_root():
    h = _build_get_handler(path="/")
    captured = {}
    h._send_html = lambda code, html: captured.update(code=code, body=html)
    server.X402Handler.do_GET(h)
    assert captured["code"] == 200
    assert "Sentinel Dashboard" in captured["body"]
    assert "Health Factor" in captured["body"]


def test_dashboard_not_found_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DASHBOARD_PATH", tmp_path / "missing.html")
    h = _build_get_handler(path="/")
    captured = {}
    h._send_html = lambda code, html: captured.update(code=code, body=html)
    server.X402Handler.do_GET(h)
    assert captured["code"] == 404


def test_api_status_returns_wallet_data(monkeypatch):
    monkeypatch.setattr(sentinel, "load_config", lambda: {
        "wallet_address": "0x" + "a" * 40,
        "network": "11155111",
    })
    monkeypatch.setattr(sentinel, "audit_list", lambda path, limit=20: [])
    h = _build_get_handler(path="/api/status")
    captured = {}
    h._send_json = lambda code, body: captured.update(code=code, body=body)
    server.X402Handler.do_GET(h)
    assert captured["code"] == 200
    body = captured["body"]
    assert body["wallet"] == "0x" + "a" * 40
    assert body["network"] == "11155111"
    assert "health_factor" in body
    assert "total_collateral_eth" in body
    assert "total_debt_eth" in body


def test_api_status_includes_audit_entries(monkeypatch):
    monkeypatch.setattr(sentinel, "load_config", lambda: {
        "wallet_address": "0x" + "a" * 40, "network": "1",
    })
    fake_entries = [
        {"outcome": "success", "tx_hash": "0xabc", "trigger": "manual", "at": 1000},
        {"outcome": "noop", "trigger": "guardian", "at": 1001},
    ]
    monkeypatch.setattr(sentinel, "audit_list", lambda path, limit=20: fake_entries)
    h = _build_get_handler(path="/api/status")
    captured = {}
    h._send_json = lambda code, body: captured.update(code=code, body=body)
    server.X402Handler.do_GET(h)
    assert captured["code"] == 200
    body = captured["body"]
    assert "recent_audit" in body
    assert len(body["recent_audit"]) == 2


def test_api_status_includes_agent_states(monkeypatch):
    monkeypatch.setattr(sentinel, "load_config", lambda: {
        "wallet_address": "0x" + "a" * 40, "network": "1",
    })
    fake_entries = [
        {"outcome": "success", "tx_hash": "0x1", "trigger": "manual", "at": 1000, "agent": "gas_guardian"},
    ]
    monkeypatch.setattr(sentinel, "audit_list", lambda path, limit=20: fake_entries)
    h = _build_get_handler(path="/api/status")
    captured = {}
    h._send_json = lambda code, body: captured.update(code=code, body=body)
    server.X402Handler.do_GET(h)
    body = captured["body"]
    assert "agents" in body
    assert body["agents"]["gas_guardian"] == "running"


def test_api_status_includes_proof_tx(monkeypatch):
    monkeypatch.setattr(sentinel, "load_config", lambda: {
        "wallet_address": "0x" + "a" * 40, "network": "1",
    })
    fake_entries = [
        {"outcome": "success", "tx_hash": "0xRealTx1234567890abcdef", "trigger": "manual", "at": 1000},
        {"outcome": "success", "tx_hash": "0xMOCK_123", "trigger": "mock", "at": 999},
    ]
    monkeypatch.setattr(sentinel, "audit_list", lambda path, limit=20: fake_entries)
    h = _build_get_handler(path="/api/status")
    captured = {}
    h._send_json = lambda code, body: captured.update(code=code, body=body)
    server.X402Handler.do_GET(h)
    body = captured["body"]
    assert body["proof_tx"] == "0xRealTx1234567890abcdef"
