"""List the Sentinel agent on the KeeperHub marketplace.

Reads listing.json, connects to KeeperHub MCP, and calls the create_listing
tool (or list_integrations + relevant tool) to publish the agent.

Usage:
    python scripts/list_agent.py [--mock]

In mock mode, prints what would be listed without hitting the network.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MOCK = "--mock" in sys.argv

LISTING_PATH = Path(__file__).resolve().parent.parent / "listing.json"


def load_listing():
    """Load and validate the listing.json file."""
    if not LISTING_PATH.exists():
        raise FileNotFoundError(f"listing.json not found at {LISTING_PATH}")
    with open(LISTING_PATH) as f:
        listing = json.load(f)
    # validate required fields
    required = ["name", "description", "price", "currency", "networks", "actions"]
    missing = [f for f in required if f not in listing]
    if missing:
        raise ValueError(f"listing.json missing fields: {missing}")
    if not isinstance(listing["networks"], list) or not listing["networks"]:
        raise ValueError("networks must be a non-empty list")
    if not isinstance(listing["actions"], list) or not listing["actions"]:
        raise ValueError("actions must be a non-empty list")
    try:
        float(listing["price"])
    except (ValueError, TypeError):
        raise ValueError(f"price must be a number, got: {listing['price']}")
    return listing


async def create_listing_via_mcp(listing):
    """Connect to KeeperHub MCP and create the listing."""
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    import httpx

    mcp_url = os.getenv("KEEPERHUB_MCP_URL", "https://app.keeperhub.com/mcp")
    api_key = os.getenv("KEEPERHUB_API_KEY", "")
    if not api_key:
        raise ValueError("KEEPERHUB_API_KEY not set")

    http_client = httpx.AsyncClient(
        headers={"Authorization": f"Bearer {api_key}"}, timeout=30
    )
    transport_ctx = streamable_http_client(mcp_url, http_client=http_client)
    transport = await transport_ctx.__aenter__()
    read, write = transport[0], transport[1]
    session = ClientSession(read, write)
    await session.__aenter__()
    await session.initialize()

    try:
        result = await session.call_tool("create_listing", {
            "name": listing["name"],
            "description": listing["description"],
            "price": listing["price"],
            "currency": listing["currency"],
            "networks": listing["networks"],
            "actions": listing["actions"],
        })
        text = "".join(c.text for c in result.content if hasattr(c, "text"))
        if text:
            data = json.loads(text)
            if data.get("success"):
                listing_url = data.get("url") or data.get("listingUrl", "")
                print(f"Listed! URL: {listing_url}")
                return listing_url
            else:
                raise RuntimeError(f"listing failed: {data}")
        else:
            raise RuntimeError("empty response from keeperhub")
    finally:
        try:
            await session.__aexit__(None, None, None)
        except Exception:
            pass
        try:
            await transport_ctx.__aexit__(None, None, None)
        except Exception:
            pass


async def main():
    listing = load_listing()
    print(f"Listing: {listing['name']}")
    print(f"  Price: {listing['price']} {listing['currency']}")
    print(f"  Networks: {', '.join(listing['networks'])}")
    print(f"  Actions: {', '.join(listing['actions'])}")

    if MOCK:
        print("\n(mock mode — not hitting the network)")
        print(f"Would list: {listing['name']} at {listing['price']} {listing['currency']}")
        return

    url = await create_listing_via_mcp(listing)
    print(f"\nListing URL: {url}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
