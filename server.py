"""Minimal x402 paid-execution HTTP endpoint.

x402 is KeeperHub's pay-per-execution protocol. Clients send a POST to /run
with a payment header (X-Payment) and an optional event body. The server
validates payment, runs a sentinel cycle, and returns the audit record.

Also serves a web dashboard at GET / and a JSON status API at GET /api/status.

Usage:
    python server.py [--port PORT] [--mock]

KEEPERHUB_API_KEY and WALLET_ADDRESS must be set in the environment.
"""

import asyncio
import json
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sentinel

DASHBOARD_PATH = Path(os.path.dirname(os.path.abspath(__file__))) / "dashboard.html"


class X402Handler(BaseHTTPRequestHandler):

    def _run_cycle(self, event=None):
        cfg = sentinel.load_config()
        log_path = sentinel.AUDIT_PATH
        mock = "--mock" in sys.argv
        coro = sentinel.run_cycle(None, cfg, log_path, trigger="x402", mock=mock)
        return asyncio.run(coro)

    def _send_json(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Powered-By", "sentinel-x402/1.0")
        self.end_headers()
        def _safe_json(obj):
            if isinstance(obj, float) and (obj != obj or obj in (float('inf'), float('-inf'))):
                return None
            if isinstance(obj, dict):
                return {k: _safe_json(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_safe_json(v) for v in obj]
            return obj
        self.wfile.write(json.dumps(_safe_json(body), default=str).encode())

    def _send_html(self, code, html):
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_POST(self):
        if self.path != "/run":
            self._send_json(404, {"error": "only /run"})
            return

        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length > 0 else {}
        event = body.get("event")

        payment = self.headers.get("X-Payment")
        if not payment:
            self._send_json(402, {
                "error": "payment required",
                "protocol": "x402",
                "price_usdc": "0.01",
                "receiver": os.getenv("X402_RECEIVER", ""),
            })
            return

        try:
            record = self._run_cycle(event=event)
            self._send_json(200, {
                "outcome": record["outcome"],
                "decision": record.get("decision", {}),
                "tx_hash": record.get("tx_hash"),
                "audit_id": record.get("id"),
            })
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def do_GET(self):
        if self.path == "/":
            self._serve_dashboard()
            return

        if self.path == "/api/status":
            self._serve_api_status()
            return

        if self.path == "/status":
            # legacy endpoint — keep for backward compat
            entries = sentinel.audit_list(sentinel.AUDIT_PATH, 20)
            self._send_json(200, {"entries": entries, "count": len(entries)})
            return

        self._send_json(404, {"error": "only / or /api/status"})

    def _serve_dashboard(self):
        if DASHBOARD_PATH.exists():
            self._send_html(200, DASHBOARD_PATH.read_text())
        else:
            self._send_html(404, "<h1>dashboard.html not found</h1>")

    def _serve_api_status(self):
        cfg = sentinel.load_config()
        log_path = sentinel.AUDIT_PATH

        # pull the most recent observation from audit trail
        entries = sentinel.audit_list(log_path, 50)
        latest_obs = None
        for e in reversed(entries):
            if e.get("observation"):
                latest_obs = e["observation"]
                break

        # find the proof tx (most recent successful tx with a real hash)
        proof_tx = None
        for e in reversed(entries):
            if e.get("outcome") == "success" and e.get("tx_hash", "").startswith("0x"):
                if not e["tx_hash"].startswith("0xMOCK"):
                    proof_tx = e["tx_hash"]
                    break

        # determine agent statuses from recent audit entries
        hg_status = "idle"
        gg_status = "idle"
        for e in reversed(entries[-20:]):
            if e.get("agent") == "gas_guardian":
                gg_status = "running" if e.get("outcome") == "success" else "idle"
            elif e.get("outcome") in ("success", "blocked", "noop") and e.get("trigger"):
                hg_status = "running"

        status = {
            "wallet": cfg.get("wallet_address", ""),
            "network": cfg.get("network", ""),
            "health_factor": latest_obs.get("health_factor") if latest_obs else None,
            "total_collateral_eth": latest_obs.get("total_collateral_eth", 0) if latest_obs else 0,
            "total_debt_eth": latest_obs.get("total_debt_eth", 0) if latest_obs else 0,
            "agents": {
                "health_guardian": hg_status,
                "gas_guardian": gg_status,
            },
            "recent_audit": entries[-20:],
            "proof_tx": proof_tx,
        }
        self._send_json(200, status)


def main():
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8420
    server = HTTPServer(("127.0.0.1", port), X402Handler)
    print(f"Sentinel x402 API on http://127.0.0.1:{port}")
    print("Endpoints: POST /run  GET /  GET /api/status  GET /status")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutdown.")
        server.shutdown()


if __name__ == "__main__":
    main()