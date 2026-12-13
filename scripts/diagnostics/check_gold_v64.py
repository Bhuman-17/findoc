"""Safe local gold quote diagnostic (no API keys or provider URLs with secrets)."""
from __future__ import annotations

import asyncio
import json
import socket
from datetime import datetime, timezone
from pathlib import Path

import httpx

HOSTS = ("api.gold-api.com", "www.alphavantage.co", "stooq.com")
URL = "http://127.0.0.1:8010"


def inspect_host(host: str) -> dict:
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return {"host": host, "dns": "resolved"}
    except OSError as exc:
        return {"host": host, "dns": "failed", "error_type": type(exc).__name__}


async def main():
    report = {"checked_at_utc": datetime.now(timezone.utc).isoformat(), "dns": [inspect_host(host) for host in HOSTS]}
    async with httpx.AsyncClient(timeout=26.0) as client:
        try:
            health = await client.get(URL + "/health")
            report["gateway"] = "available" if health.status_code == 200 else f"HTTP {health.status_code}"
        except Exception as exc:
            report["gateway"] = "unreachable"
            report["gateway_error_type"] = type(exc).__name__
            report["gold"] = "not_checked"
        else:
            try:
                response = await client.get(URL + "/tools/gold")
                if response.status_code != 200:
                    report["gold"] = "unavailable"
                    report["status_code"] = response.status_code
                else:
                    payload = response.json()
                    report["gold"] = "available" if payload.get("price_usd_per_oz") is not None else "invalid_response"
                    report["provider"] = payload.get("provider")
                    report["quote_type"] = payload.get("quote_type")
                    report["as_of"] = payload.get("as_of")
                    report["price_usd_per_oz"] = payload.get("price_usd_per_oz")
            except Exception as exc:
                report["gold"] = "unreachable"
                report["gold_error_type"] = type(exc).__name__
    project_root = Path(__file__).resolve().parents[2]
    report_dir = project_root / ".findoc" / "qa"
    report_dir.mkdir(parents=True, exist_ok=True)
    output = report_dir / "GOLD_PROVIDER_STATUS.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("Saved:", output)
    return 0 if report.get("gold") == "available" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
