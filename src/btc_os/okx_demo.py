"""Redacted, read-only OKX EEA DEMO account and instrument check."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from btc_os.brokers import DemoRequestRejected, OkxDemoAdapter

_ROUTES = frozenset(
    {
        "/api/v5/account/config",
        "/api/v5/account/instruments",
        "/api/v5/account/balance",
        "/api/v5/account/positions",
        "/api/v5/trade/orders-pending",
    }
)


class DemoCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    key: SecretStr = Field(min_length=1)
    secret: SecretStr = Field(min_length=1)
    passphrase: SecretStr = Field(min_length=1)


class DemoProbeRejected(RuntimeError):
    pass


class DemoReadOnly:
    def __init__(self, client: httpx.AsyncClient, credentials: DemoCredentials):
        self.adapter = OkxDemoAdapter(
            credentials.key, credentials.secret, credentials.passphrase, client, read_only=True
        )

    async def get(self, path: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
        if path not in _ROUTES:
            raise DemoProbeRejected("endpoint_not_allowed")
        try:
            payload = await self.adapter.request("GET", path, params)
            rows = payload.get("data")
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise DemoProbeRejected("invalid_okx_rows")
            return rows
        except DemoRequestRejected as exc:
            raise DemoProbeRejected("okx_" + exc.code) from None
        except httpx.HTTPStatusError as exc:
            raise DemoProbeRejected(f"http_{exc.response.status_code}") from None
        except (ValueError, httpx.RequestError):
            raise DemoProbeRejected("invalid_or_unreachable_response") from None

    async def probe(self, instrument_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Z0-9_-]{1,64}", instrument_id):
            raise DemoProbeRejected("invalid_instrument")
        config = await self.get("/api/v5/account/config")
        permissions = (
            {part.strip() for part in str(config[0].get("perm", "")).lower().split(",")}
            if config
            else set()
        )
        if "withdraw" in permissions or not {"read_only", "read"} & permissions:
            raise DemoProbeRejected("unexpected_key_permissions")
        instruments = await self.get("/api/v5/account/instruments", {"instType": "FUTURES"})
        product = next((row for row in instruments if row.get("instId") == instrument_id), None)
        if product is None:
            available = sorted(
                {
                    row["instId"]
                    for row in instruments
                    if isinstance(row.get("instId"), str)
                    and re.fullmatch(r"BTC-USD_UM_XPERP-[0-9]{6}", row["instId"])
                    and row.get("state") == "live"
                }
            )
            return {
                "ok": False,
                "environment_id": "OKX_DEMO",
                "orders_enabled": False,
                "live_enabled": False,
                "instrument_id": instrument_id,
                "account_instrument_visible": False,
                "reason": "demo_instrument_unavailable",
                "visible_demo_btc_xperps": available[:8],
            }
        balance = await self.get("/api/v5/account/balance")
        positions = await self.get("/api/v5/account/positions", {"instId": instrument_id})
        orders = await self.get(
            "/api/v5/trade/orders-pending", {"instType": "FUTURES", "instId": instrument_id}
        )
        try:
            sizes = [Decimal(str(row["pos"])) for row in positions]
        except (KeyError, InvalidOperation):
            raise DemoProbeRejected("invalid_position_amount") from None
        if not all(size.is_finite() for size in sizes):
            raise DemoProbeRejected("invalid_position_amount")
        return {
            "environment_id": "OKX_DEMO",
            "orders_enabled": False,
            "live_enabled": False,
            "instrument_id": instrument_id,
            "account_instrument_visible": product is not None,
            "instrument_state": product.get("state") if product else None,
            "account_balance_available": bool(balance),
            "nonflat_position_records": sum(size != 0 for size in sizes),
            "pending_order_records": len(orders),
        }
