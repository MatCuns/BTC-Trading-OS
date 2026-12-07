"""Redacted, read-only OKX EEA DEMO account and instrument check."""

import base64
import hashlib
import hmac
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from btc_os.domain import now

_ORIGIN = "https://eea.okx.com"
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


def signature(secret: SecretStr, stamp: str, request_path: str) -> str:
    message = (stamp + "GET" + request_path).encode()
    return base64.b64encode(
        hmac.digest(secret.get_secret_value().encode(), message, hashlib.sha256)
    ).decode()


class DemoReadOnly:
    def __init__(self, client: httpx.AsyncClient, credentials: DemoCredentials):
        self.client = client
        self.credentials = credentials

    async def get(
        self, path: str, params: dict[str, str] | None = None, *, stamp: datetime | None = None
    ) -> list[dict[str, Any]]:
        if path not in _ROUTES:
            raise DemoProbeRejected("endpoint_not_allowed")
        target = path + ("?" + urlencode(params) if params else "")
        timestamp = (stamp or now()).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        try:
            response = await self.client.get(
                _ORIGIN + target,
                headers={
                    "OK-ACCESS-KEY": self.credentials.key.get_secret_value(),
                    "OK-ACCESS-SIGN": signature(self.credentials.secret, timestamp, target),
                    "OK-ACCESS-TIMESTAMP": timestamp,
                    "OK-ACCESS-PASSPHRASE": self.credentials.passphrase.get_secret_value(),
                    "x-simulated-trading": "1",
                },
                timeout=8,
                follow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("code") != "0":
                code = str(payload.get("code", "")) if isinstance(payload, dict) else ""
                raise DemoProbeRejected(
                    f"okx_{code}" if re.fullmatch(r"[0-9]{1,6}", code) else "invalid_okx_response"
                )
            rows = payload.get("data")
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise DemoProbeRejected("invalid_okx_rows")
            return rows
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
        instruments = await self.get(
            "/api/v5/account/instruments", {"instType": "FUTURES", "instId": instrument_id}
        )
        product = next((row for row in instruments if row.get("instId") == instrument_id), None)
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
